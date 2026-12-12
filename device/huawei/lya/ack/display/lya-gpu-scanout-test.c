// SPDX-License-Identifier: Apache-2.0
/* Joint diagnostic: render two immutable full-screen DMA-BUFs with Mali,
 * then request their display using standard DRM/KMS. The candidate kernel
 * retains submitted objects until reboot; this is not an Android compositor.
 */
#define main lya_single_dmabuf_test_main
#include "lya-gpu-dmabuf-test.c"
#undef main
#include <poll.h>
#include <stdlib.h>
#include <linux/sync_file.h>

#define TEST_WIDTH 1440U
#define TEST_HEIGHT 3120U
#define FLIP_COOKIE 0x4c5941464c495031ULL

struct test_buffer {
 struct drm_mode_create_dumb dumb;
 int dmafd;
 unsigned char *mapping;
 __u32 fb_id;
 EGLImageKHR image;
 GLuint texture, fbo;
};

static int create_test_buffer(int fd, struct test_buffer *b)
{
 b->dumb.width=TEST_WIDTH; b->dumb.height=TEST_HEIGHT; b->dumb.bpp=32;
 if (ioctl(fd,DRM_IOCTL_MODE_CREATE_DUMB,&b->dumb) || !b->dumb.handle ||
     b->dumb.pitch < TEST_WIDTH*4U || b->dumb.pitch > 8192 || (b->dumb.pitch & 15) ||
     b->dumb.size < (unsigned long long)b->dumb.pitch*TEST_HEIGHT || b->dumb.size > 64U*1024U*1024U)
  return -1;
 struct drm_prime_handle prime={.handle=b->dumb.handle,.flags=DRM_CLOEXEC|DRM_RDWR,.fd=-1};
 if (ioctl(fd,DRM_IOCTL_PRIME_HANDLE_TO_FD,&prime) || prime.fd<0) return -1;
 b->dmafd=prime.fd;
 b->mapping=mmap(NULL,b->dumb.size,PROT_READ,MAP_SHARED,b->dmafd,0);
 if (b->mapping==MAP_FAILED) return -1;
 struct drm_mode_fb_cmd2 fb={.width=TEST_WIDTH,.height=TEST_HEIGHT,.pixel_format=DRM_FORMAT_ABGR8888,
  .handles={b->dumb.handle},.pitches={b->dumb.pitch}};
 if (ioctl(fd,DRM_IOCTL_MODE_ADDFB2,&fb) || !fb.fb_id) return -1;
 b->fb_id=fb.fb_id;
 return 0;
}

static int render_test_buffer(EGLDisplay dpy, struct test_buffer *b, unsigned channel,
                              PFNEGLCREATEIMAGEKHRPROC create_image,
                              PFNGLEGLIMAGETARGETTEXTURE2DOESPROC image_texture)
{
 const EGLint attrs[]={EGL_WIDTH,TEST_WIDTH,EGL_HEIGHT,TEST_HEIGHT,
  EGL_LINUX_DRM_FOURCC_EXT,DRM_FORMAT_ABGR8888,EGL_DMA_BUF_PLANE0_FD_EXT,b->dmafd,
  EGL_DMA_BUF_PLANE0_OFFSET_EXT,0,EGL_DMA_BUF_PLANE0_PITCH_EXT,(EGLint)b->dumb.pitch,EGL_NONE};
 if (channel>2) return -1;
 if (!b->fbo) {
  b->image=create_image(dpy,EGL_NO_CONTEXT,EGL_LINUX_DMA_BUF_EXT,NULL,attrs);
  if (b->image==EGL_NO_IMAGE_KHR) return -1;
  glGenTextures(1,&b->texture);glBindTexture(GL_TEXTURE_2D,b->texture);
  image_texture(GL_TEXTURE_2D,(GLeglImageOES)b->image);
  glGenFramebuffers(1,&b->fbo);glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);
  glFramebufferTexture2D(GL_FRAMEBUFFER,GL_COLOR_ATTACHMENT0,GL_TEXTURE_2D,b->texture,0);
 } else glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);
 if (glGetError()!=GL_NO_ERROR || glCheckFramebufferStatus(GL_FRAMEBUFFER)!=GL_FRAMEBUFFER_COMPLETE) return -1;
 glClearColor(channel==0,channel==1,channel==2,1);glClear(GL_COLOR_BUFFER_BIT);
 unsigned char pixel[4]={0};
 glReadPixels(TEST_WIDTH/2,TEST_HEIGHT/2,1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);glFinish();
 if (glGetError()!=GL_NO_ERROR || pixel[channel]<250) return -1;
 for (unsigned i=0;i<3;i++) if (i!=channel && pixel[i]>5) return -1;
 struct dma_buf_sync sync={.flags=DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ};
 if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync)) return -1;
 const unsigned char *p=b->mapping+(TEST_HEIGHT/2)*b->dumb.pitch+(TEST_WIDTH/2)*4;
 int good=p[channel]>=250;
 for (unsigned i=0;i<3;i++) if (i!=channel && p[i]>5) good=0;
 sync.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ;
 if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync) || !good) return -1;
 return 0;
}

