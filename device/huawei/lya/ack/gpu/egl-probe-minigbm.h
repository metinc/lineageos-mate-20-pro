// SPDX-License-Identifier: Apache-2.0
#pragma once

#include <stddef.h>
#include <stdint.h>

struct probe_buffer {
    int fd;
    uint32_t width, height, pitch, offset;
    size_t size;
    void *native_buffer;
    void *allocation;
};

#ifdef __cplusplus
extern "C" {
#endif
int allocate_minigbm_probe_buffer(struct probe_buffer *buffer);
void free_minigbm_probe_buffer(struct probe_buffer *buffer);
#ifdef __cplusplus
}
#endif
