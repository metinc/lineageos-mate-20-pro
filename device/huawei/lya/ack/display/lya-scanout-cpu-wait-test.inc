/* SPDX-License-Identifier: Apache-2.0 */
/* Included after lya-gpu-scanout-test.c helpers in the standalone test. */
#include <pthread.h>
#include <stdatomic.h>
#include <sys/syscall.h>

struct cpu_wait {
 int fd;
 unsigned char *mapping;
 atomic_int entered, done, tid;
 int status;
};

static void *cpu_writer(void *opaque)
{
 struct cpu_wait *w=opaque;
 struct dma_buf_sync sync={.flags=DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE};
 atomic_store_explicit(&w->tid,(int)syscall(SYS_gettid),memory_order_relaxed);
 atomic_store_explicit(&w->entered,1,memory_order_release);
 if (ioctl(w->fd,DMA_BUF_IOCTL_SYNC,&sync)) {w->status=-1;goto done;}
 /* One pixel is enough to exercise real CPU write access. */
 w->mapping[0]=0x34;
 sync.flags=DMA_BUF_SYNC_END|DMA_BUF_SYNC_WRITE;
 if (ioctl(w->fd,DMA_BUF_IOCTL_SYNC,&sync)) {w->status=-2;goto done;}
 w->status=0;
done:
 atomic_store_explicit(&w->done,1,memory_order_release);
 return NULL;
}

int main(int argc,char **argv)
{
 int fd=-1,result=1;struct test_buffer b[3]={0};
 __u32 crtc_id=0,connector_id=0;struct drm_mode_modeinfo mode={0};
 struct cpu_wait w={0};pthread_t thread;
 if(argc!=2 || strcmp(argv[1],"--run")) {fprintf(stderr,"usage: %s --run\n",argv[0]);return 64;}
 if(access("/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-recycle",F_OK)) {
  fprintf(stderr,"CPU_WAIT_REQUIRED_DIAGNOSTIC_MISSING\n");goto out;
 }
 fd=display_fd();
 if(fd<0 || display_mode(fd,&crtc_id,&connector_id,&mode)) {fprintf(stderr,"CPU_WAIT_OPEN_FAILED\n");goto out;}
 for(unsigned i=0;i<3;i++) if(create_test_buffer(fd,&b[i])) {fprintf(stderr,"CPU_WAIT_BUFFER_FAILED\n");goto out;}
 w.fd=b[0].dmafd;w.mapping=mmap(NULL,b[0].dumb.size,PROT_READ|PROT_WRITE,MAP_SHARED,w.fd,0);
 if(w.mapping==MAP_FAILED) {fprintf(stderr,"CPU_WAIT_MAP_FAILED\n");goto out;}
 struct drm_mode_crtc crtc={.set_connectors_ptr=(__u64)(uintptr_t)&connector_id,.count_connectors=1,
  .crtc_id=crtc_id,.fb_id=b[0].fb_id,.mode_valid=1,.mode=mode};
 if(ioctl(fd,DRM_IOCTL_MODE_SETCRTC,&crtc)) {fprintf(stderr,"CPU_WAIT_SETCRTC_FAILED\n");goto out;}
 struct drm_mode_crtc_page_flip flip={.crtc_id=crtc_id,.fb_id=b[1].fb_id,
  .flags=DRM_MODE_PAGE_FLIP_EVENT,.user_data=FLIP_COOKIE};
 if(ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd) ||
    check_display_fence(b[0].dmafd,0)) {fprintf(stderr,"CPU_WAIT_FIRST_FLIP_FAILED\n");goto out;}
 if(pthread_create(&thread,NULL,cpu_writer,&w)) {fprintf(stderr,"CPU_WAIT_THREAD_FAILED\n");goto out;}
 for(int i=0;i<100 && !atomic_load_explicit(&w.entered,memory_order_acquire);i++) usleep(1000);
 if(!atomic_load_explicit(&w.entered,memory_order_acquire)) {fprintf(stderr,"CPU_WAIT_THREAD_NOT_STARTED\n");goto out;}
 usleep(200000);
 if(atomic_load_explicit(&w.done,memory_order_acquire)) {fprintf(stderr,"CPU_WAIT_RETURNED_EARLY status=%d\n",w.status);goto out;}
 char procpath[96]; long sysno; unsigned long sysfd,request;
 snprintf(procpath,sizeof(procpath),"/proc/self/task/%d/syscall",atomic_load(&w.tid));
 FILE *proc=fopen(procpath,"r");
 if(!proc || fscanf(proc,"%ld %lx %lx",&sysno,&sysfd,&request)!=3) {
  if(proc) fclose(proc);
  fprintf(stderr,"CPU_WAIT_SYSCALL_UNAVAILABLE\n");goto out;
 }
 fclose(proc);
 if(sysno!=SYS_ioctl || sysfd!=(unsigned long)w.fd || request!=(unsigned long)DMA_BUF_IOCTL_SYNC) {
  fprintf(stderr,"CPU_WAIT_NOT_IN_SYNC_IOCTL %ld %lu %lx\n",sysno,sysfd,request);goto out;
 }
 puts("CPU_WRITE_BLOCKED_WHILE_OLD_BUFFER_RETAINED");fflush(stdout);
 flip.fb_id=b[2].fb_id;
 if(ioctl(fd,DRM_IOCTL_MODE_PAGE_FLIP,&flip) || wait_flip_event(fd)) {fprintf(stderr,"CPU_WAIT_SECOND_FLIP_FAILED\n");goto out;}
 for(int i=0;i<500 && !atomic_load_explicit(&w.done,memory_order_acquire);i++) usleep(10000);
 if(!atomic_load_explicit(&w.done,memory_order_acquire) || pthread_join(thread,NULL) || w.status) {
  fprintf(stderr,"CPU_WAIT_NOT_RELEASED status=%d\n",w.status);goto out;
 }
 if(w.mapping[0]!=0x34 || check_display_fence(b[0].dmafd,1)) {fprintf(stderr,"CPU_WAIT_WRITE_OR_FENCE_FAILED\n");goto out;}
 puts("CPU_WRITE_RELEASED_AFTER_TWO_SUBSEQUENT_FRAMES");fflush(stdout);result=0;
out:
 /* The scanout driver retains active buffers; never tear them down here. */
 fflush(stdout);fflush(stderr);_exit(result);
}
