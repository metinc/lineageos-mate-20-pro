#!/usr/bin/env python3
"""Check the real recycle test's sync-file decisions with modeled syscalls."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'device/huawei/lya/ack/display/lya-gpu-scanout-test.c').read_text()
start = source.index('static int check_display_fence(')
end = source.index('\n/* Identify an unsignaled display fence', start)
code = r'''
#include <assert.h>
#define DMA_BUF_SYNC_WRITE 2
#define DMA_BUF_IOCTL_EXPORT_SYNC_FILE 10
#define SYNC_IOC_FILE_INFO 11
#define POLLIN 1
struct dma_buf_export_sync_file {unsigned flags;int fd;};
struct sync_file_info {int status;};
struct pollfd {int fd;short events,revents;};
static int scenario,closed,timeout_seen;
static int ioctl(int fd,int request,void *arg) {
 if(request==DMA_BUF_IOCTL_EXPORT_SYNC_FILE) {
  struct dma_buf_export_sync_file *p=arg;assert(fd==7 && p->flags==DMA_BUF_SYNC_WRITE && p->fd==-1);
  if(scenario==4)return -1;
  p->fd=9;return 0;
 }
 assert(request==SYNC_IOC_FILE_INFO && fd==9);
 if(scenario==5)return -1;
 ((struct sync_file_info *)arg)->status=scenario==3?-5:1;return 0;
}
static int poll(struct pollfd *p,int n,int timeout) {
 assert(n==1 && p->fd==9 && p->events==POLLIN);timeout_seen=timeout;
 if(scenario==1)return 0;
 p->revents=scenario==6?2:POLLIN;return 1;
}
static int close(int fd) {assert(fd==9);closed++;return 0;}
''' + source[start:end] + r'''
int main(void) {
 scenario=0;assert(!check_display_fence(7,1) && timeout_seen==5000 && closed==1);
 scenario=1;assert(!check_display_fence(7,0) && timeout_seen==0 && closed==2);
 assert(check_display_fence(7,1)<0 && closed==3);
 scenario=0;assert(check_display_fence(7,0)<0 && closed==4);
 scenario=3;assert(check_display_fence(7,1)<0 && closed==5);
 scenario=4;assert(check_display_fence(7,1)<0 && closed==5);
 scenario=5;assert(check_display_fence(7,1)<0 && closed==6);
 scenario=6;assert(check_display_fence(7,1)<0 && closed==7);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-recycle-sync-') as tmp:
    source_path = Path(tmp) / 'test.c'
    binary = Path(tmp) / 'test'
    source_path.write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(source_path), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('GPU recycle sync-file: busy, ready, error, timeout and cleanup passed')
