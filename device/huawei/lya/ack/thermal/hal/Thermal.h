// SPDX-License-Identifier: Apache-2.0
#pragma once
#include "ThermalState.h"
#include <aidl/android/hardware/thermal/BnThermal.h>
#include <condition_variable>
#include <mutex>
#include <thread>

namespace lya {
namespace hal = aidl::android::hardware::thermal;
class Thermal final : public hal::BnThermal {
  public:
    explicit Thermal(std::filesystem::path root = "/sys/class/thermal");
    ~Thermal() override;
    ndk::ScopedAStatus getTemperatures(std::vector<hal::Temperature>*) override;
    ndk::ScopedAStatus getTemperaturesWithType(hal::TemperatureType, std::vector<hal::Temperature>*) override;
    ndk::ScopedAStatus getCoolingDevices(std::vector<hal::CoolingDevice>*) override;
    ndk::ScopedAStatus getCoolingDevicesWithType(hal::CoolingType, std::vector<hal::CoolingDevice>*) override;
    ndk::ScopedAStatus getTemperatureThresholds(std::vector<hal::TemperatureThreshold>*) override;
    ndk::ScopedAStatus getTemperatureThresholdsWithType(hal::TemperatureType, std::vector<hal::TemperatureThreshold>*) override;
    ndk::ScopedAStatus registerThermalChangedCallback(const std::shared_ptr<hal::IThermalChangedCallback>&) override;
    ndk::ScopedAStatus registerThermalChangedCallbackWithType(const std::shared_ptr<hal::IThermalChangedCallback>&, hal::TemperatureType) override;
    ndk::ScopedAStatus unregisterThermalChangedCallback(const std::shared_ptr<hal::IThermalChangedCallback>&) override;
    ndk::ScopedAStatus registerCoolingDeviceChangedCallbackWithType(const std::shared_ptr<hal::ICoolingDeviceChangedCallback>&, hal::CoolingType) override;
    ndk::ScopedAStatus unregisterCoolingDeviceChangedCallback(const std::shared_ptr<hal::ICoolingDeviceChangedCallback>&) override;
    ndk::ScopedAStatus forecastSkinTemperature(int32_t, float*) override;
  private:
    template<class Callback, class Type> struct Subscription {std::shared_ptr<Callback> callback; Type type; bool all;};
    using TempSubscription = Subscription<hal::IThermalChangedCallback, hal::TemperatureType>;
    using CoolSubscription = Subscription<hal::ICoolingDeviceChangedCallback, hal::CoolingType>;
    ThermalState state_;
    std::mutex mutex_;
    std::condition_variable condition_;
    bool stopping_ = false;
    std::thread worker_;
    std::vector<TempSubscription> temperatures_;
    std::vector<CoolSubscription> cooling_;
    ndk::ScopedAStatus subscribe(const std::shared_ptr<hal::IThermalChangedCallback>&, hal::TemperatureType, bool);
    void monitor();
};
}
