#!/usr/bin/env python3
"""Test the diagnostic's actual DRM event parser against modeled reads."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/display/lya-gpu-scanout-test.c').read_text()
start=src.index('static int wait_flip_event(');end=src.index('\nint main(',start)
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <sys/types.h>
#include <poll.h>
#include <drm/drm.h>
#define FLIP_COOKIE 0x4c5941464c495031ULL
static struct drm_event_vblank sample;static int scenario;
static int fake_poll(struct pollfd *p,nfds_t n,int timeout) {
 assert(n==1 && timeout==5000);if(scenario==1)return 0;p->revents=POLLIN;return 1;
}
static ssize_t fake_read(int fd,void *buf,size_t len) {
 (void)fd;assert(len>=sizeof(sample));memcpy(buf,&sample,sizeof(sample));
 return scenario==2?(ssize_t)sizeof(struct drm_event):(ssize_t)sizeof(sample);
}
#define poll fake_poll
#define read fake_read
''' + src[start:end] + r'''
int main(void) {
 sample.base.type=DRM_EVENT_FLIP_COMPLETE;sample.base.length=sizeof(sample);
 sample.user_data=FLIP_COOKIE;sample.sequence=7;
 assert(!wait_flip_event(4));
 scenario=1;assert(wait_flip_event(4)==-1);
 scenario=2;assert(wait_flip_event(4)==-1);
 scenario=0;sample.user_data=0;assert(wait_flip_event(4)==-1);
 sample.user_data=FLIP_COOKIE;sample.base.length=7;assert(wait_flip_event(4)==-1);
 sample.base.length=sizeof(sample)+1;assert(wait_flip_event(4)==-1);
 sample.base.length=sizeof(sample);sample.base.type=0;assert(wait_flip_event(4)==-1);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-scanout-event-') as tmp:
    p=Path(tmp);(p/'test.c').write_text(code)
    subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
    subprocess.run([str(p/'test')],check=True)
print('GPU KMS diagnostic: flip event, timeout, wrong cookie and malformed input passed')
