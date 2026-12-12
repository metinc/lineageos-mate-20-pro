// SPDX-License-Identifier: Apache-2.0
#include "Thermal.h"
#include <aidl/android/hardware/thermal/BnThermalChangedCallback.h>
#include <aidl/android/hardware/thermal/BnCoolingDeviceChangedCallback.h>
#include <android/binder_process.h>
#include <cassert>
#include <iostream>

namespace h = lya::hal;
struct TemperatureCallback final : h::BnThermalChangedCallback {
    ndk::ScopedAStatus notifyThresholdChanged(const h::TemperatureThreshold&) override {return ndk::ScopedAStatus::ok();}
    ndk::ScopedAStatus notifyThrottling(const h::Temperature&) override {return ndk::ScopedAStatus::ok();}
};
struct CoolingCallback final : h::BnCoolingDeviceChangedCallback {
    ndk::ScopedAStatus notifyCoolingDeviceChanged(const h::CoolingDevice&) override {return ndk::ScopedAStatus::ok();}
};
int main() {
    ABinderProcess_setThreadPoolMaxThreadCount(1);
    ABinderProcess_startThreadPool();
    auto service = ndk::SharedRefBase::make<lya::Thermal>();
    std::vector<h::Temperature> temperatures, cpu;
    std::vector<h::CoolingDevice> cooling;
    std::vector<h::TemperatureThreshold> thresholds;
    assert(service->getTemperatures(&temperatures).isOk() && temperatures.size() == 4);
    assert(service->getTemperaturesWithType(h::TemperatureType::CPU, &cpu).isOk() && cpu.size() == 2);
    assert(service->getTemperaturesWithType(h::TemperatureType::SKIN, &cpu).isOk() && cpu.empty());
    assert(service->getCoolingDevices(&cooling).isOk() && cooling.size() == 4);
    assert(service->getTemperatureThresholds(&thresholds).isOk() && thresholds.size() == 4);
    auto callback = ndk::SharedRefBase::make<TemperatureCallback>();
    auto cdev = ndk::SharedRefBase::make<CoolingCallback>();
    assert(service->registerThermalChangedCallback(nullptr).getExceptionCode() == EX_ILLEGAL_ARGUMENT);
    assert(service->registerThermalChangedCallback(callback).isOk());
    assert(service->registerThermalChangedCallbackWithType(callback, h::TemperatureType::CPU).getExceptionCode() == EX_ILLEGAL_ARGUMENT);
    assert(service->unregisterThermalChangedCallback(callback).isOk());
    assert(service->unregisterThermalChangedCallback(callback).getExceptionCode() == EX_ILLEGAL_ARGUMENT);
    assert(service->registerCoolingDeviceChangedCallbackWithType(cdev, h::CoolingType::GPU).isOk());
    assert(service->unregisterCoolingDeviceChangedCallback(cdev).isOk());
    float forecast;
    assert(service->forecastSkinTemperature(-1, &forecast).getExceptionCode() == EX_ILLEGAL_ARGUMENT);
    assert(service->forecastSkinTemperature(0, &forecast).getExceptionCode() == EX_UNSUPPORTED_OPERATION);
    for (const auto& t : temperatures) std::cout << "TEMPERATURE " << t.name << ' ' << t.value << " C severity=" << static_cast<int>(t.throttlingStatus) << '\n';
    for (const auto& c : cooling) std::cout << "COOLING " << c.name << " state=" << c.value << '\n';
    std::cout << "THERMAL_HAL_LOCAL_API_LIVE_PROBE_PASS\n";
}
