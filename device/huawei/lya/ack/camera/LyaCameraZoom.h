/* SPDX-License-Identifier: Apache-2.0 */
#pragma once

#include <cstdint>

namespace lya::camera {

constexpr uint32_t kZoomRatio = 0x80000000;
constexpr uint32_t kZoomCapability = 0x80010000;
constexpr uint32_t kOpticalZoomThreshold = 0x80010001;

constexpr unsigned kMainInput = 0;
constexpr unsigned kWideInput = 1;
constexpr unsigned kTeleInput = 2;

}  // namespace lya::camera
