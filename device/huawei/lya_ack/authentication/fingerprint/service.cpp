// SPDX-License-Identifier: Apache-2.0

#include <aidl/android/hardware/biometrics/common/BnCancellationSignal.h>
#include <aidl/android/hardware/biometrics/fingerprint/BnFingerprint.h>
#include <aidl/android/hardware/biometrics/fingerprint/BnSession.h>
#include <android-base/file.h>
#include <android-base/logging.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <dlfcn.h>
#include <loader.h>
#include <endian.h>
#include <hardware/fingerprint.h>
#include <sched.h>
#include <sys/stat.h>
#include <thread/WorkerThread.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <bit>
#include <chrono>
#include <cstring>
#include <future>
#include <limits>

namespace {
namespace bio = aidl::android::hardware::biometrics;
namespace fp = bio::fingerprint;
namespace common = bio::common;
namespace km = aidl::android::hardware::keymaster;
using ndk::ScopedAStatus;

constexpr char kModulePath[] = "udfingerprint.kirin980.so";
constexpr char kPanelReady[] = "/sys/class/backlight/lya-panel/fingerprint_hbm_ready";
constexpr int32_t kSensorId = 0;
constexpr int32_t kMaxTemplates = 5;
constexpr int kFingerDown = 2102;
constexpr int kFingerUp = 2103;
constexpr int kIlluminationReady = 52;
constexpr uint32_t kEnrollTimeoutSeconds = 60;
constexpr auto kCaptureReadyDeadline = std::chrono::milliseconds(100);
using Clock = std::chrono::steady_clock;

class Session;

class Backend {
  public:
    using Command = int (*)(fingerprint_device_t*, int);

    template <typename F>
    void queue(F task) {
        if (!worker_.schedule(bio::Callable::from(std::move(task)))) {
            // Callback ordering is part of the legacy protocol. Restart if it cannot be preserved.
            LOG(ERROR) << "Goodix operation queue exhausted";
            _exit(EXIT_FAILURE);
        }
    }

    bool open() {
        std::promise<bool> opened;
        auto result = opened.get_future();
        queue([this, &opened] { opened.set_value(openOnWorker()); });
        return result.get();
    }

    fingerprint_device_t* device() const { return device_; }
    int acknowledgeIllumination() const { return command_(device_, kIlluminationReady); }
    std::shared_ptr<Session> activeSession;

  private:
    bool openOnWorker() {
        // Goodix creates its stock worker threads during open. Match the CPU placement of the
        // physical enrollment trial, including the thread issuing synchronous module calls.
        cpu_set_t cpu;
        CPU_ZERO(&cpu);
        CPU_SET(0, &cpu);
        if (sched_setaffinity(0, sizeof(cpu), &cpu) != 0) {
            PLOG(ERROR) << "Could not set the Goodix worker affinity";
            return false;
        }
        void* library = lya::trustedcore::loadHal(kModulePath);
        if (!library) {
            return false;
        }
        auto* module = static_cast<hw_module_t*>(dlsym(library, HAL_MODULE_INFO_SYM_AS_STR));
        command_ = reinterpret_cast<Command>(dlsym(library, "virtual_cmd_server_handle_all_cmd"));
        if (!module || module->tag != HARDWARE_MODULE_TAG ||
            module->module_api_version != FINGERPRINT_MODULE_API_VERSION_2_1 ||
            !module->id || strcmp(module->id, "udfingerprint") != 0 ||
            !module->methods || !module->methods->open || !command_) {
            LOG(ERROR) << "Unexpected stock Goodix module ABI";
            return false;
        }
        module->dso = library;
        hw_device_t* hardware = nullptr;
        // The EMUI optical fingerprint service uses a null module open argument.
        if (module->methods->open(module, nullptr, &hardware) != 0 || !hardware ||
            hardware->tag != HARDWARE_DEVICE_TAG ||
            hardware->version != FINGERPRINT_MODULE_API_VERSION_2_1) {
            LOG(ERROR) << "Could not open the stock Goodix device";
            return false;
        }
        device_ = reinterpret_cast<fingerprint_device_t*>(hardware);
        if (!device_->set_notify || !device_->set_active_group || !device_->pre_enroll ||
            !device_->post_enroll || !device_->enroll || !device_->authenticate ||
            !device_->cancel || !device_->enumerate || !device_->remove ||
            device_->set_notify(device_, notify) != 0) {
            LOG(ERROR) << "Could not initialize the stock Goodix callbacks";
            return false;
        }
        return true;
    }