/* Export the implicit DMA-BUF write dependency. Reuse is allowed only after
 * successful completion; the currently displayed buffer must remain busy.
 */
static int check_display_fence(int dmafd, int expect_ready)
{
 struct dma_buf_export_sync_file export={.flags=DMA_BUF_SYNC_WRITE,.fd=-1};
 if (ioctl(dmafd,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&export) || export.fd<0) return -1;
 struct pollfd pollfd={.fd=export.fd,.events=POLLIN};
 int ready=poll(&pollfd,1,expect_ready?5000:0), result=-1;
 if (expect_ready && ready==1 && (pollfd.revents&POLLIN)) {
  struct sync_file_info info={0};
  if (!ioctl(export.fd,SYNC_IOC_FILE_INFO,&info) && info.status==1) result=0;
 } else if (!expect_ready && ready==0) result=0;
 close(export.fd);
 return result;
}

/* Identify an unsignaled display fence inside the exported writer dependency. */
static int check_exported_display_fence(int dmafd)
{
 struct dma_buf_export_sync_file export={.flags=DMA_BUF_SYNC_WRITE,.fd=-1};
 struct sync_file_info info={0};
 struct sync_fence_info *fences=NULL;
 int result=-1;
 if (ioctl(dmafd,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&export) || export.fd<0) return -1;
 if (ioctl(export.fd,SYNC_IOC_FILE_INFO,&info) || !info.num_fences || info.num_fences>64) goto out;
 unsigned count=info.num_fences;
 fences=calloc(count,sizeof(*fences));
 if (!fences) goto out;
 info.sync_fence_info=(__u64)(uintptr_t)fences;
 if (ioctl(export.fd,SYNC_IOC_FILE_INFO,&info) || info.num_fences>count) goto out;
 for (unsigned i=0;i<info.num_fences;i++) {
  if (!strncmp(fences[i].driver_name,"lya-dss",sizeof(fences[i].driver_name)) &&
      fences[i].status==0) { result=0; break; }
 }
out:
 free(fences);
 close(export.fd);
 return result;
}

/* Preserve the original sync_file so its release cannot be confused with a
 * later export of the same DMA-BUF reservation. */
static int pending_file_driver(int fd,const char *driver)
{
 struct sync_file_info info={0};struct sync_fence_info fences[64]={0};
 if (ioctl(fd,SYNC_IOC_FILE_INFO,&info) || info.status || !info.num_fences || info.num_fences>64) return -1;
 info.sync_fence_info=(__u64)(uintptr_t)fences;
 if (ioctl(fd,SYNC_IOC_FILE_INFO,&info) || info.num_fences>64) return -1;
 for(unsigned i=0;i<info.num_fences;i++) {
  if (!fences[i].status && (!driver || !strncmp(fences[i].driver_name,driver,strlen(driver)))) {
   printf("GPU_KMS_PENDING_FILE driver=%s fd=%d\n",fences[i].driver_name,fd);
   return 0;
  }
 }
 return -1;
}

static int completed_fence_time(int fd, const char *driver, __u64 *timestamp)
{
 struct sync_file_info info={0};struct sync_fence_info fences[64]={0};
 int rc=ioctl(fd,SYNC_IOC_FILE_INFO,&info);
 printf("GPU_KMS_FENCE_INFO rc=%d errno=%d status=%d count=%u driver_filter=%s\n",rc,rc?errno:0,info.status,info.num_fences,driver?driver:"any");
 if (rc || info.status!=1 || !info.num_fences || info.num_fences>64) return -1;
 info.sync_fence_info=(__u64)(uintptr_t)fences;
 rc=ioctl(fd,SYNC_IOC_FILE_INFO,&info);
 printf("GPU_KMS_FENCE_DETAIL rc=%d errno=%d count=%u\n",rc,rc?errno:0,info.num_fences);
 if (rc || info.num_fences>64) return -1;
 *timestamp=0;
 for(unsigned i=0;i<info.num_fences;i++) {
  printf("GPU_KMS_FENCE_LEAF driver=%s status=%d timestamp_ns=%llu\n",fences[i].driver_name,fences[i].status,(unsigned long long)fences[i].timestamp_ns);
  if (fences[i].status!=1) return -1;
  if (!driver || !strncmp(fences[i].driver_name,driver,strlen(driver))) {
   if (fences[i].timestamp_ns>*timestamp)*timestamp=fences[i].timestamp_ns;
   printf("GPU_KMS_FENCE_COMPLETED driver=%s timestamp_ns=%llu\n",fences[i].driver_name,
          (unsigned long long)fences[i].timestamp_ns);
  }
 }
 return *timestamp?0:-1;
}

