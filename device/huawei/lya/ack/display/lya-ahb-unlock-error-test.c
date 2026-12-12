// SPDX-License-Identifier: GPL-2.0-only
/* An unlocked buffer must reject a second unlock; a later valid lock works. */
#include <android/hardware_buffer.h>
#include <stdio.h>

int main(void)
{
    AHardwareBuffer_Desc desc = {
        .width = 64, .height = 64, .layers = 1,
        .format = AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM,
        .usage = AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN |
                 AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE,
    };
    AHardwareBuffer *buffer = NULL;
    void *address = NULL;
    int rc = AHardwareBuffer_allocate(&desc, &buffer);
    if (rc || !buffer) { fprintf(stderr, "ALLOC_FAILED %d\n", rc); return 1; }
    rc = AHardwareBuffer_unlock(buffer, NULL);
    if (!rc) { fprintf(stderr, "UNMATCHED_UNLOCK_UNEXPECTED_SUCCESS\n"); goto fail; }
    printf("UNMATCHED_UNLOCK_STATUS %d\n", rc);
    rc = AHardwareBuffer_lock(buffer, AHARDWAREBUFFER_USAGE_CPU_WRITE_OFTEN,
                              -1, NULL, &address);
    if (rc || !address) { fprintf(stderr, "LOCK_FAILED %d\n", rc); goto fail; }
    rc = AHardwareBuffer_unlock(buffer, NULL);
    if (rc) { fprintf(stderr, "VALID_UNLOCK_FAILED %d\n", rc); goto fail; }
    AHardwareBuffer_release(buffer);
    puts("AHB_UNLOCK_ERROR_PROPAGATION_PASSED");
    return 0;
fail:
    AHardwareBuffer_release(buffer);
    return 1;
}
