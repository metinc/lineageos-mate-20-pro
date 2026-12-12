// SPDX-License-Identifier: Apache-2.0
/* Adapt LYA minigbm image and window buffers for R18 EGL. */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <cros_gralloc_helpers.h>
#include <lya_afbc.h>
#include <dlfcn.h>
#include <drm_fourcc.h>
#include <hardware/gralloc.h>
#include <atomic>
#include <cerrno>
#include <cstdarg>
#include <limits.h>
#include <mutex>
#include <new>
#include <string.h>
#include <system/window.h>
#include <unistd.h>
#include <vector>

namespace {

struct Renderer {
    PFNEGLGETPROCADDRESSPROC proc;
    PFNEGLCREATEIMAGEKHRPROC image;
    PFNEGLCREATEWINDOWSURFACEPROC window;
};

const Renderer &renderer()
{
    static const Renderer driver = [] {
        void *library = dlopen("libGLES_huawei_r18.so", RTLD_NOW | RTLD_NOLOAD);
        if (!library)
            return Renderer{};
        auto proc = reinterpret_cast<PFNEGLGETPROCADDRESSPROC>(dlsym(library, "eglGetProcAddress"));
        auto image = reinterpret_cast<PFNEGLCREATEIMAGEKHRPROC>(dlsym(library, "eglCreateImageKHR"));
        if (!image && proc)
            image = reinterpret_cast<PFNEGLCREATEIMAGEKHRPROC>(proc("eglCreateImageKHR"));
        auto window = reinterpret_cast<PFNEGLCREATEWINDOWSURFACEPROC>(dlsym(library, "eglCreateWindowSurface"));
        return Renderer{proc, image, window};
    }();
    return driver;
}

bool ordinary_attributes(const EGLint *attrs)
{
    return !attrs || attrs[0] == EGL_NONE ||
           (attrs[0] == EGL_IMAGE_PRESERVED_KHR &&
            (attrs[1] == EGL_TRUE || attrs[1] == EGL_FALSE) && attrs[2] == EGL_NONE);
}

const cros_gralloc_handle *rgb_handle(EGLClientBuffer client)
{
    const auto *window = static_cast<const ANativeWindowBuffer *>(client);
    if (!window || window->common.magic != ANDROID_NATIVE_BUFFER_MAGIC ||
        window->common.version != sizeof(*window) || window->layerCount != 1 ||
        (window->usage & AHARDWAREBUFFER_USAGE_PROTECTED_CONTENT) || !window->handle)
        return nullptr;

    const native_handle_t *base = window->handle;
    if (base->version != sizeof(*base) || base->numFds < 1 || base->numFds > 3 ||
        base->numInts != static_cast<int>(handle_data_size) - base->numFds)
        return nullptr;
    const auto *handle = static_cast<const cros_gralloc_handle *>(base);
    if (handle->magic != cros_gralloc_magic || handle->num_planes != 1 || handle->fds[0] < 0 ||
        (handle->usage & AHARDWAREBUFFER_USAGE_PROTECTED_CONTENT) ||
        window->width <= 0 || window->height <= 0 || handle->width != uint32_t(window->width) ||
        handle->height != uint32_t(window->height) || handle->droid_format != window->format ||
        handle->strides[0] < uint64_t(handle->width) * 4 || handle->strides[0] > INT_MAX ||
        handle->sizes[0] < uint64_t(handle->strides[0]) * (handle->height - 1) + handle->width * 4ULL ||
        handle->offsets[0] > INT_MAX)
        return nullptr;
    if (handle->format_modifier == lya_afbc::modifier) {
        lya_afbc::Layout layout;
        const int attr = 1 + (handle->reserved_region_size != 0);
        if (handle->format != DRM_FORMAT_XBGR8888 || window->format != HAL_PIXEL_FORMAT_RGBX_8888 ||
            base->numFds != attr + 1 || handle->fds[attr] < 0 || handle->offsets[0] != 0 ||
            !lya_afbc::layout(handle->width, handle->height, &layout) ||
            handle->pixel_stride != layout.pixel_stride || window->stride != int(layout.pixel_stride) ||
            handle->strides[0] != layout.pixel_stride * 4 || handle->sizes[0] < layout.size)
            return nullptr;
        return handle;
    }
    if (handle->format_modifier != DRM_FORMAT_MOD_LINEAR || base->numFds > 2)
        return nullptr;
    switch (handle->format) {
    case DRM_FORMAT_ABGR8888:
    case DRM_FORMAT_XBGR8888:
    case DRM_FORMAT_ARGB8888:
    case DRM_FORMAT_XRGB8888:
        return handle;
    default:
        return nullptr;
    }
}

struct R18Buffer : ANativeWindowBuffer {
    ANativeWindowBuffer *const original;
    std::atomic_uint refs{1};
    bool dequeued = false;  // Protected by the owning window's mutex.
    uint32_t legacy[86]{};

