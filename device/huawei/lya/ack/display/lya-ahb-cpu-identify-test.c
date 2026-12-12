// SPDX-License-Identifier: GPL-2.0-only
/* Small Android allocator/mapper CPU round-trip. No scanout is involved. */
#include <android/hardware_buffer.h>
#include <dirent.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

/* Snapshot the actual DRM card descriptors while the mapper is live. A card
 * number alone is not a stable driver identity; include the sysfs binding. */
static void report_drm_cards(void)
{
    DIR *dir = opendir("/proc/self/fd");
    struct dirent *entry;
    if (!dir) { puts("AHB_DRM_FDS_UNAVAILABLE"); return; }
    while ((entry = readdir(dir))) {
        char path[128], target[256], driver_path[320], driver[256];
        ssize_t n;
        if (snprintf(path, sizeof(path), "/proc/self/fd/%s", entry->d_name) >= (int)sizeof(path))
            continue;
        n = readlink(path, target, sizeof(target) - 1);
        if (n < 0) continue;
        target[n] = '\0';
        if (strncmp(target, "/dev/dri/card", 13)) continue;
        if (snprintf(driver_path, sizeof(driver_path), "/sys/class/drm/%s/device/driver",
                     target + 9) >= (int)sizeof(driver_path)) continue;
        n = readlink(driver_path, driver, sizeof(driver) - 1);
        if (n < 0) { printf("AHB_DRM_CARD %s driver=unavailable\n", target); continue; }
        driver[n] = '\0';
        printf("AHB_DRM_CARD %s driver=%s\n", target, driver);
    }
    closedir(dir);
}

int main(void)
{
    AHardwareBuffer_Desc request = {
        .width = 64, .height = 64, .layers = 1,
        .format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM,
        .usage = AHARDWAREBUFFER_USAGE_CPU_READ_OFTEN |
                 AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN |
                 AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE |
                 AHARDWAREBUFFER_USAGE_GPU_COLOR_OUTPUT,
    }, actual;
    AHardwareBuffer *buffer = NULL;
    uint8_t *pixels = NULL;
    int ret = AHardwareBuffer_allocate(&request, &buffer);
    if (ret || !buffer) { fprintf(stderr, "AHB_ALLOC_FAILED %d\n", ret); return 1; }
    AHardwareBuffer_describe(buffer, &actual);
    if (actual.stride < actual.width || actual.width != 64 || actual.height != 64) {
        fprintf(stderr, "AHB_UNEXPECTED_GEOMETRY\n"); goto fail;
    }
    ret = AHardwareBuffer_lock(buffer, AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN,
                               -1, NULL, (void **)&pixels);
    if (ret || !pixels) { fprintf(stderr, "AHB_WRITE_LOCK_FAILED %d\n", ret); goto fail; }
    report_drm_cards();
    for (unsigned y = 0; y < actual.height; y++)
        for (unsigned x = 0; x < actual.width; x++) {
            uint8_t *p = pixels + ((size_t)y * actual.stride + x) * 4;
            p[0] = (uint8_t)x; p[1] = (uint8_t)y; p[2] = (uint8_t)(x ^ y); p[3] = 255;
        }
    ret = AHardwareBuffer_unlock(buffer, NULL);
    if (ret) { fprintf(stderr, "AHB_WRITE_UNLOCK_FAILED %d\n", ret); goto fail; }
    pixels = NULL;
    ret = AHardwareBuffer_lock(buffer, AHARDWAREBUFFER_USAGE_CPU_READ_OFTEN,
                               -1, NULL, (void **)&pixels);
    if (ret || !pixels) { fprintf(stderr, "AHB_READ_LOCK_FAILED %d\n", ret); goto fail; }
    for (unsigned y = 0; y < actual.height; y++)
        for (unsigned x = 0; x < actual.width; x++) {
            uint8_t *p = pixels + ((size_t)y * actual.stride + x) * 4;
            if (p[0] != x || p[1] != y || p[2] != (x ^ y) || p[3] != 255) {
                fprintf(stderr, "AHB_DATA_MISMATCH %u %u\n", x, y);
                AHardwareBuffer_unlock(buffer, NULL); goto fail;
            }
        }
    ret = AHardwareBuffer_unlock(buffer, NULL);
    if (ret) { fprintf(stderr, "AHB_READ_UNLOCK_FAILED %d\n", ret); goto fail; }
    AHardwareBuffer_release(buffer);
    printf("AHB_CPU_ROUNDTRIP_PASSED stride=%u\n", actual.stride);
    return 0;
fail:
    AHardwareBuffer_release(buffer);
    return 1;
}
