// SPDX-License-Identifier: Apache-2.0
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <dlfcn.h>
#include <drm.h>
#include <drm_fourcc.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#include "egl-probe-minigbm.h"

#define LOAD(type, variable, name) type variable = (type)dlsym(egl, name)
#define FAIL(stage) do { fprintf(stderr, "%s EGL error 0x%x\n", stage, get_error()); return 1; } while (0)

static int render_shared_buffer(EGLDisplay dpy, PFNEGLGETPROCADDRESSPROC proc,
                                const struct probe_buffer *buffer, const char *label,
                                EGLClientBuffer native_buffer)
{
    PFNEGLCREATEIMAGEKHRPROC create_image = (void *)proc("eglCreateImageKHR");
    PFNEGLDESTROYIMAGEKHRPROC destroy_image = (void *)proc("eglDestroyImageKHR");
    PFNGLEGLIMAGETARGETTEXTURE2DOESPROC image_texture = (void *)proc("glEGLImageTargetTexture2DOES");
    PFNGLGENTEXTURESPROC textures = (void *)proc("glGenTextures");
    PFNGLBINDTEXTUREPROC bind_texture = (void *)proc("glBindTexture");
    PFNGLGENFRAMEBUFFERSPROC framebuffers = (void *)proc("glGenFramebuffers");
    PFNGLBINDFRAMEBUFFERPROC bind_fbo = (void *)proc("glBindFramebuffer");
    PFNGLFRAMEBUFFERTEXTURE2DPROC attach = (void *)proc("glFramebufferTexture2D");
    PFNGLCHECKFRAMEBUFFERSTATUSPROC framebuffer_status = (void *)proc("glCheckFramebufferStatus");
    PFNGLCLEARCOLORPROC clear_color = (void *)proc("glClearColor");
    PFNGLCLEARPROC clear = (void *)proc("glClear");
    PFNGLFINISHPROC finish = (void *)proc("glFinish");
    PFNGLREADPIXELSPROC read_pixels = (void *)proc("glReadPixels");
    PFNGLGETERRORPROC get_gl_error = (void *)proc("glGetError");
    PFNEGLGETERRORPROC get_error = (void *)proc("eglGetError");
    PFNGLDELETEFRAMEBUFFERSPROC delete_fbo = (void *)proc("glDeleteFramebuffers");
    PFNGLDELETETEXTURESPROC delete_tex = (void *)proc("glDeleteTextures");
    EGLImageKHR image = EGL_NO_IMAGE_KHR;
    void *mapping = MAP_FAILED;
    GLuint texture = 0, fbo = 0;
    int status = 1;

    if (!create_image || !destroy_image || !image_texture || !textures || !bind_texture ||
        !framebuffers || !bind_fbo || !attach || !framebuffer_status || !clear_color || !clear ||
        !finish || !read_pixels || !get_gl_error || !get_error || !delete_fbo || !delete_tex) {
        fputs("EGLImage or framebuffer entry points unavailable\n", stderr);
        return 1;
    }
    if (buffer->size < buffer->offset + (uint64_t)buffer->pitch * buffer->height ||
        buffer->pitch < 4 * buffer->width)
        return 1;
    mapping = mmap(NULL, buffer->size, PROT_READ, MAP_SHARED, buffer->fd, 0);
    if (mapping == MAP_FAILED) {
        perror("map display DMA-BUF");
        goto out;
    }
    const EGLint dma[] = { EGL_WIDTH, buffer->width, EGL_HEIGHT, buffer->height,
        EGL_LINUX_DRM_FOURCC_EXT, DRM_FORMAT_ABGR8888, EGL_DMA_BUF_PLANE0_FD_EXT, buffer->fd,
        EGL_DMA_BUF_PLANE0_OFFSET_EXT, buffer->offset, EGL_DMA_BUF_PLANE0_PITCH_EXT, buffer->pitch,
        EGL_NONE };
    const EGLint native[] = { EGL_IMAGE_PRESERVED_KHR, EGL_TRUE, EGL_NONE };
    image = create_image(dpy, EGL_NO_CONTEXT,
                         native_buffer ? EGL_NATIVE_BUFFER_ANDROID : EGL_LINUX_DMA_BUF_EXT,
                         native_buffer, native_buffer ? native : dma);
    if (image == EGL_NO_IMAGE_KHR) {
        fprintf(stderr, "%s EGL import failed: 0x%x\n", label, get_error());
        goto out;
    }
    textures(1, &texture);
    bind_texture(GL_TEXTURE_2D, texture);
    image_texture(GL_TEXTURE_2D, (GLeglImageOES)image);
    framebuffers(1, &fbo);
    bind_fbo(GL_FRAMEBUFFER, fbo);
    attach(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, texture, 0);
    GLenum error = get_gl_error();
    GLenum fb_status = framebuffer_status(GL_FRAMEBUFFER);
    if (error || fb_status != GL_FRAMEBUFFER_COMPLETE) {
        fprintf(stderr, "DMA-BUF framebuffer incomplete: GL=0x%x FBO=0x%x\n", error, fb_status);
        goto out;
    }
    for (unsigned int pass = 0; pass < 2; pass++) {
        const unsigned char expected[] = { pass ? 255 : 0, pass ? 0 : 255, 0, 255 };
        unsigned char gpu[4], cpu[4];
        struct dma_buf_sync sync = { .flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ };
        clear_color(pass, !pass, 0, 1);
        clear(GL_COLOR_BUFFER_BIT);
        finish();
        read_pixels(32, 32, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, gpu);
        if (get_gl_error() || ioctl(buffer->fd, DMA_BUF_IOCTL_SYNC, &sync))
            goto out;
        memcpy(cpu, (const unsigned char *)mapping + buffer->offset +
                    32 * buffer->pitch + 32 * 4, sizeof(cpu));
        sync.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ;
        if (ioctl(buffer->fd, DMA_BUF_IOCTL_SYNC, &sync))
            goto out;
        printf("%s pass=%u pitch=%u GL=%u,%u,%u,%u CPU=%u,%u,%u,%u\n",
               label, pass, buffer->pitch, gpu[0], gpu[1], gpu[2], gpu[3], cpu[0], cpu[1], cpu[2], cpu[3]);
        if (memcmp(gpu, expected, sizeof(gpu)) || memcmp(cpu, expected, sizeof(cpu)))
            goto out;
    }
    printf("%s_RENDER_PASS\n", label);
    status = 0;
out:
    if (fbo)
        delete_fbo(1, &fbo);
    if (texture)
        delete_tex(1, &texture);
    if (image != EGL_NO_IMAGE_KHR)
        destroy_image(dpy, image);
    if (mapping != MAP_FAILED)
        munmap(mapping, buffer->size);
    return status;
}