    static void notify(const fingerprint_msg_t* message);

    fingerprint_device_t* device_ = nullptr;
    Command command_ = nullptr;
    bio::WorkerThread worker_{64};
};

// The C HAL's callback has no per-device cookie. The service lifetime owns one module.
Backend* backend = nullptr;

class Cancellation final : public common::BnCancellationSignal {
  public:
    explicit Cancellation(std::function<void()> cancel) : cancel_(std::move(cancel)) {}

    ScopedAStatus cancel() override {
        if (!used_.exchange(true)) {
            cancel_();
        }
        return ScopedAStatus::ok();
    }

  private:
    const std::function<void()> cancel_;
    std::atomic<bool> used_{false};
};

class Session final : public fp::BnSession {
  public:
    Session(uint32_t user, std::shared_ptr<fp::ISessionCallback> callback)
        : user_(user), callback_(std::move(callback)),
          death_(AIBinder_DeathRecipient_new([](void*) { _exit(EXIT_FAILURE); })) {}

    bool activate() {
        const std::string path = "/data/vendor_de/" + std::to_string(user_) + "/fpdata";
        struct stat info {};
        // Vold prepares this directory in the user-specific device-encrypted storage.
        if (lstat(path.c_str(), &info) != 0 || !S_ISDIR(info.st_mode) ||
            info.st_uid != getuid() || (info.st_mode & S_IWOTH)) {
            LOG(ERROR) << "Missing or invalid fingerprint data directory";
            return false;
        }
        auto* device = backend->device();
        return device->set_active_group(device, user_, path.c_str()) == 0 &&
               AIBinder_linkToDeath(callback_->asBinder().get(), death_.get(), nullptr) == STATUS_OK;
    }

    ScopedAStatus generateChallenge() override {
        return queue([](Session& self) {
            auto* device = backend->device();
            if (self.challenge_ != 0 && device->post_enroll(device) != 0) {
                self.error(fp::Error::UNABLE_TO_PROCESS);
                return;
            }
            self.challenge_ = device->pre_enroll(device);
            if (self.challenge_ == 0) {
                self.error(fp::Error::UNABLE_TO_PROCESS);
                return;
            }
            self.callback_->onChallengeGenerated(std::bit_cast<int64_t>(self.challenge_));
        });
    }

    ScopedAStatus revokeChallenge(int64_t challenge) override {
        return queue([challenge](Session& self) {
            if (std::bit_cast<uint64_t>(challenge) == self.challenge_ && self.challenge_ != 0) {
                auto* device = backend->device();
                if (device->post_enroll(device) != 0) {
                    self.error(fp::Error::UNABLE_TO_PROCESS);
                    return;
                }
                self.challenge_ = 0;
            }
            self.callback_->onChallengeRevoked(challenge);
        });
    }

    ScopedAStatus enroll(const km::HardwareAuthToken& hat,
                         std::shared_ptr<common::ICancellationSignal>* signal) override {
        return beginCapture(Operation::Enroll, signal, [hat](Session& self) {
            hw_auth_token_t token{};
            if (hat.mac.size() != sizeof(token.hmac) ||
                hat.authenticatorType != km::HardwareAuthenticatorType::PASSWORD ||
                self.challenge_ == 0 || std::bit_cast<uint64_t>(hat.challenge) != self.challenge_) {
                self.fail(fp::Error::UNABLE_TO_PROCESS);
                return;
            }
            token.version = HW_AUTH_TOKEN_VERSION;
            token.challenge = self.challenge_;
            token.user_id = std::bit_cast<uint64_t>(hat.userId);
            token.authenticator_id = std::bit_cast<uint64_t>(hat.authenticatorId);
            token.authenticator_type = htobe32(HW_AUTH_PASSWORD);
            token.timestamp = htobe64(std::bit_cast<uint64_t>(hat.timestamp.milliSeconds));
            std::copy(hat.mac.begin(), hat.mac.end(), token.hmac);
            auto* device = backend->device();
            if (device->enroll(device, &token, self.user_, kEnrollTimeoutSeconds) != 0) {
                self.fail(fp::Error::UNABLE_TO_PROCESS);
            }
        });
    }

