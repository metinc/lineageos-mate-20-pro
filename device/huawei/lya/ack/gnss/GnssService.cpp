// SPDX-License-Identifier: Apache-2.0

#define LOG_TAG "LyaGnss"

#include <aidl/android/hardware/gnss/BnGnss.h>
#include <android/binder_manager.h>
#include <android/binder_process.h>
#include <dlfcn.h>
#include <hardware/gps.h>
#include <log/log.h>
#include <time.h>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <iterator>
#include <mutex>

namespace {

using namespace aidl::android::hardware::gnss;
using ndk::ScopedAStatus;

std::mutex callbackMutex;
std::shared_ptr<IGnssCallback> callback;
bool reportSv;
bool reportNmea;

std::shared_ptr<IGnssCallback> getCallback() {
    std::lock_guard lock(callbackMutex);
    return callback;
}

void reportLocation(GpsLocation* fix) {
    auto client = getCallback();
    if (!client || !fix || fix->size < sizeof(*fix) ||
        !(fix->flags & GPS_LOCATION_HAS_LAT_LONG) ||
        !std::isfinite(fix->latitude) || !std::isfinite(fix->longitude) ||
        std::abs(fix->latitude) > 90 || std::abs(fix->longitude) > 180) {
        return;
    }
    GnssLocation location{};
    location.gnssLocationFlags = fix->flags & (GPS_LOCATION_HAS_LAT_LONG | GPS_LOCATION_HAS_ALTITUDE |
                                               GPS_LOCATION_HAS_SPEED | GPS_LOCATION_HAS_BEARING |
                                               GPS_LOCATION_HAS_ACCURACY);
    location.latitudeDegrees = fix->latitude;
    location.longitudeDegrees = fix->longitude;
    location.altitudeMeters = fix->altitude;
    location.speedMetersPerSec = fix->speed;
    location.bearingDegrees = fix->bearing;
    location.horizontalAccuracyMeters = fix->accuracy;
    location.timestampMillis = fix->timestamp;
    // This legacy ABI carries UTC only. Timestamp receipt in the same clock domain as framework.
    timespec now{};
    if (clock_gettime(CLOCK_BOOTTIME, &now) == 0) {
        location.elapsedRealtime.flags = ElapsedRealtime::HAS_TIMESTAMP_NS;
        location.elapsedRealtime.timestampNs = static_cast<int64_t>(now.tv_sec) * 1000000000 +
                                               now.tv_nsec;
    }
    client->gnssLocationCb(location);
}

void reportStatus(GpsStatus* status) {
    auto client = getCallback();
    if (client && status) {
        client->gnssStatusCb(static_cast<IGnssCallback::GnssStatusValue>(status->status));
    }
}

void reportSatellites(GnssSvStatus* status) {
    std::unique_lock lock(callbackMutex);
    auto client = reportSv ? callback : nullptr;
    lock.unlock();
    if (!client || !status || status->size < sizeof(*status)) {
        return;
    }
    const int count = std::clamp(status->num_svs, 0, static_cast<int>(std::size(status->gnss_sv_list)));
    std::vector<IGnssCallback::GnssSvInfo> satellites;
    satellites.reserve(count);
    for (int i = 0; i < count; ++i) {
        const auto& satellite = status->gnss_sv_list[i];
        satellites.push_back({
            .svid = satellite.svid,
            .constellation = static_cast<
                    aidl::android::hardware::gnss::GnssConstellationType>(satellite.constellation),
            .cN0Dbhz = satellite.c_n0_dbhz,
            .elevationDegrees = satellite.elevation,
            .azimuthDegrees = satellite.azimuth,
            .svFlag = satellite.flags & (GNSS_SV_FLAGS_HAS_EPHEMERIS_DATA |
                                         GNSS_SV_FLAGS_HAS_ALMANAC_DATA | GNSS_SV_FLAGS_USED_IN_FIX),
        });
    }
    client->gnssSvStatusCb(satellites);
}

void reportSentence(GpsUtcTime timestamp, const char* sentence, int size) {
    std::unique_lock lock(callbackMutex);
    auto client = reportNmea ? callback : nullptr;
    lock.unlock();
    if (client && sentence && size > 0 && size <= 1024) {
        client->gnssNmeaCb(timestamp, std::string(sentence, size));
    }
}

struct ReceiverThread {
    std::string name;
    void (*start)(void*);
    void* data;
};

pthread_t createThread(const char* name, void (*start)(void*), void* data) {
    auto context = std::make_unique<ReceiverThread>(ReceiverThread{name ? name : "", start, data});
    pthread_t thread{};
    auto* pending = context.release();
    if (pthread_create(&thread, nullptr, [](void* arg) -> void* {
            std::unique_ptr<ReceiverThread> worker(static_cast<ReceiverThread*>(arg));
            pthread_setname_np(pthread_self(), worker->name.substr(0, 15).c_str());
            worker->start(worker->data);
            return nullptr;
        }, pending)) {
        delete pending;
        return {};
    }
    return thread;
}

GpsCallbacks callbacks{
    .size = sizeof(GpsCallbacks),
    .location_cb = reportLocation,
    .status_cb = reportStatus,
    .sv_status_cb = [](GpsSvStatus*) {},
    .nmea_cb = reportSentence,
    .set_capabilities_cb = [](uint32_t capabilities) {
        if (auto client = getCallback()) {
            client->gnssSetCapabilitiesCb(capabilities & (GPS_CAPABILITY_SCHEDULING |
                                                           GPS_CAPABILITY_ON_DEMAND_TIME));
        }
    },
    .acquire_wakelock_cb = [] {
        if (auto client = getCallback()) client->gnssAcquireWakelockCb();
    },
    .release_wakelock_cb = [] {
        if (auto client = getCallback()) client->gnssReleaseWakelockCb();
    },
    .create_thread_cb = createThread,
    .request_utc_time_cb = [] {
        if (auto client = getCallback()) client->gnssRequestTimeCb();
    },
    .set_system_info_cb = [](const GnssSystemInfo* info) {
        if (auto client = getCallback(); client && info) {
            client->gnssSetSystemInfoCb({.yearOfHw = info->year_of_hw, .name = "HiSilicon HI1103"});
        }
    },
    .gnss_sv_status_cb = reportSatellites,
};

ScopedAStatus result(int error) {
    if (!error) return ScopedAStatus::ok();
    ALOGE("HI1103 GPS request failed: %d", error);
    return ScopedAStatus::fromServiceSpecificError(IGnss::ERROR_GENERIC);
}

class LyaGnss final : public BnGnss {
  public:
    explicit LyaGnss(const GpsInterface& receiver) : receiver(receiver) {}