static int render_display_buffer(EGLDisplay dpy, PFNEGLGETPROCADDRESSPROC proc)
{
    struct drm_mode_create_dumb dumb = { .width = 64, .height = 64, .bpp = 32 };
    struct drm_prime_handle prime = { .flags = DRM_CLOEXEC | DRM_RDWR, .fd = -1 };
    int card = open("/dev/dri/card0", O_RDWR | O_CLOEXEC);
    if (card < 0) {
        perror("open display DRM node");
        return 1;
    }
    int status = 1;
    if (!ioctl(card, DRM_IOCTL_MODE_CREATE_DUMB, &dumb) && dumb.handle) {
        prime.handle = dumb.handle;
        if (!ioctl(card, DRM_IOCTL_PRIME_HANDLE_TO_FD, &prime)) {
            struct probe_buffer buffer = { .fd = prime.fd, .width = dumb.width,
                .height = dumb.height, .pitch = dumb.pitch, .size = dumb.size };
            status = render_shared_buffer(dpy, proc, &buffer, "DISPLAY_DMA_BUF", NULL);
            close(prime.fd);
        } else {
            perror("export display DMA-BUF");
        }
    } else {
        perror("allocate display GEM buffer");
    }
    /* Closing the DRM fd releases its owned GEM handles. */
    close(card);
    return status;
}