/* A short independent GPU render keeps B's producer pending while the next
 * A commit prepares. Shader work is bounded and has no external dependency. */
static int queue_busy_green(struct test_buffer *b)
{
 const char *vs="attribute vec2 p; void main(){gl_Position=vec4(p,0.,1.);}";
 const char *fs="precision highp float; void main(){float v=gl_FragCoord.x*.001+gl_FragCoord.y*.001;"
  "for(int i=0;i<64;i++){v=fract(sin(v)*43758.5453);} gl_FragColor=vec4(v*.001,1.,0.,1.);}";
 GLuint v=glCreateShader(GL_VERTEX_SHADER),f=glCreateShader(GL_FRAGMENT_SHADER);
 glShaderSource(v,1,&vs,NULL);glCompileShader(v);
 glShaderSource(f,1,&fs,NULL);glCompileShader(f);
 GLint ok=0;glGetShaderiv(v,GL_COMPILE_STATUS,&ok);if(!ok)return -1;
 glGetShaderiv(f,GL_COMPILE_STATUS,&ok);if(!ok)return -1;
 GLuint program=glCreateProgram();glAttachShader(program,v);glAttachShader(program,f);
 glBindAttribLocation(program,0,"p");glLinkProgram(program);
 glGetProgramiv(program,GL_LINK_STATUS,&ok);if(!ok)return -1;
 const GLfloat triangle[]={-1,-1,3,-1,-1,3};
 glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);glViewport(0,0,TEST_WIDTH,TEST_HEIGHT);
 glUseProgram(program);glVertexAttribPointer(0,2,GL_FLOAT,GL_FALSE,0,triangle);glEnableVertexAttribArray(0);
 glDrawArrays(GL_TRIANGLES,0,3);glDisableVertexAttribArray(0);glUseProgram(0);
 return glGetError()==GL_NO_ERROR?0:-1;
}

static int verify_blue_buffer(struct test_buffer *b)
{
 unsigned char pixel[4]={0};
 glBindFramebuffer(GL_FRAMEBUFFER,b->fbo);
 glReadPixels(TEST_WIDTH/2,TEST_HEIGHT/2,1,1,GL_RGBA,GL_UNSIGNED_BYTE,pixel);glFinish();
 if (glGetError()!=GL_NO_ERROR || pixel[0]>5 || pixel[1]>5 || pixel[2]<250) return -1;
 struct dma_buf_sync sync={.flags=DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ};
 if (ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync)) return -1;
 const unsigned char *p=b->mapping+(TEST_HEIGHT/2)*b->dumb.pitch+(TEST_WIDTH/2)*4;
 int good=p[0]<=5 && p[1]<=5 && p[2]>=250;
 sync.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ;
 return ioctl(b->dmafd,DMA_BUF_IOCTL_SYNC,&sync) || !good ? -1:0;
}

static int display_mode(int fd, __u32 *crtc_id, __u32 *connector_id,
                        struct drm_mode_modeinfo *mode)
{
 __u32 crtcs[4]={0},connectors[4]={0};struct drm_mode_modeinfo modes[8]={0};
 struct drm_mode_card_res res={.crtc_id_ptr=(__u64)(uintptr_t)crtcs,
  .connector_id_ptr=(__u64)(uintptr_t)connectors,.count_crtcs=4,.count_connectors=4};
 if (ioctl(fd,DRM_IOCTL_MODE_GETRESOURCES,&res) || res.count_crtcs!=1 || res.count_connectors!=1) return -1;
 struct drm_mode_get_connector conn={.connector_id=connectors[0]};
 if (ioctl(fd,DRM_IOCTL_MODE_GETCONNECTOR,&conn) || conn.connection!=1 || conn.count_modes!=1) return -1;
 conn.modes_ptr=(__u64)(uintptr_t)modes;conn.count_modes=8;conn.count_encoders=0;conn.count_props=0;
 if (ioctl(fd,DRM_IOCTL_MODE_GETCONNECTOR,&conn) || conn.count_modes!=1 ||
     modes[0].hdisplay!=TEST_WIDTH || modes[0].vdisplay!=TEST_HEIGHT) return -1;
 *crtc_id=crtcs[0];*connector_id=connectors[0];*mode=modes[0];return 0;
}

