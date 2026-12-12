// SPDX-License-Identifier: Apache-2.0
#pragma once

namespace lya_radio {

constexpr char inspection[] = "/mnt/lya-a17-radio";
constexpr struct Mount {
    const char* source;
    const char* target;
    int fd;
    bool directory;
} mounts[] = {
    {"apex", "/system/system_ext/apex", 507, true},
    {"framework-manifest.xml", "/system/system_ext/etc/vintf/manifest.xml", 508, false},
#ifdef LYA_RADIO_TELEPHONY_OVERLAY
    {"telephony-common.jar", "/system/framework/telephony-common.jar", 512, false},
#endif
};

}  // namespace lya_radio