static int render_minigbm_buffer(EGLDisplay dpy, PFNEGLGETPROCADDRESSPROC proc)
{
    struct probe_buffer buffer;
    if (allocate_minigbm_probe_buffer(&buffer))
        return 1;
    int dma = render_shared_buffer(dpy, proc, &buffer, "MINIGBM_DMA_BUF", NULL);
    int native = render_shared_buffer(dpy, proc, &buffer, "MINIGBM_NATIVE_BUFFER",
                                      buffer.native_buffer);
    free_minigbm_probe_buffer(&buffer);
    return dma || native;
}

int main(void)
{
    void *egl = dlopen("libGLES_mali.so", RTLD_NOW | RTLD_LOCAL);
    if (!egl) {
        fprintf(stderr, "%s\n", dlerror());
        return 2;
    }
    LOAD(PFNEGLGETDISPLAYPROC, display, "eglGetDisplay");
    LOAD(PFNEGLINITIALIZEPROC, initialize, "eglInitialize");
    LOAD(PFNEGLGETERRORPROC, get_error, "eglGetError");
    LOAD(PFNEGLCHOOSECONFIGPROC, choose, "eglChooseConfig");
    LOAD(PFNEGLBINDAPIPROC, bind, "eglBindAPI");
    LOAD(PFNEGLCREATECONTEXTPROC, context, "eglCreateContext");
    LOAD(PFNEGLCREATEPBUFFERSURFACEPROC, pbuffer, "eglCreatePbufferSurface");
    LOAD(PFNEGLMAKECURRENTPROC, current, "eglMakeCurrent");
    LOAD(PFNEGLGETPROCADDRESSPROC, proc_address, "eglGetProcAddress");
    LOAD(PFNEGLTERMINATEPROC, terminate, "eglTerminate");
    if (!display || !initialize || !get_error || !choose || !bind || !context ||
        !pbuffer || !current || !proc_address || !terminate)
        return 3;
    EGLDisplay dpy = display(EGL_DEFAULT_DISPLAY);
    EGLint major, minor;
    if (dpy == EGL_NO_DISPLAY || !initialize(dpy, &major, &minor))
        FAIL("eglInitialize");
    printf("KBASE_HUAWEI_EGL=%d.%d\n", major, minor);
    fflush(stdout);
    const EGLint wanted[] = { EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RENDERABLE_TYPE,
        EGL_OPENGL_ES2_BIT, EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE };
    const EGLint attributes[] = { EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE };
    const EGLint bounds[] = { EGL_WIDTH, 16, EGL_HEIGHT, 16, EGL_NONE };
    EGLConfig cfg;
    EGLint count;
    if (!choose(dpy, wanted, &cfg, 1, &count) || !count || !bind(EGL_OPENGL_ES_API))
        FAIL("eglChooseConfig");
    EGLContext ctx = context(dpy, cfg, EGL_NO_CONTEXT, attributes);
    if (ctx == EGL_NO_CONTEXT)
        FAIL("eglCreateContext");
    EGLSurface target = pbuffer(dpy, cfg, bounds);
    if (target == EGL_NO_SURFACE || !current(dpy, target, target, ctx))
        FAIL("eglMakeCurrent");
    void (*clear_color)(GLfloat, GLfloat, GLfloat, GLfloat) = (void *)proc_address("glClearColor");
    void (*clear)(GLbitfield) = (void *)proc_address("glClear");
    void (*read_pixels)(GLint, GLint, GLsizei, GLsizei, GLenum, GLenum, void *) =
        (void *)proc_address("glReadPixels");
    const GLubyte *(*string)(GLenum) = (void *)proc_address("glGetString");
    if (!clear_color || !clear || !read_pixels || !string)
        return 4;
    GLubyte pixel[4] = { 0 };
    clear_color(1, 0, 1, 1);
    clear(GL_COLOR_BUFFER_BIT);
    read_pixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
    printf("renderer=%s pixel=%u,%u,%u,%u\n", string(GL_RENDERER),
           pixel[0], pixel[1], pixel[2], pixel[3]);
    int status = pixel[0] == 255 && !pixel[1] && pixel[2] == 255 && pixel[3] == 255 ? 0 : 5;
    if (!status)
        status = render_display_buffer(dpy, proc_address);
    if (!status)
        status = render_minigbm_buffer(dpy, proc_address);
    terminate(dpy);
    return status;
}
