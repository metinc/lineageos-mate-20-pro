// SPDX-License-Identifier: Apache-2.0
/* Diagnostic: render into a LYA dumb buffer imported by Mesa EGL. It does not
 * present or release a live scanout buffer and must run only in a prepared
 * diagnostic environment with a verified recovery path.
 */
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <GLES2/gl2ext.h>
#include <drm/drm.h>
#include <drm/drm_fourcc.h>
#include <drm/drm_mode.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

static int display_fd(void)
{
 for (int n = 0; n < 64; n++) {
  char path[32], name[64] = {0};
  snprintf(path, sizeof(path), "/dev/dri/card%d", n);
  int fd = open(path, O_RDWR | O_CLOEXEC);
  if (fd < 0) continue;
  struct drm_version v = {.name_len = sizeof(name) - 1, .name = name};
  if (!ioctl(fd, DRM_IOCTL_VERSION, &v) && !strcmp(name, "lya-boot-display"))
   return fd;
  close(fd);
 }
 return -1;
}

static int has_extension(const char *list, const char *name)
{
 size_t len = strlen(name);
 if (!list || !len || strchr(name, ' ')) return 0;
 const char *start = list;
 while ((list = strstr(list, name))) {
  if ((list == start || list[-1] == ' ') && (list[len] == ' ' || !list[len]))
   return 1;
  list += len;
 }
 return 0;
}