    ScopedAStatus authenticate(int64_t operationId,
                               std::shared_ptr<common::ICancellationSignal>* signal) override {
        return beginCapture(Operation::Authenticate, signal, [operationId](Session& self) {
            self.operationId_ = std::bit_cast<uint64_t>(operationId);
            auto* device = backend->device();
            if (device->authenticate(device, self.operationId_, self.user_) != 0) {
                self.fail(fp::Error::UNABLE_TO_PROCESS);
            }
        });
    }

    ScopedAStatus detectInteraction(std::shared_ptr<common::ICancellationSignal>* signal) override {
        *signal = ndk::SharedRefBase::make<Cancellation>([] {});
        return queue([](Session& self) { self.error(fp::Error::UNABLE_TO_PROCESS); });
    }

    ScopedAStatus enumerateEnrollments() override {
        return queue([](Session& self) {
            self.operation_ = Operation::Enumerate;
            auto* device = backend->device();
            if (device->enumerate(device) != 0) {
                self.fail(fp::Error::UNABLE_TO_PROCESS);
            }
        });
    }

    ScopedAStatus removeEnrollments(const std::vector<int32_t>& ids) override {
        // In the legacy API, zero means delete every template in the current group.
        if (ids.size() > kMaxTemplates ||
            std::any_of(ids.begin(), ids.end(), [](int32_t id) { return id == 0; })) {
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        }
        return queue([ids](Session& self) {
            if (ids.empty()) {
                self.callback_->onEnrollmentsRemoved({});
                return;
            }
            self.operation_ = Operation::Remove;
            self.removalIds_ = ids;
            self.removeNext();
        });
    }

    ScopedAStatus getAuthenticatorId() override {
        return queue([](Session& self) { self.callback_->onAuthenticatorIdRetrieved(0); });
    }

    ScopedAStatus invalidateAuthenticatorId() override {
        // Class 2 sensors expose an authenticator ID of zero.
        return queue([](Session& self) { self.callback_->onAuthenticatorIdInvalidated(0); });
    }

    ScopedAStatus resetLockout(const km::HardwareAuthToken&) override {
        // The stock C module has no authenticated lockout-reset operation.
        return queue([](Session& self) { self.error(fp::Error::UNABLE_TO_PROCESS); });
    }

    ScopedAStatus close() override {
        return queue([](Session& self) {
            self.closing_ = true;
            if (self.operation_ == Operation::Idle) {
                self.finishClose();
            } else if (self.isCapture()) {
                self.cancelCapture();
            }
        }, false);
    }

    ScopedAStatus onUiReady() override {
        return queue([](Session& self) {
            if (!self.isCapture() || self.canceling_ || self.ignoreTouches_ ||
                Clock::now() >= self.panelDeadline_) {
                return;
            }
            std::string ready;
            if (!android::base::ReadFileToString(kPanelReady, &ready) ||
                (ready != "1\n" && ready != "1") || Clock::now() >= self.panelDeadline_) {
                return;
            }
            self.panelDeadline_ = {};
            if (backend->acknowledgeIllumination() != 0) {
                LOG(WARNING) << "Goodix rejected the panel-ready acknowledgement";
            }
        }, false);
    }

    ScopedAStatus authenticateWithContext(int64_t operationId, const common::OperationContext&,
                                          std::shared_ptr<common::ICancellationSignal>* signal) override {
        return authenticate(operationId, signal);
    }

