#!/usr/bin/env python3
"""Check actual native probe helpers across ACK 6.18 fence-name detachment."""
from pathlib import Path
import subprocess
import tempfile
ROOT = Path(__file__).resolve().parents[1]
src = (ROOT / 'device/huawei/lya/ack/display/lya-gpu-scanout-test.c').read_text()
helpers = src[src.index('static int pending_file_driver('):src.index('/* A short independent GPU render')]
code = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <linux/sync_file.h>
static int phase;
static int model_ioctl(int fd,unsigned long req,void *arg) {
 assert(fd==17 && req==SYNC_IOC_FILE_INFO);
 struct sync_file_info *info=arg;
 int status=phase==2?-EIO:phase==0||phase==3?0:1;
 if(info->num_fences) {
  struct sync_fence_info *leaf=(void *)(uintptr_t)info->sync_fence_info;
  memset(leaf,0,sizeof(*leaf));leaf->status=status;
  strcpy(leaf->driver_name,status?"detached-driver":phase==3?"drm_sched":"lya-dss");
  leaf->timestamp_ns=status?phase==4?200:100:0;
 }
 info->status=status;info->num_fences=1;return 0;
}
#define ioctl model_ioctl
''' + helpers + r'''
int main(void) {
 __u64 timestamp=0;
 assert(!pending_file_driver(17,"lya-dss"));
 assert(completed_fence_time(17,NULL,&timestamp)==-1);
 phase=1;
 assert(pending_file_driver(17,"lya-dss")==-1);
 assert(!completed_fence_time(17,NULL,&timestamp) && timestamp==100);
 /* Completed names are deliberately no longer an origin check. */
 assert(completed_fence_time(17,"lya-dss",&timestamp)==-1);
 phase=2;assert(completed_fence_time(17,NULL,&timestamp)==-1);
 phase=3;assert(!pending_file_driver(17,NULL));
 phase=4;assert(!completed_fence_time(17,NULL,&timestamp) && timestamp==200);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-fence-origin-') as td:
    p = Path(td); (p/'test.c').write_text(code)
    subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True,capture_output=True)
print('ACK_GPU_FENCE_IDENTITY_HOST_PASS')
