// SPDX-License-Identifier: Apache-2.0
#include "egl-probe-minigbm.h"

#include <cros_gralloc_driver.h>
#include <drm_fourcc.h>
#include <hardware/gralloc.h>
#include <nativebase/nativebase.h>
#include <cstdio>

namespace {

struct Allocation {
    std::shared_ptr<cros_gralloc_driver> driver;
    native_handle_t *handle = nullptr;
    ANativeWindowBuffer window{};

    ~Allocation() {
        if (handle)
            driver->release(handle);
    }
};

// The probe holds the allocation until its EGL image has been destroyed.
void keep_until_probe_finishes(android_native_base_t *) {}

} // namespace

extern "C" int allocate_minigbm_probe_buffer(struct probe_buffer *buffer)
{
    auto allocation = std::make_unique<Allocation>();
    allocation->driver = cros_gralloc_driver::get_instance();
    if (!allocation->driver) {
        std::fputs("Minigbm DRM driver unavailable\n", stderr);
        return -1;
    }

    cros_gralloc_buffer_descriptor desc{};
    desc.width = 64;
    desc.height = 64;
    desc.droid_format = HAL_PIXEL_FORMAT_RGBA_8888;
    desc.droid_usage = GRALLOC_USAGE_HW_TEXTURE | GRALLOC_USAGE_HW_RENDER |
                      GRALLOC_USAGE_HW_COMPOSER | GRALLOC_USAGE_SW_READ_OFTEN;
    desc.drm_format = cros_gralloc_convert_format(desc.droid_format);
    desc.use_flags = cros_gralloc_convert_usage(desc.droid_usage);
    desc.enable_metadata_fd = true;
    desc.name = "lya-kbase-allocator-probe";

    int result = allocation->driver->allocate(&desc, &allocation->handle);
    if (result) {
        std::fprintf(stderr, "Minigbm allocation failed: %d\n", result);
        return result;
    }

    auto handle = cros_gralloc_convert_handle(allocation->handle);
    if (!handle || handle->num_planes != 1 || handle->numFds != 2 ||
        handle->format != DRM_FORMAT_ABGR8888 || handle->format_modifier != DRM_FORMAT_MOD_LINEAR ||
        !handle->reserved_region_size || handle->fds[0] < 0 || !handle->sizes[0]) {
        std::fputs("Unexpected minigbm allocation layout\n", stderr);
        return -1;
    }

    auto &window = allocation->window;
    window.common.incRef = keep_until_probe_finishes;
    window.common.decRef = keep_until_probe_finishes;
    window.width = handle->width;
    window.height = handle->height;
    window.stride = handle->pixel_stride;
    window.format = handle->droid_format;
    window.usage = handle->usage;
    window.usage_deprecated = static_cast<int>(window.usage);
    window.layerCount = 1;
    window.handle = handle;
    std::printf("MINIGBM_ALLOCATED width=%u height=%u pitch=%u fds=%d\n",
                handle->width, handle->height, handle->strides[0], handle->numFds);

    *buffer = {handle->fds[0], handle->width, handle->height, handle->strides[0], handle->offsets[0],
               handle->sizes[0], &window, allocation.get()};
    allocation.release();
    return 0;
}

extern "C" void free_minigbm_probe_buffer(struct probe_buffer *buffer)
{
    delete static_cast<Allocation *>(buffer->allocation);
}