    ScopedAStatus enrollWithContext(const km::HardwareAuthToken& hat, const common::OperationContext&,
                                    std::shared_ptr<common::ICancellationSignal>* signal) override {
        return enroll(hat, signal);
    }

    ScopedAStatus detectInteractionWithContext(const common::OperationContext&,
            std::shared_ptr<common::ICancellationSignal>* signal) override {
        return detectInteraction(signal);
    }

    // Display touches come from the Goodix firmware and kernel sensorhub.
    ScopedAStatus onPointerDown(int32_t, int32_t, int32_t, float, float) override {
        return ScopedAStatus::ok();
    }
    ScopedAStatus onPointerUp(int32_t) override { return ScopedAStatus::ok(); }
    ScopedAStatus onPointerDownWithContext(const fp::PointerContext&) override {
        return ScopedAStatus::ok();
    }
    ScopedAStatus onPointerUpWithContext(const fp::PointerContext&) override {
        return ScopedAStatus::ok();
    }
    ScopedAStatus onPointerCancelWithContext(const fp::PointerContext&) override {
        return ScopedAStatus::ok();
    }
    ScopedAStatus onContextChanged(const common::OperationContext&) override {
        return ScopedAStatus::ok();
    }
    ScopedAStatus setIgnoreDisplayTouches(bool ignore) override {
        return queue([ignore](Session& self) {
            self.ignoreTouches_ = ignore;
            if (ignore) {
                self.panelDeadline_ = {};
            }
        }, false);
    }

    void onMessage(const fingerprint_msg_t& message, Clock::time_point receivedAt) {
        if (operation_ == Operation::Idle) {
            return;
        }
        switch (message.type) {
            case FINGERPRINT_ERROR:
                handleError(message.data.error);
                break;
            case FINGERPRINT_ACQUIRED:
                if (isCapture() && !canceling_) {
                    acquired(message.data.acquired.acquired_info, receivedAt);
                }
                break;
            case FINGERPRINT_TEMPLATE_ENROLLING:
                handleEnroll(message.data.enroll);
                break;
            case FINGERPRINT_AUTHENTICATED:
                handleAuthentication(message.data.authenticated);
                break;
            case FINGERPRINT_TEMPLATE_ENUMERATING:
                handleEnumeration(message.data.enumerated);
                break;
            case FINGERPRINT_TEMPLATE_REMOVED:
                handleRemoval(message.data.removed);
                break;
        }
    }

  private:
    enum class Operation { Idle, Enroll, Authenticate, Enumerate, Remove };

    template <typename F>
    ScopedAStatus queue(F task, bool needsIdle = true) {
        auto self = this->ref<Session>();
        backend->queue([self, task = std::move(task), needsIdle] {
            if (backend->activeSession != self || self->closing_) {
                return;
            }
            if (needsIdle && self->operation_ != Operation::Idle) {
                // A legacy error cannot identify a second client. Restart the provider
                // instead of attributing a callback from it to the active operation.
                LOG(ERROR) << "Overlapping Goodix operations";
                _exit(EXIT_FAILURE);
            }
            task(*self);
        });
        return ScopedAStatus::ok();
    }

    template <typename F>
    ScopedAStatus beginCapture(Operation operation, std::shared_ptr<common::ICancellationSignal>* signal,
                               F start) {
        auto self = this->ref<Session>();
        const uint64_t request = ++nextRequest_;
        *signal = ndk::SharedRefBase::make<Cancellation>([session = std::weak_ptr(self), request] {
            if (auto active = session.lock()) {
                active->queue([request](Session& owner) {
                    if (owner.isCapture() && owner.currentRequest_ == request) {
                        owner.cancelCapture();
                    }
                }, false);
            }
        });
        return queue([operation, request, start = std::move(start)](Session& owner) {
            owner.operation_ = operation;
            owner.currentRequest_ = request;
            start(owner);
        });
    }

    bool isCapture() const {
        return operation_ == Operation::Enroll || operation_ == Operation::Authenticate;
    }

