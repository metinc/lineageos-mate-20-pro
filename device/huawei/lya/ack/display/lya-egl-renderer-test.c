// SPDX-License-Identifier: GPL-2.0-only
/* Independent Android EGL loader probe. A pbuffer test, not display scanout. */
#include <EGL/egl.h>
#include <GLES2/gl2.h>
#include <stdio.h>
#include <string.h>

int main(void)
{
    EGLDisplay display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    EGLint major, minor, count;
    const EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_PBUFFER_BIT,
        EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT, EGL_RED_SIZE, 8,
        EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8, EGL_NONE};
    const EGLint ctx_attrs[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
    const EGLint surface_attrs[] = {EGL_WIDTH, 8, EGL_HEIGHT, 8, EGL_NONE};
    EGLConfig config;
    if (display == EGL_NO_DISPLAY || !eglInitialize(display, &major, &minor)) {
        fprintf(stderr, "EGL_INIT_FAILED %#x\n", eglGetError());
        return 1;
    }
    if (!eglBindAPI(EGL_OPENGL_ES_API) ||
        !eglChooseConfig(display, attrs, &config, 1, &count) || count != 1) {
        fprintf(stderr, "EGL_CONFIG_FAILED %#x\n", eglGetError());
        return 1;
    }
    EGLContext ctx = eglCreateContext(display, config, EGL_NO_CONTEXT, ctx_attrs);
    EGLSurface surface = eglCreatePbufferSurface(display, config, surface_attrs);
    if (ctx == EGL_NO_CONTEXT || surface == EGL_NO_SURFACE ||
        !eglMakeCurrent(display, surface, surface, ctx)) {
        fprintf(stderr, "EGL_CONTEXT_FAILED %#x\n", eglGetError());
        return 1;
    }
    const char *renderer = (const char *)glGetString(GL_RENDERER);
    const char *vendor = eglQueryString(display, EGL_VENDOR);
    if (!renderer || !vendor) return 1;
    printf("EGL_RENDERER %s\nEGL_VENDOR %s\n", renderer, vendor);
    for (int i = 0; i < 3; i++) {
        unsigned char pixel[4] = {0};
        glClearColor(i == 0, i == 1, i == 2, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        glReadPixels(0, 0, 1, 1, GL_RGBA, GL_UNSIGNED_BYTE, pixel);
        glFinish();
        if (glGetError() != GL_NO_ERROR || pixel[i] < 250 ||
            pixel[(i + 1) % 3] > 5 || pixel[(i + 2) % 3] > 5) {
            fprintf(stderr, "EGL_PIXEL_FAILED %d %u,%u,%u,%u\n", i,
                    pixel[0], pixel[1], pixel[2], pixel[3]);
            return 1;
        }
    }
    FILE *maps = fopen("/proc/self/maps", "r");
    if (!maps) return 1;
    char line[1024];
    while (fgets(line, sizeof(line), maps))
        if (strstr(line, "gallium") || strstr(line, "angle") ||
            strstr(line, "pastel") || strstr(line, "swiftshader"))
            printf("EGL_MAP %s", line);
    fclose(maps);
    eglMakeCurrent(display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    eglDestroySurface(display, surface);
    eglDestroyContext(display, ctx);
    eglTerminate(display);
    puts("EGL_PBUFFER_CLEAR_READBACK_PASSED");
    return 0;
}
