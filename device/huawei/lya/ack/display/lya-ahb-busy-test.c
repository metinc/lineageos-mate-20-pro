// SPDX-License-Identifier: GPL-2.0-only
/* One process, one buffer: check rejected overlapping access and retry. */
#include <android/hardware_buffer.h>
#include <stdint.h>
#include <stdio.h>

int main(void)
{
    const AHardwareBuffer_Desc desc = {
        .width = 64, .height = 64, .layers = 1,
        .format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM,
        .usage = AHARDWAREBUFFER_USAGE_CPU_READ_OFTEN |
                 AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN |
                 AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE,
    };
    AHardwareBuffer *buffer = NULL;
    void *first = NULL, *second = NULL;
    int rc, unlock_rc;

    rc = AHardwareBuffer_allocate(&desc, &buffer);
    if (rc || !buffer) { fprintf(stderr, "ALLOC_FAILED %d\n", rc); return 1; }
    rc = AHardwareBuffer_lock(buffer, AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN,
                              -1, NULL, &first);
    if (rc || !first) { fprintf(stderr, "INITIAL_LOCK_FAILED %d\n", rc); goto fail; }
    rc = AHardwareBuffer_lock(buffer, AHARDWAREBUFFER_USAGE_CPU_READ_OFTEN,
                              -1, NULL, &second);
    if (!rc) {
        fprintf(stderr, "OVERLAPPING_LOCK_UNEXPECTED_SUCCESS\n");
        AHardwareBuffer_unlock(buffer, NULL);
        AHardwareBuffer_unlock(buffer, NULL);
        goto fail;
    }
    printf("OVERLAP_LOCK_STATUS %d\n", rc);
    unlock_rc = AHardwareBuffer_unlock(buffer, NULL);
    if (unlock_rc) { fprintf(stderr, "UNLOCK_FAILED %d\n", unlock_rc); goto fail; }
    second = NULL;
    rc = AHardwareBuffer_lock(buffer, AHARDWAREBUFFER_USAGE_CPU_READ_OFTEN,
                              -1, NULL, &second);
    if (rc || !second) { fprintf(stderr, "RETRY_FAILED %d\n", rc); goto fail; }
    rc = AHardwareBuffer_unlock(buffer, NULL);
    if (rc) { fprintf(stderr, "RETRY_UNLOCK_FAILED %d\n", rc); goto fail; }
    AHardwareBuffer_release(buffer);
    puts("AHB_BUSY_RETRY_PASSED");
    return 0;
fail:
    AHardwareBuffer_release(buffer);
    return 1;
}
