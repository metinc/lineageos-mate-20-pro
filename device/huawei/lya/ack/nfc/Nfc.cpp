// SPDX-License-Identifier: Apache-2.0
#define LOG_TAG "lya-nfc-hal"

#include <aidl/android/hardware/nfc/BnNfc.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <fcntl.h>
#include <log/log.h>
#include <poll.h>
#include <sys/eventfd.h>
#include <sys/ioctl.h>
#include <unistd.h>

#include <cstring>
#include <mutex>
#include <thread>

namespace {
using namespace aidl::android::hardware::nfc;
using ndk::ScopedAStatus;

constexpr size_t kHeaderSize = 3;
constexpr auto kSetPower = _IOW(0xe9, 1, unsigned int);

ScopedAStatus failed() {
    return ScopedAStatus::fromServiceSpecificError(static_cast<int32_t>(NfcStatus::FAILED));
}

class Nfc final : public BnNfc {
  public:
    ScopedAStatus open(const std::shared_ptr<INfcClientCallback>& cb) override {
        if (!cb) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        NfcStatus status = NfcStatus::FAILED;
        {
            std::lock_guard lock(mutex_);
            if (client_) return failed();
            device_.set(TEMP_FAILURE_RETRY(::open("/dev/pn544", O_RDWR | O_NONBLOCK | O_CLOEXEC)));
            wake_.set(eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK));
            // Reset into NCI mode using controller firmware already on the chip.
            if (device_.get() < 0 || wake_.get() < 0 || !setPower(false) || !setPower(true) ||
                AIBinder_linkToDeath(cb->asBinder().get(), death_.get(), this) != STATUS_OK) {
                ALOGE("Could not start PN80T transport");
                device_.set(-1);
                wake_.set(-1);
            } else {
                client_ = cb;
                startReader();
                status = NfcStatus::OK;
            }
        }
        return cb->sendEvent(NfcEvent::OPEN_CPLT, status);
    }

    ScopedAStatus close(NfcCloseType) override {
        std::shared_ptr<INfcClientCallback> cb;
        {
            std::lock_guard lock(mutex_);
            if (!client_) return failed();
            cb = client_;
            closeLocked();
        }
        return cb->sendEvent(NfcEvent::CLOSE_CPLT, NfcStatus::OK);
    }

    ScopedAStatus coreInitialized() override { return sendEvent(NfcEvent::POST_INIT_CPLT); }
    ScopedAStatus preDiscover() override { return sendEvent(NfcEvent::PRE_DISCOVER_CPLT); }

    ScopedAStatus factoryReset() override {
        // The reader HAL does not provision secure elements or persistent data.
        return ScopedAStatus::ok();
    }

    ScopedAStatus powerCycle() override {
        std::shared_ptr<INfcClientCallback> cb;
        bool powered;
        {
            std::lock_guard lock(mutex_);
            if (!client_) return failed();
            stopReader();
            cb = client_;
            powered = setPower(false) && setPower(true);
            if (powered) startReader();
        }
        return cb->sendEvent(NfcEvent::OPEN_CPLT, powered ? NfcStatus::OK : NfcStatus::FAILED);
    }

    ScopedAStatus write(const std::vector<uint8_t>& data, int32_t* written) override {
        if (data.size() < kHeaderSize || data.size() != kHeaderSize + data[2]) {
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        }
        std::lock_guard lock(mutex_);
        if (!client_) return failed();
        const ssize_t count = TEMP_FAILURE_RETRY(::write(device_.get(), data.data(), data.size()));
        if (count != static_cast<ssize_t>(data.size())) {
            ALOGE("PN80T write returned %zd for %zu bytes", count, data.size());
            return failed();
        }
        *written = count;
        return ScopedAStatus::ok();
    }

    ScopedAStatus getConfig(NfcConfig* config) override {
        *config = {};
        config->maxIsoDepTransceiveLength = 261;
        config->nfaProprietaryCfg.protocol18092Active = -1;
        config->nfaProprietaryCfg.protocolBPrime = -1;
        config->nfaProprietaryCfg.protocolDual = -1;
        config->nfaProprietaryCfg.protocol15693 = 0x06;
        config->nfaProprietaryCfg.protocolKovio = -1;
        config->nfaProprietaryCfg.protocolMifare = static_cast<int8_t>(0x80);
        config->nfaProprietaryCfg.discoveryPollKovio = -1;
        config->nfaProprietaryCfg.discoveryPollBPrime = -1;
        config->nfaProprietaryCfg.discoveryListenBPrime = -1;
        config->nfaProprietaryCfg.protocolChineseId = -1;
        return ScopedAStatus::ok();
    }

