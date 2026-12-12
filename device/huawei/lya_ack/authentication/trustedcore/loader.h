// SPDX-License-Identifier: Apache-2.0
#pragma once

namespace lya::trustedcore {

// The EMUI HAL and Android adapter share the C ABI and Bionic allocator.
void* loadHal(const char* module);

}  // namespace lya::trustedcore