    R18Buffer(ANativeWindowBuffer *source, const cros_gralloc_handle &buf)
          : ANativeWindowBuffer(*source), original(source)
    {
        original->incStrong(this);
        common.incRef = [](android_native_base_t *base) { ++from(base)->refs; };
        common.decRef = [](android_native_base_t *base) { from(base)->release(); };
        auto set = [this](size_t offset, uint32_t value) { legacy[offset / 4] = value; };
        lya_afbc::Layout layout{};
        const bool split = buf.format_modifier == lya_afbc::modifier &&
                           lya_afbc::layout(buf.width, buf.height, &layout);
        // Keep the Android metadata private to minigbm. R18 uses its own shared
        // attribute page for native AFBC imports in producer and consumer.
        set(0x00, sizeof(native_handle_t));
        set(0x04, split ? 2 : 1);
        set(0x08, 81);
        set(0x0c, buf.fds[0]);
        set(0x10, split ? buf.fds[1 + (buf.reserved_region_size != 0)] : -1);
        set(0x14, 0x03141592);
        set(0x18, format);
        set(0x20, format);
        set(0x28, buf.strides[0]);
        set(0x2c, stride);
        set(0x34, buf.sizes[0]);
        set(0x48, getpid());
        set(0x4c, -1);
        set(0x68, -1);
        set(0x6c, -1);
        set(0x78, -1);
        set(0x88, width);
        set(0x8c, height);
        set(0x90, 1);
        set(0x94, buf.offsets[0]);
        set(0x98, width);
        set(0x9c, height);
        set(0xa0, buf.strides[0]);
        if (split) {
            set(0x24, 2);  // Huawei private RGB split-block flag, high word.
            set(0xb8, layout.pixel_stride);
            set(0xbc, layout.body_offset);
            set(0xc0, layout.body_offset);
            set(0xc4, layout.pixel_stride * 64);
            set(0x140, GRALLOC_USAGE_HW_TEXTURE | GRALLOC_USAGE_HW_COMPOSER);
            set(0x148, GRALLOC_USAGE_HW_RENDER);
        }
        set(0x154, 0x238);
        handle = reinterpret_cast<const native_handle_t *>(legacy);
    }

    static R18Buffer *from(android_native_base_t *base)
    {
        return static_cast<R18Buffer *>(reinterpret_cast<ANativeWindowBuffer *>(base));
    }

    void release()
    {
        if (--refs == 0)
            delete this;
    }

    ~R18Buffer() { original->decStrong(this); }
};

struct R18Window : ANativeWindow {
    ANativeWindow *const original;
    std::atomic_uint refs{1};
    std::mutex mutex;
    // Keep the translations for the BufferQueue slots while R18 caches them.
    std::vector<R18Buffer *> buffers;

    explicit R18Window(ANativeWindow *source) : ANativeWindow(*source), original(source)
    {
        original->incStrong(this);
        common.incRef = [](android_native_base_t *base) { ++from(base)->refs; };
        common.decRef = [](android_native_base_t *base) { from(base)->release(); };
        setSwapInterval = [](ANativeWindow *self, int interval) {
            auto window = static_cast<R18Window *>(self)->original;
            return window->setSwapInterval(window, interval);
        };
        query = [](const ANativeWindow *self, int what, int *out) {
            auto window = static_cast<const R18Window *>(self)->original;
            return window->query(window, what, out);
        };
        perform = forward;
        dequeueBuffer_DEPRECATED = nullptr;
        lockBuffer_DEPRECATED = nullptr;
        queueBuffer_DEPRECATED = nullptr;
        cancelBuffer_DEPRECATED = nullptr;
        dequeueBuffer = [](ANativeWindow *self, ANativeWindowBuffer **buffer, int *fence) {
            return static_cast<R18Window *>(self)->dequeue(buffer, fence);
        };
        queueBuffer = [](ANativeWindow *self, ANativeWindowBuffer *buffer, int fence) {
            return static_cast<R18Window *>(self)->submit(buffer, fence, false);
        };
        cancelBuffer = [](ANativeWindow *self, ANativeWindowBuffer *buffer, int fence) {
            return static_cast<R18Window *>(self)->submit(buffer, fence, true);
        };
    }

