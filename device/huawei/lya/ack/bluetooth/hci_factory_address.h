// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <array>
#include <charconv>
#include <cstdint>
#include <optional>
#include <span>
#include <string_view>

namespace lya {

using BluetoothAddress = std::array<uint8_t, 6>;
inline constexpr uint16_t kHciReset = 0x0c03;
inline constexpr uint16_t kSetBdAddr = 0xfc32;

inline std::optional<BluetoothAddress> parseFactoryAddress(std::string_view text) {
    BluetoothAddress address{};
    if (text.size() != 3 * address.size() - 1) return std::nullopt;
    for (size_t i = 0; i < address.size(); i++) {
        const char* byte = text.data() + 3 * i;
        const auto [end, error] = std::from_chars(byte, byte + 2, address[i], 16);
        if (error != std::errc{} || end != byte + 2 ||
            (i + 1 < address.size() && byte[2] != ':'))
            return std::nullopt;
    }
    if (address == BluetoothAddress{} || (address.front() & 1)) return std::nullopt;
    return address;
}

inline std::array<uint8_t, 10> setAddressFrame(const BluetoothAddress& address) {
    // Send the whole H4 command together. Huawei transmits BD_ADDR LSB first.
    return {0x01, kSetBdAddr & 0xff, kSetBdAddr >> 8, 6,
            address[5], address[4], address[3], address[2], address[1], address[0]};
}

inline bool commandComplete(std::span<const uint8_t> event, uint16_t opcode) {
    return event.size() >= 6 && event[0] == 0x0e &&
           (event[3] | event[4] << 8) == opcode;
}

inline bool commandStatus(std::span<const uint8_t> event, uint16_t opcode) {
    return event.size() == 6 && event[0] == 0x0f &&
           (event[4] | event[5] << 8) == opcode;
}

}  // namespace lya