int main(int argc, char **argv)
{
 int fd = -1, dmafd = -1, result = 1, initialized = 0;
 EGLDisplay dpy = EGL_NO_DISPLAY;
 EGLContext ctx = EGL_NO_CONTEXT;
 EGLSurface surface = EGL_NO_SURFACE;
 EGLImageKHR image = EGL_NO_IMAGE_KHR;
 GLuint texture = 0, fbo = 0;
 unsigned char *mapping = MAP_FAILED;
 struct drm_mode_create_dumb dumb = {.width = 256, .height = 256, .bpp = 32};
 struct drm_prime_handle prime = {.flags = DRM_CLOEXEC | DRM_RDWR, .fd = -1};
 PFNEGLDESTROYIMAGEKHRPROC destroy_image = NULL;
 if (argc != 2 || strcmp(argv[1], "--run")) {
  fprintf(stderr, "usage: %s --run\n", argv[0]); return 64;
 }
 fd = display_fd();
 if (fd < 0 || ioctl(fd, DRM_IOCTL_MODE_CREATE_DUMB, &dumb) || !dumb.handle ||
     dumb.pitch < 1024 || dumb.pitch > 0x7fffffffU || (dumb.pitch & 15) ||
     dumb.size < (unsigned long long)dumb.pitch * 256) {
  fprintf(stderr, "GPU_TEST_DISPLAY_BUFFER_FAILED\n"); goto out;
 }
 prime.handle = dumb.handle;
 if (ioctl(fd, DRM_IOCTL_PRIME_HANDLE_TO_FD, &prime) || prime.fd < 0) {
  fprintf(stderr, "GPU_TEST_EXPORT_FAILED\n"); goto out;
 }
 dmafd = prime.fd;
 mapping = mmap(NULL, dumb.size, PROT_READ, MAP_SHARED, dmafd, 0);
 if (mapping == MAP_FAILED) { fprintf(stderr,"GPU_TEST_MMAP_FAILED\n"); goto out; }
 PFNEGLGETPLATFORMDISPLAYEXTPROC get_platform =
     (PFNEGLGETPLATFORMDISPLAYEXTPROC)eglGetProcAddress("eglGetPlatformDisplayEXT");
 if (!get_platform) { fprintf(stderr, "GPU_TEST_NO_SURFACELESS_EGL\n"); goto out; }
 dpy = get_platform(EGL_PLATFORM_SURFACELESS_MESA, EGL_DEFAULT_DISPLAY, NULL);
 if (dpy == EGL_NO_DISPLAY || !eglInitialize(dpy, NULL, NULL)) {
  fprintf(stderr, "GPU_TEST_EGL_INIT_FAILED %#x\n", eglGetError()); goto out;
 }
 initialized = 1;
 if (!has_extension(eglQueryString(dpy, EGL_EXTENSIONS), "EGL_EXT_image_dma_buf_import")) {
  fprintf(stderr, "GPU_TEST_NO_DMABUF_IMPORT\n"); goto out;
 }
 PFNEGLCREATEIMAGEKHRPROC create_image =
     (PFNEGLCREATEIMAGEKHRPROC)eglGetProcAddress("eglCreateImageKHR");
 destroy_image = (PFNEGLDESTROYIMAGEKHRPROC)eglGetProcAddress("eglDestroyImageKHR");
 PFNGLEGLIMAGETARGETTEXTURE2DOESPROC image_texture =
     (PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES");
 if (!create_image || !destroy_image || !image_texture || !eglBindAPI(EGL_OPENGL_ES_API)) {
  fprintf(stderr, "GPU_TEST_MISSING_ENTRYPOINT\n"); goto out;
 }
 const EGLint cfg_attrs[] = {EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES2_BIT,
                             EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_NONE};
 EGLConfig cfg; EGLint count = 0;
 if (!eglChooseConfig(dpy, cfg_attrs, &cfg, 1, &count) || count != 1) {
  fprintf(stderr, "GPU_TEST_NO_CONFIG\n"); goto out;
 }
 const EGLint ctx_attrs[] = {EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE};
 const EGLint surf_attrs[] = {EGL_WIDTH,1,EGL_HEIGHT,1,EGL_NONE};
 ctx = eglCreateContext(dpy, cfg, EGL_NO_CONTEXT, ctx_attrs);
 surface = eglCreatePbufferSurface(dpy, cfg, surf_attrs);
 if (ctx == EGL_NO_CONTEXT || surface == EGL_NO_SURFACE || !eglMakeCurrent(dpy,surface,surface,ctx)) {
  fprintf(stderr, "GPU_TEST_CONTEXT_FAILED %#x\n", eglGetError()); goto out;
 }
 const char *renderer = (const char *)glGetString(GL_RENDERER);
 if (!renderer || (!strstr(renderer,"Mali") && !strstr(renderer,"Panfrost") && !strstr(renderer,"panfrost"))) {
  fprintf(stderr, "GPU_TEST_WRONG_RENDERER %s\n", renderer ? renderer : "(null)"); goto out;
 }
 printf("GPU_TEST_RENDERER %s\n", renderer);
 const EGLint img_attrs[] = {EGL_WIDTH,256,EGL_HEIGHT,256,EGL_LINUX_DRM_FOURCC_EXT,DRM_FORMAT_ABGR8888,
   EGL_DMA_BUF_PLANE0_FD_EXT,dmafd,EGL_DMA_BUF_PLANE0_OFFSET_EXT,0,EGL_DMA_BUF_PLANE0_PITCH_EXT,(EGLint)dumb.pitch,EGL_NONE};
 image = create_image(dpy, EGL_NO_CONTEXT, EGL_LINUX_DMA_BUF_EXT, NULL, img_attrs);
 if (image == EGL_NO_IMAGE_KHR) { fprintf(stderr,"GPU_TEST_IMPORT_FAILED %#x\n",eglGetError()); goto out; }
 glGenTextures(1,&texture); glBindTexture(GL_TEXTURE_2D,texture);
 image_texture(GL_TEXTURE_2D,(GLeglImageOES)image);
 glGenFramebuffers(1,&fbo); glBindFramebuffer(GL_FRAMEBUFFER,fbo);
 glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,texture,0);
 if (glGetError() != GL_NO_ERROR || glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
  fprintf(stderr,"GPU_TEST_FRAMEBUFFER_FAILED\n"); goto out;
 }
 for (int i=0;i<3;i++) {
  unsigned char pixel[4] = {0};
  glClearColor(i==0, i==1, i==2, 1); glClear(GL_COLOR_BUFFER_BIT);
  glReadPixels(128,128,1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel); glFinish();
  if (glGetError() != GL_NO_ERROR || pixel[i] < 250 || pixel[(i+1)%3] > 5 || pixel[(i+2)%3] > 5) {
   fprintf(stderr,"GPU_TEST_RENDER_FAILED frame=%d rgba=%u,%u,%u,%u\n",i,pixel[0],pixel[1],pixel[2],pixel[3]); goto out;
  }
  struct dma_buf_sync sync = {.flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ};
  if (ioctl(dmafd,DMA_BUF_IOCTL_SYNC,&sync)) { fprintf(stderr,"GPU_TEST_CPU_SYNC_START_FAILED\n"); goto out; }
  const unsigned char *memory = mapping + 128 * dumb.pitch + 128 * 4;
  int matches = memory[i] >= 250 && memory[(i+1)%3] <= 5 && memory[(i+2)%3] <= 5;
  sync.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ;
  if (ioctl(dmafd,DMA_BUF_IOCTL_SYNC,&sync)) { fprintf(stderr,"GPU_TEST_CPU_SYNC_END_FAILED\n"); goto out; }
  if (!matches) { fprintf(stderr,"GPU_TEST_DMABUF_CONTENT_MISMATCH frame=%d\n",i); goto out; }
 }
 puts("GPU_TEST_RENDERED_SHARED_DMABUF_NO_SCANOUT"); result = 0;
out:
 if (ctx != EGL_NO_CONTEXT && surface != EGL_NO_SURFACE && dpy != EGL_NO_DISPLAY) {
  if (fbo) glDeleteFramebuffers(1,&fbo);
  if (texture) glDeleteTextures(1,&texture);
 }
 if (image != EGL_NO_IMAGE_KHR && destroy_image) destroy_image(dpy,image);
 if (initialized) {
  eglMakeCurrent(dpy,EGL_NO_SURFACE,EGL_NO_SURFACE,EGL_NO_CONTEXT);
  if (surface != EGL_NO_SURFACE) eglDestroySurface(dpy,surface);
  if (ctx != EGL_NO_CONTEXT) eglDestroyContext(dpy,ctx);
  eglTerminate(dpy);
 }
 if (mapping != MAP_FAILED) munmap(mapping,dumb.size);
 if (dmafd >= 0) close(dmafd);
 if (fd >= 0 && dumb.handle) {
  struct drm_mode_destroy_dumb destroy = {.handle = dumb.handle};
  if (ioctl(fd,DRM_IOCTL_MODE_DESTROY_DUMB,&destroy)) result = 1;
 }
 if (fd >= 0) close(fd);
 return result;
}
