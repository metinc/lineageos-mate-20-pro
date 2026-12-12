// SPDX-License-Identifier: Apache-2.0
#include "lya-motion.h"

#include <aidl/android/hardware/sensors/BnSensors.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <fmq/AidlMessageQueue.h>
#include <hardware_legacy/power.h>
#include <log/log.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <mutex>
#include <sys/ioctl.h>
#include <thread>
#include <time.h>
#include <unistd.h>

namespace {
using namespace aidl::android::hardware::sensors;
using aidl::android::hardware::common::fmq::MQDescriptor;
using aidl::android::hardware::common::fmq::SynchronizedReadWrite;
using android::AidlMessageQueue;
using android::hardware::EventFlag;
using ndk::ScopedAStatus;

// The installed firmware reports the accelerometer in thousandths of a 1/1024 g unit.
constexpr float kAccelScale = 9.80665f / 1024000.0f;
constexpr float kGyroScale = 0.000017453292f;
// EMUI's HAL applies 1/2048 and converts pascals to Android's hPa.
constexpr float kPressureScale = 0.01f / 2048.0f;
constexpr float kMagnetometerScale = 1.0f / 16.0f;
constexpr int kMinPeriodMs = 2;
constexpr int kMaxPeriodMs = 200;
constexpr float kProximityFarCm = 5.0f;
constexpr char kWakeLock[] = "SensorsHAL_WAKEUP_LYA";
constexpr char kMotionDevice[] = "/dev/lya-motion";
constexpr char kHubStart[] = "/sys/devices/platform/119bf000.sensorhub-boot/start";
using Clock = std::chrono::steady_clock;

int openMotionDevice(bool startHub) {
    int fd = TEMP_FAILURE_RETRY(open(kMotionDevice, O_RDWR | O_CLOEXEC));
    if (fd >= 0 || !startHub || errno != ENOENT) return fd;

    const int start = TEMP_FAILURE_RETRY(open(kHubStart, O_WRONLY | O_CLOEXEC));
    if (start < 0) return -1;
    const ssize_t written = TEMP_FAILURE_RETRY(write(start, "1\n", 2));
    const int error = written < 0 ? errno : (written == 2 ? 0 : EIO);
    close(start);
    if (error && error != EALREADY) {
        errno = error;
        return -1;
    }

    // The kernel registers the misc device before ueventd creates its node.
    for (int attempt = 0; attempt < 20; ++attempt) {
        fd = TEMP_FAILURE_RETRY(open(kMotionDevice, O_RDWR | O_CLOEXEC));
        if (fd >= 0 || errno != ENOENT) return fd;
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }
    errno = ENOENT;
    return -1;
}

ScopedAStatus badValue() {
    return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
}

ScopedAStatus unsupported() {
    return ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
}

ScopedAStatus ioStatus(int result) {
    return result == 0 ? ScopedAStatus::ok() : ScopedAStatus::fromServiceSpecificError(-errno);
}

SensorInfo makeInfo(int handle, SensorType type, const char* name, const char* typeName,
                    float range, float resolution, float power) {
    SensorInfo info;
    info.sensorHandle = handle;
    info.name = name;
    info.vendor = "STMicroelectronics";
    info.version = 1;
    info.type = type;
    info.typeAsString = typeName;
    info.maxRange = range;
    info.resolution = resolution;
    info.power = power;
    info.minDelayUs = kMinPeriodMs * 1000;
    info.maxDelayUs = kMaxPeriodMs * 1000;
    return info;
}

SensorInfo makeLightInfo() {
    auto info = makeInfo(LYA_MOTION_LIGHT, SensorType::LIGHT, "light-apds9253",
                         "android.sensor.light", 100000.0f, 1.0f, 0.1f);
    info.vendor = "Avago";
    info.minDelayUs = LYA_LIGHT_MIN_PERIOD_MS * 1000;
    info.maxDelayUs = LYA_LIGHT_MAX_PERIOD_MS * 1000;
    info.flags = SensorInfo::SENSOR_FLAG_BITS_ON_CHANGE_MODE;
    return info;
}

SensorInfo makeProximityInfo() {
    auto info = makeInfo(LYA_MOTION_PROXIMITY, SensorType::PROXIMITY, "proximity-tmf8701",
                         "android.sensor.proximity", kProximityFarCm, kProximityFarCm, 1.0f);
    info.vendor = "ams";
    info.minDelayUs = LYA_PROXIMITY_MIN_PERIOD_MS * 1000;
    info.maxDelayUs = LYA_PROXIMITY_MAX_PERIOD_MS * 1000;
    info.flags = SensorInfo::SENSOR_FLAG_BITS_ON_CHANGE_MODE;
    info.flags |= SensorInfo::SENSOR_FLAG_BITS_WAKE_UP;
    return info;
}

SensorInfo makePressureInfo() {
    auto info = makeInfo(LYA_MOTION_PRESSURE, SensorType::PRESSURE, "airpress-bmp380",
                         "android.sensor.pressure", 1250.0f, 0.001f, 0.1f);
    info.vendor = "Bosch";
    info.minDelayUs = LYA_PRESSURE_MIN_PERIOD_MS * 1000;
    info.maxDelayUs = LYA_PRESSURE_MAX_PERIOD_MS * 1000;
    return info;
}

SensorInfo makeMagnetometerInfo() {
    auto info = makeInfo(LYA_MOTION_MAGNETOMETER, SensorType::MAGNETIC_FIELD, "mag-ak09918",
                         "android.sensor.magnetic_field", 4912.0f, kMagnetometerScale, 0.1f);
    info.vendor = "AKM";
    info.minDelayUs = LYA_MAGNETOMETER_MIN_PERIOD_MS * 1000;
    info.maxDelayUs = LYA_MAGNETOMETER_MAX_PERIOD_MS * 1000;
    return info;
}

SensorInfo makeHubEventInfo(int handle, SensorType type, const char* name, const char* typeName,
                            int flags) {
    const bool counter = type == SensorType::STEP_COUNTER;
    const bool trigger = type == SensorType::SIGNIFICANT_MOTION;
    auto info = makeInfo(handle, type, name, typeName, counter ? 4294967295.0f : 1.0f, 1.0f, 0.23f);
    info.vendor = "Huawei";
    info.minDelayUs = trigger ? -1 : 0;
    info.maxDelayUs = counter ? LYA_STEP_COUNTER_MAX_PERIOD_MS * 1000 : 0;
    info.flags = flags;
    if (trigger) info.flags |= SensorInfo::SENSOR_FLAG_BITS_WAKE_UP;
    if (!trigger) info.requiredPermission = "android.permission.ACTIVITY_RECOGNITION";
    return info;
}

const std::array<SensorInfo, LYA_MOTION_SENSOR_COUNT> kSensors = {
    makeInfo(LYA_MOTION_ACCEL, SensorType::ACCELEROMETER, "accelerometer-lsm6dsm",
             "android.sensor.accelerometer", 8.0f * 9.80665f, kAccelScale, 0.230f),
    makeInfo(LYA_MOTION_GYRO, SensorType::GYROSCOPE, "gyroscope-lsm6dsm",
             "android.sensor.gyroscope", 34.906585f, kGyroScale, 0.650f),
    makeLightInfo(),
    makeProximityInfo(),
    makePressureInfo(),
    makeMagnetometerInfo(),
    makeHubEventInfo(LYA_MOTION_STEP_COUNTER, SensorType::STEP_COUNTER, "step-counter-iomcu",
                     "android.sensor.step_counter", SensorInfo::SENSOR_FLAG_BITS_ON_CHANGE_MODE),
    makeHubEventInfo(LYA_MOTION_STEP_DETECTOR, SensorType::STEP_DETECTOR, "step-detector-iomcu",
                     "android.sensor.step_detector", SensorInfo::SENSOR_FLAG_BITS_SPECIAL_REPORTING_MODE),
    makeHubEventInfo(LYA_MOTION_SIGNIFICANT, SensorType::SIGNIFICANT_MOTION, "significant-motion-iomcu",
                     "android.sensor.significant_motion", SensorInfo::SENSOR_FLAG_BITS_ONE_SHOT_MODE),
};

class MotionService final : public BnSensors {
public:
    MotionService(int fd, bool lightAvailable, bool proximityAvailable, bool pressureAvailable,
                  bool magnetometerAvailable, bool stepEventsAvailable)
        : fd_(fd), available_{true, true, lightAvailable, proximityAvailable, pressureAvailable,
                              magnetometerAvailable, stepEventsAvailable, stepEventsAvailable,
                              stepEventsAvailable} {}