    void cancelCapture() {
        if (canceling_) {
            return;
        }
        panelDeadline_ = {};
        canceling_ = true;
        auto* device = backend->device();
        if (device->cancel(device) != 0) {
            LOG(ERROR) << "Goodix could not cancel the active capture";
            _exit(EXIT_FAILURE);
        }
    }

    void finishClose() {
        auto* device = backend->device();
        if (challenge_ != 0 && device->post_enroll(device) != 0) {
            LOG(ERROR) << "Goodix could not invalidate the enrollment challenge on close";
            _exit(EXIT_FAILURE);
        }
        AIBinder_unlinkToDeath(callback_->asBinder().get(), death_.get(), nullptr);
        backend->activeSession.reset();
        callback_->onSessionClosed();
    }

    void endOperation() {
        operation_ = Operation::Idle;
        currentRequest_ = 0;
        canceling_ = false;
        panelDeadline_ = {};
        reportedIds_.clear();
        removalIds_.clear();
    }

    void error(fp::Error reason, int vendorCode = 0) {
        callback_->onError(reason, vendorCode);
    }

    void fail(fp::Error reason, int vendorCode = 0) {
        endOperation();
        if (closing_) {
            finishClose();
        } else {
            error(reason, vendorCode);
        }
    }

    void handleError(int reason) {
        if (reason >= FINGERPRINT_ERROR_VENDOR_BASE) {
            fail(fp::Error::VENDOR, reason - FINGERPRINT_ERROR_VENDOR_BASE);
            return;
        }
        switch (reason) {
            case FINGERPRINT_ERROR_HW_UNAVAILABLE:
                // The framework discards the session after this error. Reopen the stock device
                // in a fresh process before accepting another session.
                fail(fp::Error::HW_UNAVAILABLE);
                _exit(EXIT_FAILURE);
            case FINGERPRINT_ERROR_UNABLE_TO_PROCESS: fail(fp::Error::UNABLE_TO_PROCESS); break;
            case FINGERPRINT_ERROR_TIMEOUT: fail(fp::Error::TIMEOUT); break;
            case FINGERPRINT_ERROR_NO_SPACE: fail(fp::Error::NO_SPACE); break;
            case FINGERPRINT_ERROR_CANCELED: fail(fp::Error::CANCELED); break;
            case FINGERPRINT_ERROR_UNABLE_TO_REMOVE: fail(fp::Error::UNABLE_TO_REMOVE); break;
            case FINGERPRINT_ERROR_LOCKOUT:
                if (operation_ != Operation::Authenticate) {
                    fail(fp::Error::UNABLE_TO_PROCESS);
                    break;
                }
                endOperation();
                if (closing_) {
                    finishClose();
                } else {
                    // There is no duration field in the stock protocol.
                    callback_->onLockoutPermanent();
                }
                break;
            default: fail(fp::Error::UNKNOWN); break;
        }
    }

    void acquired(int info, Clock::time_point receivedAt) {
        if (info >= FINGERPRINT_ACQUIRED_VENDOR_BASE) {
            if (info == kFingerDown) {
                if (ignoreTouches_) {
                    return;
                }
                panelDeadline_ = receivedAt + kCaptureReadyDeadline;
            } else if (info == kFingerUp) {
                panelDeadline_ = {};
            }
            callback_->onAcquired(fp::AcquiredInfo::VENDOR, info - FINGERPRINT_ACQUIRED_VENDOR_BASE);
            return;
        }
        fp::AcquiredInfo result = fp::AcquiredInfo::UNKNOWN;
        switch (info) {
            case FINGERPRINT_ACQUIRED_GOOD: result = fp::AcquiredInfo::GOOD; break;
            case FINGERPRINT_ACQUIRED_PARTIAL: result = fp::AcquiredInfo::PARTIAL; break;
            case FINGERPRINT_ACQUIRED_INSUFFICIENT: result = fp::AcquiredInfo::INSUFFICIENT; break;
            case FINGERPRINT_ACQUIRED_IMAGER_DIRTY: result = fp::AcquiredInfo::SENSOR_DIRTY; break;
            case FINGERPRINT_ACQUIRED_TOO_SLOW: result = fp::AcquiredInfo::TOO_SLOW; break;
            case FINGERPRINT_ACQUIRED_TOO_FAST: result = fp::AcquiredInfo::TOO_FAST; break;
            case FINGERPRINT_ACQUIRED_DETECTED: result = fp::AcquiredInfo::START; break;
        }
        callback_->onAcquired(result, 0);
    }

