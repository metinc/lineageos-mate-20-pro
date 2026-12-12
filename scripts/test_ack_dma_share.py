#!/usr/bin/env python3
"""Exercise the actual DRM PRIME import diagnostic with mocked syscalls."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
code=r'''
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define LYA_DMA_SHARE_TEST
#include "lya-dma-share-test.c"
static int failure, closes, destroys, gpu_closes, exports, imports, created;
long lya_share_syscall(long nr,long a,long b,long c,long d,long e,long f) {
 (void)d;(void)e;(void)f;
 if (nr==__NR_write) return c;
 if (nr==__NR_openat) {
  const char *s=(const char *)b;
  if (!strcmp(s,"/dev/dri/card0")) return 10;
  if (!strcmp(s,"/dev/dri/card2")) return 11;
  if (!strcmp(s,"/dev/dri/renderD128")) return 12;
  if (!strcmp(s,"/dev/dri/renderD130") && failure!=1) return 13;
  return -2;
 }
 if (nr==__NR_close) {closes++; return 0;}
 if (nr!=__NR_ioctl) return -1;
 if (b==DRM_IOCTL_VERSION) {
  struct drm_version *v=(void *)c;
  const char *name = a==11 ? "lya-boot-display" : a==13 ? "panfrost" : "other";
  strcpy(v->name,name); return 0;
 }
 if (b==DRM_IOCTL_MODE_CREATE_DUMB) {
  struct drm_mode_create_dumb *bo=(void *)c; assert(a==11);created++;
  if (failure==2) return -1;
  bo->handle=5; bo->pitch=failure==3 ? 1023 : 1024; bo->size=262144; return 0;
 }
 if (b==DRM_IOCTL_PRIME_HANDLE_TO_FD) {
  struct drm_prime_handle *h=(void *)c; assert(a==11 && h->handle==5); exports++;
  if (failure==4) return -1; h->fd=42; return 0;
 }
 if (b==DRM_IOCTL_PRIME_FD_TO_HANDLE) {
  struct drm_prime_handle *h=(void *)c; assert(a==13 && h->fd==42); imports++;
  if (failure==5) return -1; h->handle=9; return 0;
 }
 if (b==DRM_IOCTL_GEM_CLOSE) {struct drm_gem_close *h=(void *)c;assert(a==13 && h->handle==9);gpu_closes++;return 0;}
 if (b==DRM_IOCTL_MODE_DESTROY_DUMB) {struct drm_mode_destroy_dumb *h=(void *)c;assert(a==11 && h->handle==5);destroys++;return 0;}
 return -1;
}
int main(void) {
 char *argv[]={"lya-dma-share-test","--run"}; unsigned long stack[]={2,(unsigned long)argv[0],(unsigned long)argv[1]};
 for (failure=0;failure<=5;failure++) {
  closes=destroys=gpu_closes=exports=imports=created=0;
  assert(lya_share_main(stack)==(failure?1:0));
  assert(created==(failure==1?0:1));
  assert(destroys==((failure==0 || failure>=3)?1:0));
  assert(gpu_closes==(failure==0));
  assert(imports==((failure==0 || failure==5)?1:0));
  assert(closes==(failure==1?3:((failure==0 || failure==5)?5:4)));
 }
 stack[0]=1; assert(lya_share_main(stack)==64);
 puts("DMA-BUF share: driver discovery, PRIME export/import and failure cleanup passed");
}
'''
with tempfile.TemporaryDirectory(prefix='lya-prime-test-') as tmp:
 p=Path(tmp); (p/'test.c').write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-misleading-indentation',
                 '-I'+str(root/'device/huawei/lya/ack/display'),
                 '-I'+str(root/'work/kernel-ack-6.18/display-port/uapi/include'),str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