    void startReader() {
        // The service owns the device until the process exits.
        std::thread([this] { readEvents(); }).detach();
        if (hasWakeSensors())
            std::thread([this] { readWakeLockAcks(); }).detach();
    }

    ScopedAStatus getSensorsList(std::vector<SensorInfo>* sensors) override {
        sensors->clear();
        for (const auto& sensor : kSensors) {
            if (validHandle(sensor.sensorHandle)) sensors->push_back(sensor);
        }
        return ScopedAStatus::ok();
    }

    ScopedAStatus initialize(const MQDescriptor<Event, SynchronizedReadWrite>& descriptor,
                             const MQDescriptor<int32_t, SynchronizedReadWrite>& wakeDescriptor,
                             const std::shared_ptr<ISensorsCallback>& callback) override {
        std::lock_guard lock(mutex_);
        if (!callback) return badValue();
        for (const auto& sensor : kSensors) {
            const int32_t handle = sensor.sensorHandle;
            if (!validHandle(handle)) continue;
            auto status = stream(handle, 0);
            if (!status.isOk()) return status;
        }

        std::shared_ptr<WakeQueue> wakeQueue;
        if (hasWakeSensors()) {
            wakeQueue = std::make_shared<WakeQueue>(wakeDescriptor);
            if (!wakeQueue->isValid() || !wakeQueue->getEventFlagWord()) return badValue();
        }

        auto queue = std::make_unique<AidlMessageQueue<Event, SynchronizedReadWrite>>(descriptor);
        EventFlag* eventFlag = nullptr;
        if (!queue->isValid() ||
            EventFlag::createEventFlag(queue->getEventFlagWord(), &eventFlag) != android::OK)
            return badValue();

        if (eventFlag_) EventFlag::deleteEventFlag(&eventFlag_);
        queue_ = std::move(queue);
        eventFlag_ = eventFlag;
        releaseWakeLock();
        wakeQueue_ = std::move(wakeQueue);
        return ScopedAStatus::ok();
    }