    void handleEnroll(const fingerprint_enroll_t& event) {
        if (operation_ != Operation::Enroll || event.finger.gid != user_) {
            return;
        }
        panelDeadline_ = {};
        const bool canceled = canceling_;
        if (event.samples_remaining == 0) {
            endOperation();
            if (closing_) {
                finishClose();
                return;
            }
        }
        if (canceled) {
            // A cancellation can race the last sample. Report the terminal enrollment so
            // Android can track the committed template, and suppress intermediate progress.
            if (event.samples_remaining != 0) {
                return;
            }
        }
        if (event.finger.fid == 0 ||
            event.samples_remaining > static_cast<uint32_t>(std::numeric_limits<int32_t>::max())) {
            fail(fp::Error::UNABLE_TO_PROCESS);
            return;
        }
        callback_->onEnrollmentProgress(std::bit_cast<int32_t>(event.finger.fid),
                                        static_cast<int32_t>(event.samples_remaining));
    }

    void handleAuthentication(const fingerprint_authenticated_t& event) {
        if (operation_ != Operation::Authenticate) {
            return;
        }
        panelDeadline_ = {};
        if (event.finger.fid == 0) {
            if (!canceling_ && !ignoreTouches_) {
                callback_->onAuthenticationFailed();
            }
            return;
        }
        if (event.finger.gid != user_ || event.hat.version != HW_AUTH_TOKEN_VERSION ||
            event.hat.challenge != operationId_ ||
            be32toh(event.hat.authenticator_type) != HW_AUTH_FINGERPRINT) {
            fail(fp::Error::UNABLE_TO_PROCESS);
            return;
        }
        const bool canceled = canceling_;
        endOperation();
        if (closing_) {
            finishClose();
        } else if (canceled || ignoreTouches_) {
            error(fp::Error::CANCELED);
        } else {
            km::HardwareAuthToken hat;
            hat.challenge = std::bit_cast<int64_t>(event.hat.challenge);
            hat.userId = std::bit_cast<int64_t>(event.hat.user_id);
            hat.authenticatorId = std::bit_cast<int64_t>(event.hat.authenticator_id);
            hat.authenticatorType = km::HardwareAuthenticatorType::FINGERPRINT;
            hat.timestamp.milliSeconds = std::bit_cast<int64_t>(be64toh(event.hat.timestamp));
            hat.mac.assign(std::begin(event.hat.hmac), std::end(event.hat.hmac));
            callback_->onAuthenticationSucceeded(std::bit_cast<int32_t>(event.finger.fid), hat);
        }
    }

    void handleEnumeration(const fingerprint_enumerated_t& event) {
        if (operation_ != Operation::Enumerate) {
            return;
        }
        if (event.finger.fid != 0) {
            if (event.finger.gid != user_ || reportedIds_.size() == kMaxTemplates) {
                fail(fp::Error::UNABLE_TO_PROCESS);
                return;
            }
            reportedIds_.push_back(std::bit_cast<int32_t>(event.finger.fid));
        }
        if (event.remaining_templates == 0) {
            auto ids = std::move(reportedIds_);
            endOperation();
            if (closing_) {
                finishClose();
            } else {
                callback_->onEnrollmentsEnumerated(ids);
            }
        }
    }

    void removeNext() {
        auto* device = backend->device();
        const uint32_t fid = std::bit_cast<uint32_t>(removalIds_[reportedIds_.size()]);
        if (device->remove(device, user_, fid) != 0) {
            fail(fp::Error::UNABLE_TO_REMOVE);
        }
    }

