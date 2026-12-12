// SPDX-License-Identifier: Apache-2.0
#define LOG_TAG "lya-bluetooth-hci"

#include <aidl/android/hardware/bluetooth/BnBluetoothHci.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <fcntl.h>
#include <log/log.h>
#include <poll.h>
#include <sys/eventfd.h>
#include <sys/system_properties.h>
#include <unistd.h>

#include <algorithm>
#include <chrono>
#include <mutex>
#include <thread>
#include <utility>

#include "hci_factory_address.h"
#include "hci_packetizer.h"

namespace {
using namespace aidl::android::hardware::bluetooth;
using android::hardware::bluetooth::hci::HciPacketizer;
using android::hardware::bluetooth::hci::PacketType;
using ndk::ScopedAStatus;
using Clock = std::chrono::steady_clock;

std::optional<lya::BluetoothAddress> factoryAddress() {
    const auto* property = __system_property_find("ro.boot.btmacaddr");
    if (!property) return std::nullopt;
    std::optional<lya::BluetoothAddress> address;
    __system_property_read_callback(
            property,
            [](void* result, const char*, const char* value, uint32_t) {
                *static_cast<std::optional<lya::BluetoothAddress>*>(result) =
                        lya::parseFactoryAddress(value);
            }, &address);
    if (!address) ALOGW("Ignoring malformed factory Bluetooth address");
    return address;
}

class BluetoothHci final : public BnBluetoothHci {
  public:
    ScopedAStatus initialize(const std::shared_ptr<IBluetoothHciCallbacks>& cb) override {
        if (!cb) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);

        Status status = Status::ALREADY_INITIALIZED;
        {
            std::lock_guard lock(mutex_);
            if (!callbacks_) {
                device_.set(TEMP_FAILURE_RETRY(open("/dev/hwbt", O_RDWR | O_CLOEXEC)));
                wake_.set(eventfd(0, EFD_CLOEXEC | EFD_NONBLOCK));
                if (device_.get() < 0 || wake_.get() < 0 ||
                    AIBinder_linkToDeath(cb->asBinder().get(), death_.get(), this) != STATUS_OK) {
                    ALOGE("Could not initialize /dev/hwbt");
                    device_.set(-1);
                    wake_.set(-1);
                    status = Status::UNABLE_TO_OPEN_INTERFACE;
                } else {
                    callbacks_ = cb;
                    reader_ = std::thread(&BluetoothHci::receive, this, cb);
                    status = Status::SUCCESS;
                }
            }
        }
        return cb->initializationComplete(status);
    }

    ScopedAStatus close() override {
        std::lock_guard lock(mutex_);
        closeLocked();
        return ScopedAStatus::ok();
    }

    ScopedAStatus sendHciCommand(const std::vector<uint8_t>& data) override {
        return send(PacketType::COMMAND, data);
    }

    ScopedAStatus sendAclData(const std::vector<uint8_t>& data) override {
        return send(PacketType::ACL_DATA, data);
    }

    ScopedAStatus sendScoData(const std::vector<uint8_t>& data) override {
        return send(PacketType::SCO_DATA, data);
    }

    ScopedAStatus sendIsoData(const std::vector<uint8_t>& data) override {
        return send(PacketType::ISO_DATA, data);
    }

  private:
    static void clientDied(void* cookie) {
        auto* hal = static_cast<BluetoothHci*>(cookie);
        std::lock_guard lock(hal->mutex_);
        if (hal->callbacks_ && !AIBinder_isAlive(hal->callbacks_->asBinder().get())) {
            hal->closeLocked();
        }
    }

    void closeLocked() {
        if (!callbacks_) return;
        AIBinder_unlinkToDeath(callbacks_->asBinder().get(), death_.get(), this);
        TEMP_FAILURE_RETRY(eventfd_write(wake_.get(), 1));
        reader_.join();
        device_.set(-1);
        wake_.set(-1);
        callbacks_.reset();
    }