static int wait_flip_event(int fd)
{
 struct pollfd pollfd={.fd=fd,.events=POLLIN};
 if (poll(&pollfd,1,5000)!=1 || !(pollfd.revents&POLLIN)) return -1;
 unsigned char bytes[256];ssize_t n=read(fd,bytes,sizeof(bytes));
 if (n<(ssize_t)sizeof(struct drm_event_vblank)) return -1;
 size_t pos=0;
 while (pos+sizeof(struct drm_event)<=(size_t)n) {
  struct drm_event event;memcpy(&event,bytes+pos,sizeof(event));
  if (event.length<sizeof(event) || event.length>(size_t)n-pos) return -1;
  if (event.type==DRM_EVENT_FLIP_COMPLETE && event.length>=sizeof(struct drm_event_vblank)) {
   struct drm_event_vblank v;memcpy(&v,bytes+pos,sizeof(v));
   if (v.user_data!=FLIP_COOKIE) return -1;
   printf("GPU_KMS_FLIP_EVENT sequence=%u timestamp=%u.%06u\n",v.sequence,v.tv_sec,v.tv_usec);
   return 0;
  }
  pos+=event.length;
 }
 return -1;
}

int main(int argc,char **argv)
{
 int result=1,fd=-1,recycle=0,three=0,power_cycle=0,retain=0,queued=0;struct test_buffer buffers[3]={0};
 __u32 crtc_id=0,connector_id=0;struct drm_mode_modeinfo mode={0};
 if (argc==2 && !strcmp(argv[1],"--recycle")) recycle=1;
 else if (argc==2 && !strcmp(argv[1],"--recycle-three")) recycle=three=1;
 else if (argc==2 && !strcmp(argv[1],"--power-cycle")) power_cycle=1;
 else if (argc==2 && !strcmp(argv[1],"--retain")) retain=1;
 else if (argc==2 && !strcmp(argv[1],"--queued-producer")) queued=1;
 else if (argc!=2 || strcmp(argv[1],"--run")) {fprintf(stderr,"usage: %s --run|--recycle|--recycle-three|--power-cycle|--retain|--queued-producer\n",argv[0]);return 64;}
 const char *const props[]={"/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-kms-direct",
  "/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-hold",
  "/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-vblank",
  "/proc/device-tree/boot-display@e8650000/huawei,experimental-cma-buffers"};
 for (unsigned i=0;i<sizeof(props)/sizeof(props[0]);i++)
  if (access(props[i],F_OK)) {fprintf(stderr,"GPU_KMS_REQUIRED_DT_PROPERTY_MISSING %s\n",props[i]);goto out;}
 if (retain && access("/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-bus-drain",F_OK)) {
  fprintf(stderr,"GPU_KMS_RETAIN_DRAIN_DT_MISSING\n");goto out;
 }
 if (recycle && access("/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-recycle",F_OK)) {
  fprintf(stderr,"GPU_KMS_RECYCLE_DT_PROPERTY_MISSING\n");goto out;
 }
 fd=display_fd();
 if (fd<0 || display_mode(fd,&crtc_id,&connector_id,&mode) ||
     create_test_buffer(fd,&buffers[0]) || create_test_buffer(fd,&buffers[1]) ||
     (three && create_test_buffer(fd,&buffers[2]))) {
  fprintf(stderr,"GPU_KMS_BUFFER_OR_MODE_FAILED\n");goto out;
 }
 PFNEGLGETPLATFORMDISPLAYEXTPROC platform=(PFNEGLGETPLATFORMDISPLAYEXTPROC)eglGetProcAddress("eglGetPlatformDisplayEXT");
 if (!platform) {fprintf(stderr,"GPU_KMS_NO_PLATFORM\n");goto out;}
 EGLDisplay dpy=platform(EGL_PLATFORM_SURFACELESS_MESA,EGL_DEFAULT_DISPLAY,NULL);
 if (dpy==EGL_NO_DISPLAY || !eglInitialize(dpy,NULL,NULL) ||
     !has_extension(eglQueryString(dpy,EGL_EXTENSIONS),"EGL_EXT_image_dma_buf_import") || !eglBindAPI(EGL_OPENGL_ES_API)) {
  fprintf(stderr,"GPU_KMS_EGL_INIT_FAILED %#x\n",eglGetError());goto out;
 }
 PFNEGLCREATEIMAGEKHRPROC create_image=(PFNEGLCREATEIMAGEKHRPROC)eglGetProcAddress("eglCreateImageKHR");
 PFNGLEGLIMAGETARGETTEXTURE2DOESPROC image_texture=(PFNGLEGLIMAGETARGETTEXTURE2DOESPROC)eglGetProcAddress("glEGLImageTargetTexture2DOES");
 const EGLint config_attrs[]={EGL_SURFACE_TYPE,EGL_PBUFFER_BIT,EGL_RENDERABLE_TYPE,EGL_OPENGL_ES2_BIT,
  EGL_RED_SIZE,8,EGL_GREEN_SIZE,8,EGL_BLUE_SIZE,8,EGL_NONE};
 EGLConfig config;EGLint count=0;
 if (!create_image || !image_texture || !eglChooseConfig(dpy,config_attrs,&config,1,&count) || count!=1) {
  fprintf(stderr,"GPU_KMS_EGL_CONFIG_FAILED\n");goto out;
 }
 const EGLint ctx_attrs[]={EGL_CONTEXT_CLIENT_VERSION,2,EGL_NONE},surf_attrs[]={EGL_WIDTH,1,EGL_HEIGHT,1,EGL_NONE};
 EGLContext ctx=eglCreateContext(dpy,config,EGL_NO_CONTEXT,ctx_attrs);
 EGLSurface surf=eglCreatePbufferSurface(dpy,config,surf_attrs);
 if (ctx==EGL_NO_CONTEXT || surf==EGL_NO_SURFACE || !eglMakeCurrent(dpy,surf,surf,ctx)) {
  fprintf(stderr,"GPU_KMS_EGL_CONTEXT_FAILED %#x\n",eglGetError());goto out;
 }
 const char *renderer=(const char *)glGetString(GL_RENDERER);
 if (!renderer || (!strstr(renderer,"Mali") && !strstr(renderer,"Panfrost") && !strstr(renderer,"panfrost"))) {
  fprintf(stderr,"GPU_KMS_WRONG_RENDERER %s\n",renderer?renderer:"(null)");goto out;
 }
 printf("GPU_KMS_RENDERER %s\n",renderer);
 for (unsigned i=0;i<(three?3U:2U);i++) if (render_test_buffer(dpy,&buffers[i],i,create_image,image_texture)) {
  fprintf(stderr,"GPU_KMS_RENDER_FAILED buffer=%u\n",i);goto out;
 }
 puts("GPU_KMS_BOTH_BUFFERS_RENDERED_AND_READ_BACK");fflush(stdout);
 struct drm_mode_crtc crtc={.set_connectors_ptr=(__u64)(uintptr_t)&connector_id,.count_connectors=1,
  .crtc_id=crtc_id,.fb_id=buffers[0].fb_id,.mode_valid=1,.mode=mode};
 if (ioctl(fd,DRM_IOCTL_MODE_SETCRTC,&crtc)) {fprintf(stderr,"GPU_KMS_SETCRTC_FAILED\n");goto out;}
 puts("GPU_KMS_FIRST_SUBMITTED");fflush(stdout);usleep(500000);
 struct drm_mode_crtc_page_flip flip={.crtc_id=crtc_id,.fb_id=buffers[1].fb_id,
  .flags=DRM_MODE_PAGE_FLIP_EVENT,.user_data=FLIP_COOKIE};
 if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd)) {
  fprintf(stderr,"GPU_KMS_FLIP_FAILED_OR_TIMEOUT\n");goto out;
 }
 puts("GPU_KMS_TWO_BUFFERS_SUBMITTED_CHECK_KERNEL_AND_DISPLAY");fflush(stdout);
 if (queued) {
  if (!has_extension(eglQueryString(dpy,EGL_EXTENSIONS),"EGL_ANDROID_native_fence_sync") ||
      !has_extension(eglQueryString(dpy,EGL_EXTENSIONS),"EGL_KHR_wait_sync")) {
   fprintf(stderr,"GPU_KMS_NATIVE_FENCE_EXTENSIONS_MISSING\n");goto out;
  }
  PFNEGLCREATESYNCKHRPROC create_sync=(PFNEGLCREATESYNCKHRPROC)eglGetProcAddress("eglCreateSyncKHR");
  PFNEGLDESTROYSYNCKHRPROC destroy_sync=(PFNEGLDESTROYSYNCKHRPROC)eglGetProcAddress("eglDestroySyncKHR");
  PFNEGLWAITSYNCKHRPROC wait_sync=(PFNEGLWAITSYNCKHRPROC)eglGetProcAddress("eglWaitSyncKHR");
  PFNEGLDUPNATIVEFENCEFDANDROIDPROC dup_fence=(PFNEGLDUPNATIVEFENCEFDANDROIDPROC)eglGetProcAddress("eglDupNativeFenceFDANDROID");
  if (!create_sync || !destroy_sync || !wait_sync || !dup_fence) goto out;
  flip.fb_id=buffers[0].fb_id;
  if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd)) goto out;
  struct dma_buf_export_sync_file held={.flags=DMA_BUF_SYNC_WRITE,.fd=-1};
  if (check_exported_display_fence(buffers[0].dmafd) ||
      ioctl(buffers[0].dmafd,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&held) || held.fd<0) goto out;
  /* Submit B first, before importing the old A read as a GPU wait. */
  if (queue_busy_green(&buffers[1])) {fprintf(stderr,"GPU_KMS_BUSY_RENDER_FAILED\n");goto out;}
  const EGLint busy_attrs[]={EGL_SYNC_NATIVE_FENCE_FD_ANDROID,EGL_NO_NATIVE_FENCE_FD_ANDROID,EGL_NONE};
  EGLSyncKHR busy_sync=create_sync(dpy,EGL_SYNC_NATIVE_FENCE_ANDROID,busy_attrs);
  glFlush();
  int busy=busy_sync==EGL_NO_SYNC_KHR?-1:dup_fence(dpy,busy_sync);
  if (busy<0)goto out;
  if (pending_file_driver(held.fd,"lya-dss")) goto out;
  int input_fd=dup(held.fd);
  const EGLint wait_attrs[]={EGL_SYNC_NATIVE_FENCE_FD_ANDROID,input_fd,EGL_NONE};
  EGLSyncKHR input=create_sync(dpy,EGL_SYNC_NATIVE_FENCE_ANDROID,wait_attrs);
  if (input==EGL_NO_SYNC_KHR || !wait_sync(dpy,input,0)) goto out;
  glBindFramebuffer(GL_FRAMEBUFFER,buffers[0].fbo);
  glClearColor(0,0,1,1);glClear(GL_COLOR_BUFFER_BIT);
  const EGLint output_attrs[]={EGL_SYNC_NATIVE_FENCE_FD_ANDROID,EGL_NO_NATIVE_FENCE_FD_ANDROID,EGL_NONE};
  EGLSyncKHR output=create_sync(dpy,EGL_SYNC_NATIVE_FENCE_ANDROID,output_attrs);
  glFlush();
  int producer=output==EGL_NO_SYNC_KHR?-1:dup_fence(dpy,output);
  if (producer<0 || glGetError()!=GL_NO_ERROR) goto out;
  struct pollfd old_read={.fd=held.fd,.events=POLLIN},writer={.fd=producer,.events=POLLIN};
  if (poll(&old_read,1,0)!=0 || poll(&writer,1,0)!=0) {
   fprintf(stderr,"GPU_KMS_PRODUCER_NOT_WAITING_FOR_OLD_READ\n");goto out;
  }
  if (pending_file_driver(producer,NULL)) goto out;
  struct dma_buf_import_sync_file imported={.flags=DMA_BUF_SYNC_WRITE,.fd=producer};
  if (ioctl(buffers[0].dmafd,DMA_BUF_IOCTL_IMPORT_SYNC_FILE,&imported)) goto out;
  puts("GPU_KMS_QUEUED_PRODUCER_WAITING_ON_OLD_READ");fflush(stdout);
  /* Nonblocking B starts replacement; blocking A can prepare its future
   * read while B is in flight, then wait for the queued GPU producer. */
  flip.fb_id=buffers[1].fb_id;
  if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip)) {
   fprintf(stderr,"GPU_KMS_INTERVENING_REPLACEMENT_FAILED errno=%d\n",errno);goto out;
  }
  struct pollfd busy_poll={.fd=busy,.events=POLLIN};
  printf("GPU_KMS_B_PRODUCER_PENDING %d\n",poll(&busy_poll,1,0)==0);fflush(stdout);
  crtc.fb_id=buffers[0].fb_id;
  if (ioctl(fd,DRM_IOCTL_MODE_SETCRTC,&crtc)) {
   fprintf(stderr,"GPU_KMS_PENDING_PRODUCER_RESUBMIT_FAILED errno=%d\n",errno);goto out;
  }
  __u64 old_ns=0,producer_ns=0;
  int old_ready=poll(&old_read,1,0),producer_ready=poll(&writer,1,0);
  printf("GPU_KMS_QUEUE_STATUS old=%d/%x producer=%d/%x\n",old_ready,old_read.revents,producer_ready,writer.revents);fflush(stdout);
  if (wait_flip_event(fd) || poll(&old_read,1,0)!=1 || poll(&writer,1,0)!=1 ||
      completed_fence_time(held.fd,NULL,&old_ns) ||
      completed_fence_time(producer,NULL,&producer_ns) || producer_ns<old_ns ||
      check_display_fence(buffers[0].dmafd,0) || check_display_fence(buffers[1].dmafd,1)) {
   fprintf(stderr,"GPU_KMS_QUEUED_PRODUCER_ORDER_OR_PIXELS_FAILED\n");goto out;
  }
  puts("GPU_KMS_NEW_CURRENT_PENDING_AFTER_PRODUCER");fflush(stdout);
  /* Panfrost's CPU mapping wait covers READ dependencies too. Retire the
   * new A scanout before glReadPixels; reading it while current would wait
   * for the display ownership that this same process must replace. */
  flip.fb_id=buffers[1].fb_id;
  if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd) ||
      check_display_fence(buffers[0].dmafd,1) || verify_blue_buffer(&buffers[0])) {
   fprintf(stderr,"GPU_KMS_QUEUED_BLUE_READBACK_FAILED\n");goto out;
  }
  destroy_sync(dpy,input);destroy_sync(dpy,output);destroy_sync(dpy,busy_sync);close(busy);close(producer);close(held.fd);
  puts("GPU_KMS_QUEUED_PRODUCER_RELEASE_RENDER_AND_PRESENT_PASSED");fflush(stdout);
 }
 if (retain) {
  struct dma_buf_export_sync_file held={.flags=DMA_BUF_SYNC_WRITE,.fd=-1};
  struct drm_mode_fb_cmd2 alias_fb={.width=TEST_WIDTH,.height=TEST_HEIGHT,.pixel_format=DRM_FORMAT_ABGR8888,
   .handles={buffers[1].dumb.handle},.pitches={buffers[1].dumb.pitch}};
  if (check_exported_display_fence(buffers[1].dmafd) ||
      ioctl(buffers[1].dmafd,DMA_BUF_IOCTL_EXPORT_SYNC_FILE,&held) || held.fd<0 ||
      ioctl(fd,DRM_IOCTL_MODE_ADDFB2,&alias_fb) || !alias_fb.fb_id) {
   fprintf(stderr,"GPU_KMS_RETAIN_EXPORT_OR_ALIAS_FAILED\n");goto out;
  }
  struct pollfd old_read={.fd=held.fd,.events=POLLIN};
  for(unsigned i=0;i<12;i++) {
   flip.fb_id=i&1?alias_fb.fb_id:buffers[1].fb_id;
   if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd) ||
       poll(&old_read,1,0)!=0 || check_display_fence(buffers[1].dmafd,0) ||
       check_display_fence(buffers[0].dmafd,1)) {
    fprintf(stderr,"GPU_KMS_RETAIN_PENDING_FAILED frame=%u errno=%d\n",i,errno);goto out;
   }
   printf("GPU_KMS_RETAIN_PRESENT %u alias=%u prior_export_pending=1\n",i,i&1);fflush(stdout);
  }
  flip.fb_id=buffers[0].fb_id;
  struct sync_file_info info={0};
  if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd) ||
      poll(&old_read,1,5000)!=1 || !(old_read.revents&POLLIN) ||
      ioctl(held.fd,SYNC_IOC_FILE_INFO,&info) || info.status!=1 ||
      check_display_fence(buffers[1].dmafd,1) || check_display_fence(buffers[0].dmafd,0)) {
   fprintf(stderr,"GPU_KMS_RETAIN_REPLACEMENT_RELEASE_FAILED\n");goto out;
  }
  close(held.fd);
  puts("GPU_KMS_RETAIN_AND_REPLACEMENT_FENCES_PASSED");fflush(stdout);
 }
 if (power_cycle) {
  if (access("/proc/device-tree/boot-display@e8650000/huawei,experimental-boe-sleep",F_OK)) {
   fprintf(stderr,"GPU_KMS_PANEL_SLEEP_DT_MISSING\n");goto out;
  }
  for (unsigned cycle=0;cycle<2;cycle++) {
   if (check_display_fence(buffers[cycle?0:1].dmafd,0)) {
    fprintf(stderr,"GPU_KMS_PRE_DISABLE_FENCE_FAILED\n");goto out;
   }
   struct drm_mode_crtc disable={.crtc_id=crtc_id};
   if (ioctl(fd,DRM_IOCTL_MODE_SETCRTC,&disable) ||
       check_display_fence(buffers[0].dmafd,1) || check_display_fence(buffers[1].dmafd,1)) {
    fprintf(stderr,"GPU_KMS_DISABLE_RELEASE_FAILED cycle=%u errno=%d\n",cycle,errno);goto out;
   }
   /* The last UI buffer can now be written while the panel sleeps. Resume
    * must refresh driver-owned park storage, never this producer's buffer. */
   if (render_test_buffer(dpy,&buffers[1],(cycle+2)%3,create_image,image_texture)) {
    fprintf(stderr,"GPU_KMS_SLEEP_RENDER_FAILED\n");goto out;
   }
   crtc.fb_id=buffers[1].fb_id;
   if (ioctl(fd,DRM_IOCTL_MODE_SETCRTC,&crtc) || check_display_fence(buffers[1].dmafd,0)) {
    fprintf(stderr,"GPU_KMS_RESUME_FENCE_FAILED\n");goto out;
   }
   flip.fb_id=buffers[0].fb_id;
   if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd) ||
       check_display_fence(buffers[1].dmafd,1) || check_display_fence(buffers[0].dmafd,0)) {
    fprintf(stderr,"GPU_KMS_POST_RESUME_FENCE_FAILED\n");goto out;
   }
   printf("GPU_KMS_PANEL_CYCLE_PASSED %u\n",cycle);fflush(stdout);
  }
  puts("GPU_KMS_PANEL_RELEASE_AND_RESUME_PASSED");fflush(stdout);
 }
 if (three) {
  /* After B completes, A and B must both remain write-blocked. A third
   * buffer permits another distinct submission without touching either. */
  if (check_display_fence(buffers[0].dmafd,0) || check_display_fence(buffers[1].dmafd,0) ||
      check_display_fence(buffers[2].dmafd,1) ||
      check_exported_display_fence(buffers[0].dmafd) ||
      check_exported_display_fence(buffers[1].dmafd)) {
   fprintf(stderr,"GPU_KMS_THREE_INITIAL_FENCE_FAILED\n");goto out;
  }
  puts("GPU_KMS_EXPORTED_DISPLAY_FENCES_IDENTIFIED");fflush(stdout);
  flip.fb_id=buffers[2].fb_id;
  if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd)) {
   fprintf(stderr,"GPU_KMS_THIRD_FLIP_FAILED\n");goto out;
  }
  puts("GPU_KMS_THREE_BUFFERS_SUBMITTED");fflush(stdout);
 }
 if (recycle) {
  for (unsigned frame=0;frame<6;frame++) {
   unsigned index=three?frame%3U:frame&1U,current=three?(index+2U)%3U:1U-index,channel=(frame+2U)%3U;
   if (check_display_fence(buffers[index].dmafd,1) || check_display_fence(buffers[current].dmafd,0) ||
       (three && check_display_fence(buffers[(index+1U)%3U].dmafd,0))) {
    fprintf(stderr,"GPU_KMS_FENCE_STATE_FAILED frame=%u\n",frame);goto out;
   }
   if (render_test_buffer(dpy,&buffers[index],channel,create_image,image_texture)) {
    fprintf(stderr,"GPU_KMS_RECYCLE_RENDER_FAILED frame=%u\n",frame);goto out;
   }
   flip.fb_id=buffers[index].fb_id;
   if (ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd)) {
    fprintf(stderr,"GPU_KMS_RECYCLE_FLIP_FAILED frame=%u\n",frame);goto out;
   }
   printf("GPU_KMS_RECYCLE_FRAME %u buffer=%u channel=%u\n",frame,index,channel);fflush(stdout);
   usleep(150000);
  }
  puts(three?"GPU_KMS_THREE_RECYCLE_FENCE_AND_RENDER_PASSED":"GPU_KMS_RECYCLE_FENCE_AND_RENDER_PASSED");fflush(stdout);
 }
 sleep(5);result=0;
out:
 /* A submitted framebuffer may still be read. The diagnostic kernel retains
  * its objects and fences until reboot; never redraw or explicitly free them.
  * The process exit closes descriptors. No result here proves SMMU or IRQ
  * timing without the accompanying kernel and display observations.
  */
 fflush(stdout);fflush(stderr);_exit(result);
}