    ScopedAStatus setCallback(const std::shared_ptr<IGnssCallback>& client) override {
        if (!client) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        if (initialized) {
            auto status = close();
            if (!status.isOk()) return status;
        }
        {
            std::lock_guard lock(callbackMutex);
            callback = client;
        }
        int error = receiver.init(&callbacks);
        initialized = error == 0;
        if (error) {
            std::lock_guard lock(callbackMutex);
            callback.reset();
        }
        return result(error);
    }

    ScopedAStatus start() override {
        if (!initialized) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_STATE);
        if (started) return ScopedAStatus::ok();
        int error = receiver.start();
        started = error == 0;
        return result(error);
    }

    ScopedAStatus stop() override {
        if (!started) return ScopedAStatus::ok();
        int error = receiver.stop();
        if (!error) started = false;
        return result(error);
    }

    ScopedAStatus close() override {
        auto status = stop();
        if (initialized) receiver.cleanup();
        initialized = started = false;
        std::lock_guard lock(callbackMutex);
        callback.reset();
        reportSv = reportNmea = false;
        return status;
    }

    ScopedAStatus injectTime(int64_t timeMs, int64_t referenceMs, int uncertaintyMs) override {
        if (!initialized) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_STATE);
        return result(receiver.inject_time(timeMs, referenceMs, uncertaintyMs));
    }

    ScopedAStatus injectLocation(const GnssLocation& location) override {
        if (!initialized) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_STATE);
        return result(receiver.inject_location(location.latitudeDegrees, location.longitudeDegrees,
                                               location.horizontalAccuracyMeters));
    }

    ScopedAStatus injectBestLocation(const GnssLocation& location) override {
        return injectLocation(location);
    }

    ScopedAStatus deleteAidingData(GnssAidingData flags) override {
        if (!initialized) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_STATE);
        receiver.delete_aiding_data(static_cast<GpsAidingData>(flags));
        return ScopedAStatus::ok();
    }

    ScopedAStatus setPositionMode(const PositionModeOptions& options) override {
        if (!initialized) return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_STATE);
        if (options.minIntervalMs < 0 || options.preferredAccuracyMeters < 0 ||
            options.preferredTimeMs < 0) {
            return ScopedAStatus::fromExceptionCode(EX_ILLEGAL_ARGUMENT);
        }
        return result(receiver.set_position_mode(
                GPS_POSITION_MODE_STANDALONE, static_cast<GpsPositionRecurrence>(options.recurrence),
                options.minIntervalMs, options.preferredAccuracyMeters, options.preferredTimeMs));
    }

    ScopedAStatus startSvStatus() override { return report(reportSv, true); }
    ScopedAStatus stopSvStatus() override { return report(reportSv, false); }
    ScopedAStatus startNmea() override { return report(reportNmea, true); }
    ScopedAStatus stopNmea() override { return report(reportNmea, false); }

    // Android 17 JNI wraps a successful nullable result without testing the
    // returned Binder. Report unsupported extensions with an exception.
    ScopedAStatus getExtensionPsds(std::shared_ptr<IGnssPsds>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionGnssBatching(std::shared_ptr<IGnssBatching>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionGnssGeofence(std::shared_ptr<IGnssGeofence>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionGnssNavigationMessage(
            std::shared_ptr<IGnssNavigationMessageInterface>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionMeasurementCorrections(
            std::shared_ptr<measurement_corrections::IMeasurementCorrectionsInterface>*) override {
        return unsupported();
    }

    ScopedAStatus getExtensionGnssConfiguration(std::shared_ptr<IGnssConfiguration>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionGnssMeasurement(std::shared_ptr<IGnssMeasurementInterface>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionGnssPowerIndication(std::shared_ptr<IGnssPowerIndication>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionAGnss(std::shared_ptr<IAGnss>*) override { return unsupported(); }
    ScopedAStatus getExtensionAGnssRil(std::shared_ptr<IAGnssRil>*) override { return unsupported(); }
    ScopedAStatus getExtensionGnssDebug(std::shared_ptr<IGnssDebug>*) override { return unsupported(); }
    ScopedAStatus getExtensionGnssVisibilityControl(
            std::shared_ptr<visibility_control::IGnssVisibilityControl>*) override {
        return unsupported();
    }
    ScopedAStatus getExtensionGnssAntennaInfo(std::shared_ptr<IGnssAntennaInfo>*) override {
        return unsupported();
    }

  private:
    static ScopedAStatus report(bool& enabled, bool value) {
        std::lock_guard lock(callbackMutex);
        enabled = value;
        return ScopedAStatus::ok();
    }

    static ScopedAStatus unsupported() {
        return ScopedAStatus::fromExceptionCode(EX_UNSUPPORTED_OPERATION);
    }

    // Only the single Binder request thread calls the receiver control interface.
    const GpsInterface& receiver;
    bool initialized = false;
    bool started = false;
};

const GpsInterface* loadReceiver() {
    constexpr char moduleId[] = "gps.hisi";
    void* library = dlopen("gps.hisi.default.so", RTLD_NOW | RTLD_LOCAL);
    if (!library) {
        ALOGE("Cannot load the HI1103 GPS module: %s", dlerror());
        return nullptr;
    }
    auto* module = static_cast<hw_module_t*>(dlsym(library, HAL_MODULE_INFO_SYM_AS_STR));
    if (!module || module->tag != HARDWARE_MODULE_TAG || !module->id ||
        strcmp(module->id, moduleId) || !module->methods || !module->methods->open) {
        return nullptr;
    }
    module->dso = library;
    hw_device_t* device = nullptr;
    if (module->methods->open(module, moduleId, &device) || !device ||
        device->tag != HARDWARE_DEVICE_TAG) {
        return nullptr;
    }
    auto* gps = reinterpret_cast<gps_device_t*>(device);
    return gps->get_gps_interface ? gps->get_gps_interface(gps) : nullptr;
}

}  // namespace

int main() {
    const GpsInterface* receiver = loadReceiver();
    if (!receiver || receiver->size < sizeof(*receiver) || !receiver->init || !receiver->start ||
        !receiver->stop || !receiver->cleanup || !receiver->inject_time || !receiver->inject_location ||
        !receiver->delete_aiding_data || !receiver->set_position_mode) {
        ALOGE("Invalid HI1103 GPS interface");
        return 1;
    }
    ABinderProcess_setThreadPoolMaxThreadCount(0);
    auto service = ndk::SharedRefBase::make<LyaGnss>(*receiver);
    const std::string name = std::string(IGnss::descriptor) + "/default";
    if (AServiceManager_addService(service->asBinder().get(), name.c_str()) != STATUS_OK) {
        ALOGE("Cannot register %s", name.c_str());
        return 1;
    }
    ABinderProcess_joinThreadPool();
    return 1;
}
