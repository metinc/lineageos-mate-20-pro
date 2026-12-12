// SPDX-License-Identifier: Apache-2.0
#pragma once
#include <array>
#include <filesystem>
#include <string>
#include <vector>

namespace lya {
enum class Kind { Cpu, Gpu, Battery };
struct Sensor {
    std::string name;
    Kind kind;
    float celsius;
    int severity;
};
struct Cooling {
    std::string name;
    Kind kind;
    long state, maximum;
};
class ThermalState {
  public:
    explicit ThermalState(std::filesystem::path root = "/sys/class/thermal") : root_(root) {}
    void initialize();
    std::vector<Sensor> temperatures();
    std::vector<Cooling> cooling() const;
    static std::array<float, 7> thresholds(Kind kind);
  private:
    std::filesystem::path root_;
    std::array<std::filesystem::path, 4> zones_, devices_;
    std::array<int, 4> severity_{};
    bool ready_ = false;
};
}