    ScopedAStatus activate(int32_t handle, bool enabled) override {
        if (!validHandle(handle)) return badValue();
        std::lock_guard lock(mutex_);
        return stream(handle, enabled ? period_[handle - 1] : 0);
    }

    ScopedAStatus batch(int32_t handle, int64_t periodNs, int64_t latencyNs) override {
        if (!validHandle(handle) || periodNs < 0 || latencyNs < 0) return badValue();
        if (handle == LYA_MOTION_STEP_DETECTOR || handle == LYA_MOTION_SIGNIFICANT)
            return ScopedAStatus::ok();
        if (!periodNs && handle != LYA_MOTION_STEP_COUNTER) return badValue();
        std::lock_guard lock(mutex_);
        const auto& sensor = kSensors[handle - 1];
        const auto periodMs = static_cast<uint32_t>(std::clamp<int64_t>(
                periodNs / 1000000, std::max(1, sensor.minDelayUs / 1000), sensor.maxDelayUs / 1000));
        if (enabled_[handle - 1]) {
            auto status = stream(handle, periodMs);
            if (!status.isOk()) return status;
        }
        period_[handle - 1] = periodMs;
        return ScopedAStatus::ok();
    }

    ScopedAStatus flush(int32_t handle) override {
        if (!validHandle(handle) || handle == LYA_MOTION_SIGNIFICANT) return badValue();
        std::lock_guard lock(mutex_);
        if (!enabled_[handle - 1]) return badValue();
        const uint32_t sensor = handle;
        return ioStatus(ioctl(fd_, LYA_MOTION_FLUSH, &sensor));
    }

