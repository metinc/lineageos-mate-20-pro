// SPDX-License-Identifier: Apache-2.0
/* Two independent display-file imports of one external CMA DMA-BUF.
 * This exercises the diagnostic alias guard; it does not prove DMA retirement. */
#define main lya_single_dmabuf_test_main
#include "lya-gpu-dmabuf-test.c"
#undef main
#include <errno.h>
#include <poll.h>
#include <linux/dma-heap.h>
#include <linux/sync_file.h>
#define TEST_WIDTH 1440U
#define TEST_HEIGHT 3120U
#define FLIP_COOKIE 0x4c5941464c495031ULL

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


struct alias_buffer { int dmafd; __u32 fb; };

static int import_framebuffer(int card, int dmafd, __u32 *fb_id)
{
 struct drm_prime_handle prime={.fd=dmafd};
 struct drm_mode_fb_cmd2 fb={.width=TEST_WIDTH,.height=TEST_HEIGHT,
  .pixel_format=DRM_FORMAT_ABGR8888,.pitches={TEST_WIDTH*4}};
 if (ioctl(card,DRM_IOCTL_PRIME_FD_TO_HANDLE,&prime)) return -1;
 fb.handles[0]=prime.handle;
 if (ioctl(card,DRM_IOCTL_MODE_ADDFB2,&fb)) return -1;
 *fb_id=fb.fb_id;
 return 0;
}

static int alloc_buffer(int heap, int card, struct alias_buffer *b)
{
 struct dma_heap_allocation_data data={.len=(__u64)TEST_WIDTH*4*TEST_HEIGHT,
  .fd_flags=O_RDWR|O_CLOEXEC};
 if (ioctl(heap,DMA_HEAP_IOCTL_ALLOC,&data)) return -1;
 b->dmafd=(int)data.fd;
 return import_framebuffer(card,b->dmafd,&b->fb);
}

int main(int argc,char **argv)
{
 int heap=-1,card=-1,other=-1,result=1;
 struct alias_buffer b[3]={{.dmafd=-1},{.dmafd=-1},{.dmafd=-1}};
 __u32 crtc_id=0,connector_id=0,alias_fb=0;
 struct drm_mode_modeinfo mode={0};
 if (argc!=2 || strcmp(argv[1],"--run")) {
  fprintf(stderr,"usage: %s --run\n",argv[0]);return 64;
 }
 if (access("/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-recycle",F_OK)) {
  fprintf(stderr,"ALIAS_REQUIRED_DIAGNOSTIC_MISSING\n");return 1;
 }
 heap=open("/dev/dma_heap/default_cma_region",O_RDWR|O_CLOEXEC);
 card=display_fd();other=display_fd();
 if(heap<0 || card<0 || other<0 || display_mode(card,&crtc_id,&connector_id,&mode)) {
  perror("ALIAS_OPEN");goto out;
 }
 for(unsigned i=0;i<3;i++) if(alloc_buffer(heap,card,&b[i])) {perror("ALIAS_ALLOC_IMPORT");goto out;}
 /* PRIME cache is per DRM file; import again on a separately opened file. */
 if(import_framebuffer(other,b[0].dmafd,&alias_fb)) {perror("ALIAS_SECOND_IMPORT");goto out;}
 struct drm_mode_crtc crtc={.set_connectors_ptr=(__u64)(uintptr_t)&connector_id,.count_connectors=1,
  .crtc_id=crtc_id,.fb_id=b[0].fb,.mode_valid=1,.mode=mode};
 if(ioctl(card,DRM_IOCTL_MODE_SETCRTC,&crtc)) {perror("ALIAS_SETCRTC");goto out;}
 if(check_display_fence(b[0].dmafd,0)) {fprintf(stderr,"ALIAS_INITIAL_FENCE_NOT_BUSY\n");goto out;}
 struct drm_mode_crtc_page_flip flip={.crtc_id=crtc_id,.fb_id=alias_fb,
  .flags=DRM_MODE_PAGE_FLIP_EVENT,.user_data=FLIP_COOKIE};
 errno=0;
 if(ioctl(card,DRM_IOCTL_MODE_PAGE_FLIP,&flip)!=-1 || errno!=EBUSY) {
  fprintf(stderr,"ALIAS_EXPECTED_EBUSY errno=%d\n",errno);goto out;
 }
 if(check_display_fence(b[0].dmafd,0)) {fprintf(stderr,"ALIAS_FENCE_RELEASED\n");goto out;}
 puts("ALIAS_REJECTED_WHILE_RETAINED");fflush(stdout);
 for(unsigned i=1;i<3;i++) {
  flip.fb_id=b[i].fb;
  if(ioctl(card,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(card)) {
   fprintf(stderr,"ALIAS_SUCCESSOR_FAILED %u errno=%d\n",i,errno);goto out;
  }
 }
 if(check_display_fence(b[0].dmafd,1)) {fprintf(stderr,"ALIAS_OLD_FENCE_NOT_READY\n");goto out;}
 flip.fb_id=alias_fb;
 if(ioctl(card,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(card)) {
  fprintf(stderr,"ALIAS_AFTER_RELEASE_FAILED errno=%d\n",errno);goto out;
 }
 if(check_display_fence(b[0].dmafd,0)) {fprintf(stderr,"ALIAS_NEW_FENCE_NOT_BUSY\n");goto out;}
 puts("ALIAS_ACCEPTED_AFTER_DELAYED_RETIREMENT");fflush(stdout);result=0;
out:
 /* Don't tear down a potentially scanned-out object; close on process exit. */
 if(other>=0) close(other);
 if(card>=0) close(card);
 if(heap>=0) close(heap);
 for(unsigned i=0;i<3;i++) if(b[i].dmafd>=0)close(b[i].dmafd);
 return result;
}