    ScopedAStatus send(PacketType type, const std::vector<uint8_t>& data) {
        // The BFGX driver turns each complete write into one BT_MSG. A
        // one-byte write by itself is interpreted as the start of a split write.
        constexpr size_t kMaxBfgxWrite = 3000;
        if (data.empty() || data.size() >= kMaxBfgxWrite) {
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        }
        std::vector<uint8_t> frame{static_cast<uint8_t>(type)};
        frame.insert(frame.end(), data.begin(), data.end());
        std::lock_guard lock(mutex_);
        if (!callbacks_) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_STATE);
        auto written = writeFrame(frame);
        if (written != static_cast<ssize_t>(frame.size())) {
            ALOGE("BFGX packet write returned %zd for %zu bytes", written, frame.size());
            return ScopedAStatus::fromServiceSpecificError(EIO);
        }
        return ScopedAStatus::ok();
    }

    ssize_t writeFrame(std::span<const uint8_t> frame) {
        std::lock_guard lock(writeMutex_);
        return TEMP_FAILURE_RETRY(write(device_.get(), frame.data(), frame.size()));
    }

    static ScopedAStatus dispatch(IBluetoothHciCallbacks& cb, PacketType type,
                                   const std::vector<uint8_t>& packet) {
        switch (type) {
            case PacketType::EVENT: return cb.hciEventReceived(packet);
            case PacketType::ACL_DATA: return cb.aclDataReceived(packet);
            case PacketType::SCO_DATA: return cb.scoDataReceived(packet);
            case PacketType::ISO_DATA: return cb.isoDataReceived(packet);
            default: return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        }
    }

    void receive(std::shared_ptr<IBluetoothHciCallbacks> cb) {
        pollfd fds[] = {{wake_.get(), POLLIN, 0}, {device_.get(), POLLIN, 0}};
        PacketType type = PacketType::UNKNOWN;
        HciPacketizer packetizer;
        std::vector<uint8_t> buffer(4096);
        const auto address = factoryAddress();
        std::vector<uint8_t> resetReply;
        Clock::time_point addressDeadline;
        bool lateAddressReply = false;
        for (;;) {
            int timeout = -1;
            if (!resetReply.empty()) {
                const auto timeLeft = std::chrono::ceil<std::chrono::milliseconds>(
                        addressDeadline - Clock::now()).count();
                timeout = std::max<int64_t>(0, timeLeft);
            }
            const int ready = TEMP_FAILURE_RETRY(poll(fds, 2, timeout));
            if (ready < 0 || fds[0].revents || (fds[1].revents & (POLLERR | POLLHUP | POLLNVAL)))
                return;
            if (!resetReply.empty() && Clock::now() >= addressDeadline) {
                ALOGW("Timed out setting the factory Bluetooth address");
                if (!cb->hciEventReceived(resetReply).isOk()) return;
                resetReply.clear();
                lateAddressReply = true;
            }
            if (!(fds[1].revents & POLLIN)) continue;
            buffer.resize(4096);
            ssize_t length = TEMP_FAILURE_RETRY(read(device_.get(), buffer.data(), buffer.size()));
            if (length < 0) {
                ALOGE("BFGX packet read failed: %s", strerror(errno));
                return;
            }
            buffer.resize(length);
            for (size_t offset = 0; offset < buffer.size();) {
                if (type == PacketType::UNKNOWN) {
                    type = static_cast<PacketType>(buffer[offset++]);
                    if (type < PacketType::ACL_DATA || type > PacketType::ISO_DATA) {
                        ALOGE("Unexpected H4 controller packet type 0x%x",
                              static_cast<unsigned>(type));
                        return;
                    }
                } else if (packetizer.OnDataReady(type, buffer, &offset)) {
                    const auto received = std::exchange(type, PacketType::UNKNOWN);
                    const auto& packet = packetizer.GetPacket();
                    if (address && received == PacketType::EVENT) {
                        const bool complete = lya::commandComplete(packet, lya::kSetBdAddr);
                        const bool status = lya::commandStatus(packet, lya::kSetBdAddr);
                        if ((complete || status) && (!resetReply.empty() || lateAddressReply)) {
                            if (status && packet[2] == 0) continue;
                            if (!resetReply.empty()) {
                                if (packet[complete ? 5 : 2] != 0)
                                    ALOGW("Controller rejected the factory Bluetooth address");
                                resetReply[2] = packet[complete ? 2 : 3];
                                if (!cb->hciEventReceived(resetReply).isOk()) return;
                                resetReply.clear();
                            }
                            lateAddressReply = false;
                            continue;
                        }
                        if (!lateAddressReply && resetReply.empty() &&
                            lya::commandComplete(packet, lya::kHciReset) && packet[5] == 0 &&
                            packet[2] != 0) {
                            // Program the volatile address after reset, before the stack reads it.
                            const auto command = lya::setAddressFrame(*address);
                            if (writeFrame(command) == static_cast<ssize_t>(command.size())) {
                                resetReply = packet;
                                addressDeadline = Clock::now() + std::chrono::seconds(1);
                                continue;
                            }
                            ALOGW("Could not send the factory Bluetooth address to the controller");
                        }
                    }
                    if (!dispatch(*cb, received, packet).isOk()) return;
                }
            }
        }
    }

    std::mutex mutex_;
    std::mutex writeMutex_;
    ndk::ScopedFileDescriptor device_;
    ndk::ScopedFileDescriptor wake_;
    std::shared_ptr<IBluetoothHciCallbacks> callbacks_;
    ndk::ScopedAIBinder_DeathRecipient death_{AIBinder_DeathRecipient_new(clientDied)};
    std::thread reader_;
};
}  // namespace

int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(2);
    auto hal = ndk::SharedRefBase::make<BluetoothHci>();
    const std::string instance = std::string(BluetoothHci::descriptor) + "/default";
    if (AServiceManager_addService(hal->asBinder().get(), instance.c_str()) != STATUS_OK) return 1;
    ABinderProcess_joinThreadPool();
    return 1;
}