    static R18Window *from(android_native_base_t *base)
    {
        return static_cast<R18Window *>(reinterpret_cast<ANativeWindow *>(base));
    }

    void release()
    {
        if (--refs == 0)
            delete this;
    }

    static int forward(ANativeWindow *self, int op, ...)
    {
        auto window = static_cast<R18Window *>(self)->original;
        va_list args;
        va_start(args, op);
        int result = -ENOSYS;
        switch (op) {
        case NATIVE_WINDOW_API_CONNECT:
        case NATIVE_WINDOW_API_DISCONNECT:
            // The Android EGL frontend owns the connection on the original.
            result = 0;
            break;
        case NATIVE_WINDOW_SET_USAGE64:
            result = window->perform(window, op, va_arg(args, uint64_t));
            break;
        case NATIVE_WINDOW_GET_CONSUMER_USAGE64:
            result = window->perform(window, op, va_arg(args, uint64_t *));
            break;
        case NATIVE_WINDOW_SET_BUFFERS_DIMENSIONS: {
            const int width = va_arg(args, int);
            result = window->perform(window, op, width, va_arg(args, int));
            break;
        }
        case NATIVE_WINDOW_SET_USAGE:
        case NATIVE_WINDOW_SET_BUFFERS_FORMAT:
        case NATIVE_WINDOW_SET_BUFFERS_TRANSFORM:
        case NATIVE_WINDOW_SET_BUFFERS_DATASPACE:
        case NATIVE_WINDOW_SET_SCALING_MODE:
        case NATIVE_WINDOW_SET_SHARED_BUFFER_MODE:
        case NATIVE_WINDOW_SET_AUTO_REFRESH:
            result = window->perform(window, op, va_arg(args, int));
            break;
        case NATIVE_WINDOW_SET_BUFFER_COUNT:
            result = window->perform(window, op, va_arg(args, size_t));
            break;
        case NATIVE_WINDOW_GET_REFRESH_CYCLE_DURATION:
            result = window->perform(window, op, va_arg(args, int64_t *));
            break;
        case NATIVE_WINDOW_SET_SURFACE_DAMAGE: {
            auto rects = va_arg(args, const android_native_rect_t *);
            result = window->perform(window, op, rects, va_arg(args, size_t));
            break;
        }
        }
        va_end(args);
        return result;
    }

    R18Buffer *lookup(ANativeWindowBuffer *source)
    {
        for (auto buffer : buffers)
            if (buffer->original == source)
                return buffer;
        auto data = rgb_handle(source);
        if (!data || data->offsets[0] != 0 || data->sizes[0] > INT_MAX ||
            data->strides[0] % 4 || data->strides[0] / 4 != uint32_t(source->stride))
            return nullptr;
        if (buffers.size() >= 64) {
            auto old = buffers.begin();
            while (old != buffers.end() && ((*old)->dequeued || (*old)->refs != 1))
                ++old;
            if (old == buffers.end())
                return nullptr;
            (*old)->release();
            buffers.erase(old);
        }
        auto buffer = new (std::nothrow) R18Buffer(source, *data);
        if (buffer)
            buffers.push_back(buffer);
        return buffer;
    }

    int dequeue(ANativeWindowBuffer **out, int *fence)
    {
        ANativeWindowBuffer *source = nullptr;
        int result = original->dequeueBuffer(original, &source, fence);
        if (result)
            return result;
        {
            std::lock_guard lock(mutex);
            if (auto buffer = lookup(source)) {
                buffer->dequeued = true;
                *out = buffer;
                return 0;
            }
        }
        original->cancelBuffer(original, source, *fence);
        *fence = -1;
        return -EINVAL;
    }

