// SPDX-License-Identifier: Apache-2.0
#include <aidl/android/hardware/vibrator/BnVibrator.h>
#include <android-base/file.h>
#include <android-base/logging.h>
#include <android-base/unique_fd.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>

#include <errno.h>
#include <fcntl.h>
#include <unistd.h>

namespace aidl::android::hardware::vibrator {
namespace {

using ndk::ScopedAStatus;
constexpr auto kEnablePath = "/sys/devices/virtual/timed_output/vibrator/enable";
constexpr int32_t kMaxPulseMs = 10000;

ScopedAStatus unsupported() {
    return ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
}

ScopedAStatus setPulse(int32_t durationMs) {
    ::android::base::unique_fd control(TEMP_FAILURE_RETRY(open(kEnablePath, O_WRONLY | O_CLOEXEC)));
    if (control.get() < 0 ||
        !::android::base::WriteStringToFd(std::to_string(durationMs), control)) {
        return ScopedAStatus::fromServiceSpecificError(errno);
    }
    return ScopedAStatus::ok();
}

class Vibrator final : public BnVibrator {
  public:
    ScopedAStatus getCapabilities(int32_t* result) override {
        *result = 0;
        return ScopedAStatus::ok();
    }

    ScopedAStatus off() override { return setPulse(0); }

    ScopedAStatus on(int32_t timeoutMs,
                     const std::shared_ptr<IVibratorCallback>& callback) override {
        if (callback) {
            return unsupported();
        }
        if (timeoutMs <= 0 || timeoutMs > kMaxPulseMs) {
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        }
        return setPulse(timeoutMs);
    }

    ScopedAStatus perform(Effect, EffectStrength, const std::shared_ptr<IVibratorCallback>&,
                          int32_t*) override {
        return unsupported();
    }

    ScopedAStatus getSupportedEffects(std::vector<Effect>* result) override {
        result->clear();
        return ScopedAStatus::ok();
    }

    ScopedAStatus setAmplitude(float) override { return unsupported(); }
    ScopedAStatus setExternalControl(bool) override { return unsupported(); }
    ScopedAStatus getCompositionDelayMax(int32_t*) override { return unsupported(); }
    ScopedAStatus getCompositionSizeMax(int32_t*) override { return unsupported(); }
    ScopedAStatus getSupportedPrimitives(std::vector<CompositePrimitive>*) override {
        return unsupported();
    }
    ScopedAStatus getPrimitiveDuration(CompositePrimitive, int32_t*) override {
        return unsupported();
    }
    ScopedAStatus compose(const std::vector<CompositeEffect>&,
                          const std::shared_ptr<IVibratorCallback>&) override {
        return unsupported();
    }
    ScopedAStatus getSupportedAlwaysOnEffects(std::vector<Effect>*) override {
        return unsupported();
    }
    ScopedAStatus alwaysOnEnable(int32_t, Effect, EffectStrength) override { return unsupported(); }
    ScopedAStatus alwaysOnDisable(int32_t) override { return unsupported(); }
};

}  // namespace
}  // namespace aidl::android::hardware::vibrator

int main() {
    using aidl::android::hardware::vibrator::Vibrator;

    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto vibrator = ndk::SharedRefBase::make<Vibrator>();
    auto instance = std::string(Vibrator::descriptor) + "/default";
    CHECK_EQ(AServiceManager_addService(vibrator->asBinder().get(), instance.c_str()), STATUS_OK);
    ABinderProcess_joinThreadPool();
    return 1;
}