    ScopedAStatus setOperationMode(OperationMode mode) override {
        return mode == OperationMode::NORMAL ? ScopedAStatus::ok() : unsupported();
    }

    ScopedAStatus injectSensorData(const Event&) override { return unsupported(); }
    ScopedAStatus registerDirectChannel(const SharedMemInfo&, int32_t*) override {
        return unsupported();
    }
    ScopedAStatus unregisterDirectChannel(int32_t) override { return unsupported(); }
    ScopedAStatus configDirectReport(int32_t, int32_t, RateLevel, int32_t*) override {
        return unsupported();
    }

private:
    using WakeQueue = AidlMessageQueue<int32_t, SynchronizedReadWrite>;

    bool validHandle(int32_t handle) const {
        return handle >= LYA_MOTION_ACCEL && handle <= LYA_MOTION_SENSOR_COUNT &&
               available_[handle - 1];
    }

    bool hasWakeSensors() const {
        return validHandle(LYA_MOTION_PROXIMITY) || validHandle(LYA_MOTION_SIGNIFICANT);
    }

    ScopedAStatus stream(int32_t handle, uint32_t periodMs) {
        const auto index = handle - 1;
        const bool arming = periodMs && !enabled_[index];
        timespec now{};
        if (arming && handle >= LYA_MOTION_STEP_COUNTER) clock_gettime(CLOCK_BOOTTIME, &now);
        const lya_motion_stream request = {static_cast<uint32_t>(handle), periodMs};
        auto status = ioStatus(ioctl(fd_, LYA_MOTION_SET_STREAM, &request));
        if (status.isOk()) {
            enabled_[index] = periodMs != 0;
            if (arming && handle >= LYA_MOTION_STEP_COUNTER)
                armedAtNs_[index] = static_cast<int64_t>(now.tv_sec) * 1000000000 + now.tv_nsec;
            if (arming && handle == LYA_MOTION_STEP_COUNTER) reportedSteps_ = false;
            if (!periodMs && handle == LYA_MOTION_LIGHT) lastLux_ = -1;
            if (!periodMs && handle == LYA_MOTION_PROXIMITY) lastProximity_ = -1;
        }
        return status;
    }

    void readEvents() {
        for (;;) {
            lya_motion_event sample;
            const auto size = TEMP_FAILURE_RETRY(read(fd_, &sample, sizeof(sample)));
            if (size != sizeof(sample)) {
                ALOGE("Motion device read failed: %zd", size);
                std::exit(EXIT_FAILURE);
            }
            if (validHandle(sample.sensor)) publish(sample);
        }
    }

    void releaseWakeLock() {
        outstandingWakeEvents_ = 0;
        if (hasWakeLock_ && release_wake_lock(kWakeLock) == 0) hasWakeLock_ = false;
    }

    void readWakeLockAcks() {
        std::unique_lock lock(mutex_);
        for (;;) {
            wakePending_.wait(lock, [this] { return outstandingWakeEvents_ != 0; });
            const auto deadline = wakeDeadline_;
            const auto timeout = std::chrono::duration_cast<std::chrono::nanoseconds>(
                    deadline - Clock::now()).count();
            if (timeout <= 0) {
                releaseWakeLock();
                continue;
            }

            const auto queue = wakeQueue_;
            int32_t handled = 0;
            lock.unlock();
            const bool read = queue->readBlocking(&handled, 1, 0,
                    WAKE_LOCK_QUEUE_FLAG_BITS_DATA_WRITTEN, timeout);
            lock.lock();
            if (queue != wakeQueue_) continue;
            if (read && handled > 0) {
                outstandingWakeEvents_ -= std::min(outstandingWakeEvents_,
                                                   static_cast<size_t>(handled));
            }
            if (!outstandingWakeEvents_ || Clock::now() >= wakeDeadline_) releaseWakeLock();
        }
    }

