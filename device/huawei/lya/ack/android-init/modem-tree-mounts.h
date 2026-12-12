// SPDX-License-Identifier: Apache-2.0
#pragma once

#include "lya-modem-mount-paths.h"

namespace lya_modem {

constexpr char first_stage_arg[] = "--lya-modem-trees";
constexpr char staging_mount[] = "/mnt/lya-a17-stage";
constexpr char mount_parent[] = LYA_MODEM_MOUNT_ROOT;
constexpr char firmware_target[] = LYA_MODEM_FIRMWARE_MOUNT;
constexpr int firmware_fd = 509;
constexpr struct {
    const char* source;
    const char* target;
    unsigned int mode;
    int fd;
} trees[] = {
    {"unencrypted/lya-ack/modem-nv-v1/nv-tree", LYA_MODEM_NV_MOUNT, 0700, 510},
    {"unencrypted/lya-ack/modem-secure-v1/working", LYA_MODEM_SECURE_MOUNT, 0755, 511},
};

}  // namespace lya_modem
