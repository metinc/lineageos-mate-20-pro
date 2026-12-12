#!/usr/bin/env python3
"""Check the native sync-file identity probe with modeled ioctl responses."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1];s=(root/'device/huawei/lya/ack/display/lya-gpu-scanout-test.c').read_text();start=s.index('static int check_exported_display_fence(');end=s.index('\nstatic int display_mode(',start)
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
typedef uint64_t __u64;
#define DMA_BUF_SYNC_WRITE 2
#define DMA_BUF_IOCTL_EXPORT_SYNC_FILE 1
#define SYNC_IOC_FILE_INFO 2
struct dma_buf_export_sync_file { unsigned flags; int fd; };
struct sync_fence_info { char obj_name[32],driver_name[32]; int status; unsigned flags; uint64_t timestamp_ns; };
struct sync_file_info { char name[32]; int status; unsigned flags,num_fences,pad; uint64_t sync_fence_info; };
static int mode,closed;
static int ioctl(int fd,int op,void *arg) {
 if(op==DMA_BUF_IOCTL_EXPORT_SYNC_FILE){assert(fd==7);struct dma_buf_export_sync_file *e=arg; assert(e->flags==2);if(mode==4)return -1;e->fd=9;return 0;}
 assert(fd==9 && op==SYNC_IOC_FILE_INFO);struct sync_file_info *i=arg;
 if(!i->sync_fence_info){i->num_fences=mode==3?65:1;return 0;}
 struct sync_fence_info *f=(void *)(uintptr_t)i->sync_fence_info;
 strcpy(f->driver_name,mode==1?"panfrost":"lya-dss");f->status=mode==2?1:0;return 0;
}
static int close(int fd){assert(fd==9);closed++;return 0;}
'''+s[start:end]+r'''
int main(void){for(mode=0;mode<5;mode++){int before=closed;int r=check_exported_display_fence(7);assert((mode==0)==(r==0));assert(closed-before==(mode==4?0:1));}}
'''
with tempfile.TemporaryDirectory(prefix='lya-sync-identity-') as d:
 p=Path(d)/'test.c';o=Path(d)/'test';p.write_text(code);subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p),'-o',str(o)],check=True);subprocess.run([str(o)],check=True)
print('EXPORTED_DISPLAY_FENCE_IDENTITY_CASES_PASS')
