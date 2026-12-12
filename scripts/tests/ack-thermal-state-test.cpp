// SPDX-License-Identifier: Apache-2.0
#include "ThermalState.h"
#include <cassert>
#include <cmath>
#include <fstream>
#include <iostream>
#include <unistd.h>
using namespace lya;
namespace fs = std::filesystem;
void write(const fs::path& p, const std::string& s) {fs::create_directories(p.parent_path());std::ofstream(p) << s;}
int main() {
    char temporary[] = "/tmp/lya-thermal-XXXXXX";
    fs::path root = mkdtemp(temporary);
    struct Cleanup {fs::path p;~Cleanup(){fs::remove_all(p);}} cleanup{root};
    const char* zoneNames[] = {"cluster0", "cluster1", "gpu", "battery"};
    const char* coolNames[] = {"cpufreq-cpu0", "cpufreq-cpu4", "cpufreq-cpu6", "lya-gpu-frequency"};
    for (int i = 0; i < 4; ++i) {
        auto z = root / ("thermal_zone" + std::to_string(9 - i));
        write(z/"type", zoneNames[i]);write(z/"temp", "31000\n");
        auto c = root / ("cooling_device" + std::to_string(8 - i));
        write(c/"type", coolNames[i]);write(c/"cur_state", "0");write(c/"max_state", "10");
    }
    write(root/"thermal_zone99/type", "lya-battery");write(root/"thermal_zone99/temp", "100000");
    ThermalState state(root);state.initialize();
    unsigned cases = 0;
    auto t = state.temperatures();auto c = state.cooling();
    for (int i = 0; i < 4; ++i) {assert(t[i].name == zoneNames[i] && t[i].celsius == 31 && t[i].severity == 0 && c[i].name == coolNames[i]);cases++;}
    // Compare boundary hysteresis with ACK thermal_core: release strictly below low.
    for (int i = 0; i < 4; ++i) {
        const int hot = i == 3 ? 42000 : 70000, release = i == 3 ? 40000 : 65000;
        auto temp = root/("thermal_zone" + std::to_string(9-i))/"temp";
        for (auto [mc, expected] : {std::pair{hot-1, 0}, {hot, 2}, {release, 2}, {release-1, 0}}) {
            write(temp, std::to_string(mc));auto values = state.temperatures();assert(values[i].severity == expected);cases++;
        }
        write(temp, std::to_string(hot));assert(state.temperatures()[i].severity == 2);
        for (const auto& bad : {"invalid", "12000 garbage", "999999999999999999999999", "125001", "-40001", ""}) {
            write(temp, bad);auto values = state.temperatures();assert(std::isnan(values[i].celsius) && values[i].severity == 2);cases++;
        }
        fs::remove(temp);assert(std::isnan(state.temperatures()[i].celsius));cases++;
        write(temp, "31000");assert(state.temperatures()[i].severity == 0);cases++;
    }
    for (int i = 0; i < 3; ++i) {
        auto temp = root/("thermal_zone"+std::to_string(9-i))/"temp";
        write(temp, i == 2 ? "85000" : "105000");assert(state.temperatures()[i].severity == 6);cases++;
    }
    write(root/"cooling_device8/cur_state", "7");assert(state.cooling()[0].state == 7);cases++;
    for (const auto& bad : {"-1", "11", "bad"}) {
        write(root/"cooling_device8/cur_state", bad);
        bool failed=false;try{(void)state.cooling();}catch(const std::exception&){failed=true;}assert(failed);cases++;
    }
    write(root/"cooling_device8/cur_state", "0");
    fs::remove(root/"thermal_zone9/temp");
    bool failed=false;try{ThermalState incomplete(root);incomplete.initialize();}catch(const std::exception&){failed=true;}assert(failed);cases++;
    write(root/"thermal_zone9/temp", "31000");write(root/"thermal_zone100/type", "cluster0");
    failed=false;try{ThermalState duplicate(root);duplicate.initialize();}catch(const std::exception&){failed=true;}assert(failed);cases++;
    auto limits = ThermalState::thresholds(Kind::Gpu);
    assert(std::isnan(limits[0]) && limits[2] == 70 && limits[6] == 85);cases++;
    std::cout << "THERMAL_STATE_CASES=" << cases << '\n';
}