    void handleRemoval(const fingerprint_removed_t& event) {
        if (operation_ != Operation::Remove || event.finger.gid != user_) {
            return;
        }
        const int32_t fid = std::bit_cast<int32_t>(event.finger.fid);
        if (fid != removalIds_[reportedIds_.size()]) {
            fail(fp::Error::UNABLE_TO_REMOVE);
            return;
        }
        // Goodix reports the number of templates still stored, even for one requested ID.
        reportedIds_.push_back(fid);
        if (closing_ || reportedIds_.size() == removalIds_.size()) {
            auto ids = std::move(reportedIds_);
            endOperation();
            if (closing_) {
                finishClose();
            } else {
                callback_->onEnrollmentsRemoved(ids);
            }
        } else {
            removeNext();
        }
    }

    const uint32_t user_;
    const std::shared_ptr<fp::ISessionCallback> callback_;
    const ndk::ScopedAIBinder_DeathRecipient death_;
    std::atomic<uint64_t> nextRequest_{0};

    // All remaining state is confined to the module worker.
    Operation operation_ = Operation::Idle;
    bool closing_ = false;
    bool canceling_ = false;
    bool ignoreTouches_ = false;
    Clock::time_point panelDeadline_;
    uint64_t challenge_ = 0;
    uint64_t currentRequest_ = 0;
    uint64_t operationId_ = 0;
    std::vector<int32_t> reportedIds_;
    std::vector<int32_t> removalIds_;
};

void Backend::notify(const fingerprint_msg_t* message) {
    if (message) {
        backend->queue([event = *message, receivedAt = Clock::now()] {
            if (auto session = backend->activeSession) {
                session->onMessage(event, receivedAt);
            }
        });
    }
}

class Fingerprint final : public fp::BnFingerprint {
  public:
    ScopedAStatus getSensorProps(std::vector<fp::SensorProps>* properties) override {
        fp::SensorProps sensor;
        sensor.commonProps.sensorId = kSensorId;
        sensor.commonProps.sensorStrength = common::SensorStrength::WEAK;
        sensor.commonProps.maxEnrollmentsPerUser = kMaxTemplates;
        common::ComponentInfo component;
        component.componentId = "Goodix 1204";
        sensor.commonProps.componentInfo.push_back(std::move(component));
        sensor.sensorType = fp::FingerprintSensorType::UNDER_DISPLAY_OPTICAL;
        fp::SensorLocation location;
        location.sensorLocationX = 720;
        location.sensorLocationY = 2098;
        location.sensorRadius = 61;
        sensor.sensorLocations.push_back(std::move(location));
        sensor.halHandlesDisplayTouches = true;
        *properties = {std::move(sensor)};
        return ScopedAStatus::ok();
    }

    ScopedAStatus createSession(int32_t sensorId, int32_t userId,
                                const std::shared_ptr<fp::ISessionCallback>& callback,
                                std::shared_ptr<fp::ISession>* out) override {
        if (sensorId != kSensorId || userId < 0 || !callback) {
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        }
        auto session = ndk::SharedRefBase::make<Session>(userId, callback);
        std::promise<bool> ready;
        auto result = ready.get_future();
        backend->queue([session, &ready] {
            if (backend->activeSession || !session->activate()) {
                ready.set_value(false);
                return;
            }
            backend->activeSession = session;
            ready.set_value(true);
        });
        if (!result.get()) {
            return ScopedAStatus::fromStatus(STATUS_FAILED_TRANSACTION);
        }
        *out = std::move(session);
        return ScopedAStatus::ok();
    }
};
}  // namespace

int main() {
    android::base::InitLogging(nullptr, android::base::LogdLogger(android::base::SYSTEM));
    Backend module;
    backend = &module;
    if (!module.open()) {
        return EXIT_FAILURE;
    }
    ABinderProcess_setThreadPoolMaxThreadCount(1);
    auto service = ndk::SharedRefBase::make<Fingerprint>();
    const std::string instance = std::string(fp::IFingerprint::descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), instance.c_str()) != STATUS_OK) {
        LOG(ERROR) << "Could not register the Goodix fingerprint AIDL service";
        return EXIT_FAILURE;
    }
    ABinderProcess_joinThreadPool();
    return EXIT_FAILURE;
}