    void publish(const lya_motion_event& sample) {
        using Payload = Event::EventPayload;
        std::lock_guard lock(mutex_);
        const auto index = sample.sensor - 1;
        const bool hubEvent = sample.sensor >= LYA_MOTION_STEP_COUNTER;
        if (!queue_ || !enabled_[index] || (hubEvent && sample.timestamp_ns < armedAtNs_[index]))
            return;
        if (hubEvent && !queue_->availableToWrite()) {
            uint32_t state;
            eventFlag_->wait(EVENT_QUEUE_FLAG_BITS_EVENTS_READ, &state, 100000000, true);
        }
        if (!queue_->availableToWrite()) return;

        Event event;
        const bool proximity = sample.sensor == LYA_MOTION_PROXIMITY;
        const bool trigger = sample.sensor == LYA_MOTION_SIGNIFICANT;
        const auto& sensor = kSensors[index];
        const bool wake = sensor.flags & SensorInfo::SENSOR_FLAG_BITS_WAKE_UP;
        event.sensorHandle = sample.sensor;
        if (sample.flush) {
            event.sensorType = SensorType::META_DATA;
            event.payload.set<Payload::Tag::meta>(
                    Payload::MetaData{Payload::MetaData::MetaDataEventType::META_DATA_FLUSH_COMPLETE});
        } else {
            event.timestamp = sample.timestamp_ns;
            event.sensorType = sensor.type;
            if (sample.sensor == LYA_MOTION_LIGHT) {
                const int32_t lux = sample.xyz[0];
                if (lux < 0 || lux > sensor.maxRange || lux == lastLux_) return;
                event.payload.set<Payload::Tag::scalar>(static_cast<float>(lux));
            } else if (proximity) {
                // Firmware TAG_PS reports zero for near and nonzero for far.
                const bool far = sample.xyz[0] != 0;
                if (far == lastProximity_) return;
                event.payload.set<Payload::Tag::scalar>(far ? kProximityFarCm : 0.0f);
            } else if (sample.sensor == LYA_MOTION_PRESSURE) {
                const float hpa = sample.xyz[0] * kPressureScale;
                if (hpa <= 0.0f || hpa > sensor.maxRange) return;
                event.payload.set<Payload::Tag::scalar>(hpa);
            } else if (sample.sensor == LYA_MOTION_STEP_COUNTER) {
                const auto steps = static_cast<uint32_t>(sample.xyz[0]);
                if (steps < lastStepCount_ || (reportedSteps_ && steps == lastStepCount_)) return;
                event.payload.set<Payload::Tag::stepCount>(steps);
            } else if (trigger || sample.sensor == LYA_MOTION_STEP_DETECTOR) {
                event.payload.set<Payload::Tag::scalar>(1.0f);
            } else {
                const float scale = sensor.resolution;
                event.payload.set<Payload::Tag::vec3>(
                        Payload::Vec3{sample.xyz[0] * scale, sample.xyz[1] * scale,
                         sample.xyz[2] * scale,
                         static_cast<SensorStatus>(std::clamp(sample.accuracy, 0, 3))});
            }
        }

        if (wake && !hasWakeLock_)
            hasWakeLock_ = acquire_wake_lock(PARTIAL_WAKE_LOCK, kWakeLock) == 0;
        if (queue_->write(&event, 1)) {
            if (event.sensorType == SensorType::LIGHT) lastLux_ = sample.xyz[0];
            if (event.sensorType == SensorType::STEP_COUNTER) {
                lastStepCount_ = static_cast<uint32_t>(sample.xyz[0]);
                reportedSteps_ = true;
            }
            if (trigger) {
                auto status = stream(sample.sensor, 0);
                enabled_[index] = false;
                if (!status.isOk()) ALOGE("Cannot disarm significant motion: %s",
                                         status.getDescription().c_str());
            }
            if (wake) {
                if (proximity && !sample.flush) lastProximity_ = sample.xyz[0] != 0;
                ++outstandingWakeEvents_;
                wakeDeadline_ = Clock::now() + std::chrono::seconds(WAKE_LOCK_TIMEOUT_SECONDS);
                wakePending_.notify_one();
            }
            eventFlag_->wake(EVENT_QUEUE_FLAG_BITS_READ_AND_PROCESS);
        } else if (wake && !outstandingWakeEvents_) {
            releaseWakeLock();
        }
    }

