// SPDX-License-Identifier: Apache-2.0
#include "ThermalState.h"
#include <algorithm>
#include <charconv>
#include <cmath>
#include <fstream>
#include <iterator>
#include <limits>
#include <stdexcept>
#include <string_view>

namespace lya {
namespace {
constexpr std::array<const char*, 4> zones = {"cluster0", "cluster1", "gpu", "battery"};
constexpr std::array<const char*, 4> devices = {
    "cpufreq-cpu0", "cpufreq-cpu4", "cpufreq-cpu6", "lya-gpu-frequency"};
constexpr std::array<Kind, 4> kinds = {Kind::Cpu, Kind::Cpu, Kind::Gpu, Kind::Battery};
std::string text(const std::filesystem::path& path) {
    std::ifstream file(path);
    if (!file) throw std::runtime_error("Cannot read " + path.string());
    std::string s((std::istreambuf_iterator<char>(file)), {});
    if (file.bad()) throw std::runtime_error("Read failed: " + path.string());
    while (!s.empty() && (s.back() == '\n' || s.back() == '\r')) s.pop_back();
    return s;
}
long number(const std::filesystem::path& path, long low, long high) {
    auto s = text(path);
    long value;
    auto [end, error] = std::from_chars(s.data(), s.data() + s.size(), value);
    if (error != std::errc() || end != s.data() + s.size() || value < low || value > high)
        throw std::runtime_error("Invalid value: " + path.string());
    return value;
}
// These severities describe the existing kernel trips, not a calibrated skin model.
int severity(Kind kind, long mc, int previous) {
    if (kind != Kind::Battery && mc >= (kind == Kind::Gpu ? 85000 : 105000)) return 6;
    const long hot = kind == Kind::Battery ? 42000 : 70000;
    const long release = kind == Kind::Battery ? 40000 : 65000;
    return mc >= hot || (previous >= 2 && mc >= release) ? 2 : 0;
}
}
void ThermalState::initialize() {
    if (ready_) return;
    std::array<std::filesystem::path, 4> found_zones{}, found_devices{};
    for (const auto& entry : std::filesystem::directory_iterator(root_)) {
        const auto filename = entry.path().filename().string();
        bool zone = filename.rfind("thermal_zone", 0) == 0;
        bool device = filename.rfind("cooling_device", 0) == 0;
        if (!zone && !device) continue;
        auto name = text(entry.path() / "type");
        const auto& names = zone ? zones : devices;
        auto it = std::find(names.begin(), names.end(), name);
        if (it == names.end()) continue; // Never duplicate lya-battery or invent skin sensors.
        auto& target = (zone ? found_zones : found_devices)[it - names.begin()];
        if (!target.empty()) throw std::runtime_error("Duplicate thermal device: " + name);
        target = entry.path();
    }
    for (size_t i = 0; i < zones.size(); ++i) {
        if (found_zones[i].empty() || found_devices[i].empty())
            throw std::runtime_error("Incomplete unified LYA thermal inventory");
        (void)number(found_zones[i] / "temp", -40000, 125000);
        auto maximum = number(found_devices[i] / "max_state", 1, 1024);
        (void)number(found_devices[i] / "cur_state", 0, maximum);
    }
    zones_ = found_zones;
    devices_ = found_devices;
    ready_ = true;
}
std::vector<Sensor> ThermalState::temperatures() {
    if (!ready_) throw std::runtime_error("Thermal inventory not initialized");
    std::vector<Sensor> result;
    for (size_t i = 0; i < zones.size(); ++i) {
        float celsius = std::numeric_limits<float>::quiet_NaN();
        try {
            const auto mc = number(zones_[i] / "temp", -40000, 125000);
            severity_[i] = severity(kinds[i], mc, severity_[i]);
            celsius = mc / 1000.0f;
        } catch (const std::exception&) {
            // Missing/error samples stay visible as NaN; never clear an existing warning.
        }
        result.push_back({zones[i], kinds[i], celsius, severity_[i]});
    }
    return result;
}
std::vector<Cooling> ThermalState::cooling() const {
    if (!ready_) throw std::runtime_error("Thermal inventory not initialized");
    std::vector<Cooling> result;
    for (size_t i = 0; i < devices.size(); ++i) {
        auto maximum = number(devices_[i] / "max_state", 1, 1024);
        auto current = number(devices_[i] / "cur_state", 0, maximum);
        result.push_back({devices[i], i == 3 ? Kind::Gpu : Kind::Cpu, current, maximum});
    }
    return result;
}
std::array<float, 7> ThermalState::thresholds(Kind kind) {
    std::array<float, 7> values;
    values.fill(std::numeric_limits<float>::quiet_NaN());
    values[2] = kind == Kind::Battery ? 42 : 70;
    if (kind != Kind::Battery) values[6] = kind == Kind::Gpu ? 85 : 105;
    return values;
}
}