    int submit(ANativeWindowBuffer *buffer, int fence, bool cancel)
    {
        R18Buffer *held = nullptr;
        {
            std::lock_guard lock(mutex);
            for (auto entry : buffers) {
                if (buffer == entry && entry->dequeued) {
                    held = entry;
                    held->dequeued = false;
                    ++held->refs;
                    break;
                }
            }
        }
        if (!held) {
            if (fence >= 0)
                close(fence);
            return -EINVAL;
        }
        auto send = cancel ? original->cancelBuffer : original->queueBuffer;
        int result = send(original, held->original, fence);
        held->release();
        return result;
    }

    ~R18Window()
    {
        for (auto buffer : buffers)
            buffer->release();
        original->decStrong(this);
    }
};

} // namespace

extern "C" EGLAPI EGLImageKHR EGLAPIENTRY eglCreateImageKHR(
    EGLDisplay display, EGLContext context, EGLenum target, EGLClientBuffer client, const EGLint *attrs)
{
    auto image = renderer().image;
    if (!image)
        return EGL_NO_IMAGE_KHR;
    const cros_gralloc_handle *buffer = nullptr;
    if (target == EGL_NATIVE_BUFFER_ANDROID && context == EGL_NO_CONTEXT && ordinary_attributes(attrs))
        buffer = rgb_handle(client);
    if (!buffer)
        return image(display, context, target, client, attrs);

    if (buffer->format_modifier == lya_afbc::modifier) {
        auto source = static_cast<ANativeWindowBuffer *>(client);
        auto proxy = new (std::nothrow) R18Buffer(source, *buffer);
        if (!proxy)
            return EGL_NO_IMAGE_KHR;
        auto result = image(display, context, target, proxy, attrs);
        proxy->release();
        return result;
    }

    const EGLint dma[] = { EGL_WIDTH, static_cast<EGLint>(buffer->width),
        EGL_HEIGHT, static_cast<EGLint>(buffer->height),
        EGL_LINUX_DRM_FOURCC_EXT, static_cast<EGLint>(buffer->format),
        EGL_DMA_BUF_PLANE0_FD_EXT, buffer->fds[0],
        EGL_DMA_BUF_PLANE0_OFFSET_EXT, static_cast<EGLint>(buffer->offsets[0]),
        EGL_DMA_BUF_PLANE0_PITCH_EXT, static_cast<EGLint>(buffer->strides[0]), EGL_NONE };
    return image(display, EGL_NO_CONTEXT, EGL_LINUX_DMA_BUF_EXT, nullptr, dma);
}

extern "C" EGLAPI EGLSurface EGLAPIENTRY eglCreateWindowSurface(
    EGLDisplay display, EGLConfig config, EGLNativeWindowType source, const EGLint *attrs)
{
    auto create = renderer().window;
    if (!create)
        return EGL_NO_SURFACE;
    if (!source || source->common.magic != ANDROID_NATIVE_WINDOW_MAGIC ||
        source->common.version != sizeof(*source))
        return create(display, config, source, attrs);
    for (auto attr = attrs; attr && attr[0] != EGL_NONE; attr += 2)
        if (attr[0] == EGL_PROTECTED_CONTENT_EXT && attr[1] == EGL_TRUE)
            return create(display, config, source, attrs);
    auto proxy = new (std::nothrow) R18Window(source);
    if (!proxy)
        return EGL_NO_SURFACE;
    EGLSurface result = create(display, config, proxy, attrs);
    // R18 retains the ANativeWindow until its surface is actually destroyed.
    proxy->release();
    return result;
}

extern "C" EGLAPI __eglMustCastToProperFunctionPointerType EGLAPIENTRY eglGetProcAddress(const char *name)
{
    if (name && !strcmp(name, "eglCreateImageKHR"))
        return reinterpret_cast<__eglMustCastToProperFunctionPointerType>(eglCreateImageKHR);
    if (name && !strcmp(name, "eglCreateWindowSurface"))
        return reinterpret_cast<__eglMustCastToProperFunctionPointerType>(eglCreateWindowSurface);
    auto proc = renderer().proc;
    return proc ? proc(name) : nullptr;
}