    const int fd_;
    const std::array<bool, LYA_MOTION_SENSOR_COUNT> available_;
    std::mutex mutex_;
    std::array<uint32_t, LYA_MOTION_SENSOR_COUNT> period_ = {
        20, 20, LYA_LIGHT_MIN_PERIOD_MS, LYA_PROXIMITY_MIN_PERIOD_MS, 500, 20,
        LYA_MOTION_EVENT_PERIOD_MS, LYA_MOTION_EVENT_PERIOD_MS, LYA_MOTION_EVENT_PERIOD_MS,
    };
    std::array<bool, LYA_MOTION_SENSOR_COUNT> enabled_{};
    std::array<int64_t, LYA_MOTION_SENSOR_COUNT> armedAtNs_{};
    int32_t lastLux_ = -1;
    int32_t lastProximity_ = -1;
    uint32_t lastStepCount_ = 0;
    bool reportedSteps_ = false;
    std::unique_ptr<AidlMessageQueue<Event, SynchronizedReadWrite>> queue_;
    EventFlag* eventFlag_ = nullptr;
    std::shared_ptr<WakeQueue> wakeQueue_;
    std::condition_variable wakePending_;
    Clock::time_point wakeDeadline_;
    size_t outstandingWakeEvents_ = 0;
    bool hasWakeLock_ = false;
};
}  // namespace

int main(int argc, char** argv) {
    const bool startHub = argc == 2 && !strcmp(argv[1], "--start-hub");
    if (argc != 1 && !startHub) return EXIT_FAILURE;
    const int fd = openMotionDevice(startHub);
    if (fd < 0) {
        ALOGE("Cannot open the sensor hub event device: %s", strerror(errno));
        return EXIT_FAILURE;
    }
    uint32_t lightAvailable = 0;
    uint32_t proximityAvailable = 0;
    uint32_t pressureAvailable = 0;
    uint32_t magnetometerAvailable = 0;
    uint32_t stepEventsAvailable = 0;
    if ((ioctl(fd, LYA_MOTION_GET_LIGHT, &lightAvailable) < 0 && errno != ENOTTY) ||
        (ioctl(fd, LYA_MOTION_GET_PROXIMITY, &proximityAvailable) < 0 && errno != ENOTTY) ||
        (ioctl(fd, LYA_MOTION_GET_PRESSURE, &pressureAvailable) < 0 && errno != ENOTTY) ||
        (ioctl(fd, LYA_MOTION_GET_MAGNETOMETER, &magnetometerAvailable) < 0 && errno != ENOTTY) ||
        (ioctl(fd, LYA_MOTION_GET_STEP_EVENTS, &stepEventsAvailable) < 0 && errno != ENOTTY)) {
        ALOGE("Cannot query optional sensor support: %s", strerror(errno));
        close(fd);
        return EXIT_FAILURE;
    }
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<MotionService>(
            fd, lightAvailable != 0, proximityAvailable != 0, pressureAvailable != 0,
            magnetometerAvailable != 0, stepEventsAvailable != 0);
    if (AServiceManager_addService(service->asBinder().get(),
                                   "android.hardware.sensors.ISensors/default") != STATUS_OK) {
        return EXIT_FAILURE;
    }
    service->startReader();
    ABinderProcess_joinThreadPool();
    return EXIT_FAILURE;
}