    ScopedAStatus setEnableVerboseLogging(bool enabled) override {
        std::lock_guard lock(mutex_);
        verbose_ = enabled;
        return ScopedAStatus::ok();
    }

    ScopedAStatus isVerboseLoggingEnabled(bool* enabled) override {
        std::lock_guard lock(mutex_);
        *enabled = verbose_;
        return ScopedAStatus::ok();
    }

    ScopedAStatus controlGranted(NfcStatus* status) override {
        std::lock_guard lock(mutex_);
        *status = client_ ? NfcStatus::OK : NfcStatus::FAILED;
        return ScopedAStatus::ok();
    }

  private:
    static void clientDied(void* cookie) {
        auto* hal = static_cast<Nfc*>(cookie);
        std::lock_guard lock(hal->mutex_);
        if (hal->client_ && !AIBinder_isAlive(hal->client_->asBinder().get())) hal->closeLocked();
    }

    void closeLocked() {
        AIBinder_unlinkToDeath(client_->asBinder().get(), death_.get(), this);
        stopReader();
        setPower(false);
        device_.set(-1);
        wake_.set(-1);
        client_.reset();
    }

    bool setPower(bool on) const {
        if (TEMP_FAILURE_RETRY(ioctl(device_.get(), kSetPower, static_cast<unsigned long>(on))) == 0) {
            return true;
        }
        ALOGE("PN80T power %s: %s", on ? "on" : "off", strerror(errno));
        return false;
    }

    void startReader() { reader_ = std::thread(&Nfc::receive, this, client_); }

    void stopReader() {
        if (!reader_.joinable()) return;
        TEMP_FAILURE_RETRY(eventfd_write(wake_.get(), 1));
        reader_.join();
        eventfd_t pending;
        TEMP_FAILURE_RETRY(eventfd_read(wake_.get(), &pending));
    }

    ScopedAStatus sendEvent(NfcEvent event) {
        std::shared_ptr<INfcClientCallback> cb;
        {
            std::lock_guard lock(mutex_);
            cb = client_;
        }
        return cb ? cb->sendEvent(event, NfcStatus::OK) : failed();
    }

    bool readChunk(uint8_t* bytes, size_t count) {
        pollfd fds[] = {{wake_.get(), POLLIN, 0}, {device_.get(), POLLIN, 0}};
        while (TEMP_FAILURE_RETRY(poll(fds, 2, -1)) > 0 && !fds[0].revents &&
               (fds[1].revents & POLLIN)) {
            const ssize_t received = TEMP_FAILURE_RETRY(read(device_.get(), bytes, count));
            if (received == static_cast<ssize_t>(count)) return true;
            if (received < 0 && errno == EAGAIN) continue;
            ALOGE("PN80T read returned %zd for %zu bytes", received, count);
            return false;
        }
        return false;
    }

    void receive(std::shared_ptr<INfcClientCallback> cb) {
        std::vector<uint8_t> packet(kHeaderSize + 255);
        while (readChunk(packet.data(), kHeaderSize)) {
            const size_t payload = packet[2];
            if (payload && !readChunk(packet.data() + kHeaderSize, payload)) return;
            packet.resize(kHeaderSize + payload);
            if (!cb->sendData(packet).isOk()) return;
            packet.resize(kHeaderSize + 255);
        }
    }

    std::mutex mutex_;
    ndk::ScopedFileDescriptor device_;
    ndk::ScopedFileDescriptor wake_;
    std::shared_ptr<INfcClientCallback> client_;
    ndk::ScopedAIBinder_DeathRecipient death_{AIBinder_DeathRecipient_new(clientDied)};
    std::thread reader_;
    bool verbose_ = false;
};
}  // namespace

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(2);
    auto hal = ndk::SharedRefBase::make<Nfc>();
    const std::string instance = std::string(Nfc::descriptor) + "/default";
    if (AServiceManager_addService(hal->asBinder().get(), instance.c_str()) != STATUS_OK) return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
