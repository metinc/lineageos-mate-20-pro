// SPDX-License-Identifier: Apache-2.0
#include "Thermal.h"
#include <algorithm>
#include <cmath>
#include <limits>

namespace lya {
namespace {
ndk::ScopedAStatus invalid(const char* message) {
    return ndk::ScopedAStatus::fromExceptionCodeWithMessage(EX_ILLEGAL_ARGUMENT, message);
}
ndk::ScopedAStatus error(const std::exception& e) {
    return ndk::ScopedAStatus::fromExceptionCodeWithMessage(EX_ILLEGAL_STATE, e.what());
}
hal::TemperatureType type(Kind k) {
    return k == Kind::Cpu ? hal::TemperatureType::CPU : k == Kind::Gpu ? hal::TemperatureType::GPU : hal::TemperatureType::BATTERY;
}
std::vector<hal::Temperature> readTemperatures(ThermalState& state) {
    std::vector<hal::Temperature> result;
    for (const auto& s : state.temperatures()) {
        hal::Temperature t;
        t.type = type(s.kind); t.name = s.name; t.value = s.celsius;
        t.throttlingStatus = static_cast<hal::ThrottlingSeverity>(s.severity);
        result.push_back(t);
    }
    return result;
}
std::vector<hal::CoolingDevice> readCooling(ThermalState& state) {
    std::vector<hal::CoolingDevice> result;
    for (const auto& c : state.cooling()) {
        hal::CoolingDevice d;
        d.type = c.kind == Kind::Cpu ? hal::CoolingType::CPU : hal::CoolingType::GPU;
        d.name = c.name; d.value = c.state;
        result.push_back(d);
    }
    return result;
}
template<class C> bool same(const std::shared_ptr<C>& a, const std::shared_ptr<C>& b) {
    return a->asBinder().get() == b->asBinder().get();
}
template<class S, class C> ndk::ScopedAStatus add(std::vector<S>& subscriptions, const std::shared_ptr<C>& cb, S item) {
    if (!cb) return invalid("Null callback");
    for (const auto& s : subscriptions) if (same(s.callback, cb)) return invalid("Callback already registered");
    subscriptions.push_back(std::move(item));
    return ndk::ScopedAStatus::ok();
}
template<class S, class C> ndk::ScopedAStatus remove(std::vector<S>& subscriptions, const std::shared_ptr<C>& cb) {
    if (!cb) return invalid("Null callback");
    auto it = std::find_if(subscriptions.begin(), subscriptions.end(), [&](const auto& s) {return same(s.callback, cb);});
    if (it == subscriptions.end()) return invalid("Callback not registered");
    subscriptions.erase(it);
    return ndk::ScopedAStatus::ok();
}
template<class T, class Type> void filter(std::vector<T>* values, Type type) {
    std::erase_if(*values, [&](const auto& v) {return v.type != type;});
}
}
Thermal::Thermal(std::filesystem::path root) : state_(std::move(root)) {
    state_.initialize(); // Refuse registration with missing or invalid unified hardware nodes.
    worker_ = std::thread(&Thermal::monitor, this);
}
Thermal::~Thermal() {
    {std::lock_guard lock(mutex_); stopping_ = true;}
    condition_.notify_all();
    worker_.join();
}
ndk::ScopedAStatus Thermal::getTemperatures(std::vector<hal::Temperature>* out) {
    std::lock_guard lock(mutex_);
    try {*out = readTemperatures(state_); return ndk::ScopedAStatus::ok();} catch (const std::exception& e) {return error(e);}
}
ndk::ScopedAStatus Thermal::getTemperaturesWithType(hal::TemperatureType t, std::vector<hal::Temperature>* out) {
    auto result = getTemperatures(out); if (result.isOk()) filter(out, t); return result;
}
ndk::ScopedAStatus Thermal::getCoolingDevices(std::vector<hal::CoolingDevice>* out) {
    std::lock_guard lock(mutex_);
    try {*out = readCooling(state_); return ndk::ScopedAStatus::ok();} catch (const std::exception& e) {return error(e);}
}
ndk::ScopedAStatus Thermal::getCoolingDevicesWithType(hal::CoolingType t, std::vector<hal::CoolingDevice>* out) {
    auto result = getCoolingDevices(out); if (result.isOk()) filter(out, t); return result;
}
ndk::ScopedAStatus Thermal::getTemperatureThresholds(std::vector<hal::TemperatureThreshold>* out) {
    out->clear();
    for (auto [name, kind] : {std::pair{"cluster0", Kind::Cpu}, {"cluster1", Kind::Cpu}, {"gpu", Kind::Gpu}, {"battery", Kind::Battery}}) {
        hal::TemperatureThreshold t; t.name = name; t.type = type(kind);
        auto hot = ThermalState::thresholds(kind);
        t.hotThrottlingThresholds.assign(hot.begin(), hot.end());
        t.coldThrottlingThresholds.assign(7, std::numeric_limits<float>::quiet_NaN());
        out->push_back(t);
    }
    return ndk::ScopedAStatus::ok();
}
ndk::ScopedAStatus Thermal::getTemperatureThresholdsWithType(hal::TemperatureType t, std::vector<hal::TemperatureThreshold>* out) {
    auto result = getTemperatureThresholds(out); filter(out, t); return result;
}
ndk::ScopedAStatus Thermal::subscribe(const std::shared_ptr<hal::IThermalChangedCallback>& cb, hal::TemperatureType t, bool all) {
    std::lock_guard lock(mutex_);
    return add(temperatures_, cb, TempSubscription{cb, t, all});
}
ndk::ScopedAStatus Thermal::registerThermalChangedCallback(const std::shared_ptr<hal::IThermalChangedCallback>& cb) {
    return subscribe(cb, hal::TemperatureType::UNKNOWN, true);
}
ndk::ScopedAStatus Thermal::registerThermalChangedCallbackWithType(const std::shared_ptr<hal::IThermalChangedCallback>& cb, hal::TemperatureType t) {
    return subscribe(cb, t, false);
}
ndk::ScopedAStatus Thermal::unregisterThermalChangedCallback(const std::shared_ptr<hal::IThermalChangedCallback>& cb) {
    std::lock_guard lock(mutex_); return remove(temperatures_, cb);
}
ndk::ScopedAStatus Thermal::registerCoolingDeviceChangedCallbackWithType(const std::shared_ptr<hal::ICoolingDeviceChangedCallback>& cb, hal::CoolingType t) {
    std::lock_guard lock(mutex_); return add(cooling_, cb, CoolSubscription{cb, t, false});
}
ndk::ScopedAStatus Thermal::unregisterCoolingDeviceChangedCallback(const std::shared_ptr<hal::ICoolingDeviceChangedCallback>& cb) {
    std::lock_guard lock(mutex_); return remove(cooling_, cb);
}
ndk::ScopedAStatus Thermal::forecastSkinTemperature(int32_t seconds, float*) {
    if (seconds < 0) return invalid("Negative forecast interval");
    return ndk::ScopedAStatus::fromExceptionCodeWithMessage(EX_UNSUPPORTED_OPERATION, "No calibrated skin sensor or forecasting model");
}
void Thermal::monitor() {
    std::vector<hal::Temperature> oldTemperatures;
    std::vector<hal::CoolingDevice> oldCooling;
    for (;;) {
        std::unique_lock lock(mutex_);
        if (condition_.wait_for(lock, std::chrono::seconds(1), [&] {return stopping_;})) return;
        auto temps = readTemperatures(state_);
        std::vector<hal::CoolingDevice> devices;
        try {devices = readCooling(state_);} catch (const std::exception&) { /* API reports the error, never a fabricated zero. */ }
        std::erase_if(temperatures_, [](const auto& s) {return !AIBinder_isAlive(s.callback->asBinder().get());});
        std::erase_if(cooling_, [](const auto& s) {return !AIBinder_isAlive(s.callback->asBinder().get());});
        auto tempSubscriptions = temperatures_;
        auto coolSubscriptions = cooling_;
        lock.unlock(); // Binder callbacks must never run under the state/registration lock.
        for (size_t i = 0; i < temps.size(); ++i) {
            if (oldTemperatures.size() == temps.size() &&
                temps[i].throttlingStatus == oldTemperatures[i].throttlingStatus &&
                std::isnan(temps[i].value) == std::isnan(oldTemperatures[i].value)) continue;
            for (const auto& s : tempSubscriptions)
                if (s.all || s.type == temps[i].type) (void)s.callback->notifyThrottling(temps[i]);
        }
        for (size_t i = 0; i < devices.size(); ++i) {
            if (oldCooling.size() == devices.size() && devices[i].value == oldCooling[i].value) continue;
            for (const auto& s : coolSubscriptions)
                if (s.type == devices[i].type) (void)s.callback->notifyCoolingDeviceChanged(devices[i]);
        }
        oldTemperatures = std::move(temps);
        if (!devices.empty()) oldCooling = std::move(devices);
    }
}
}
