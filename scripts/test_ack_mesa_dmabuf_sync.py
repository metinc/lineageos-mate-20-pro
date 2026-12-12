#!/usr/bin/env python3
"""Exercise the actual candidate's DMA-BUF synchronization flag policy."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / 'work/ack-mesa-host/mesa-source/src/gallium/drivers/panfrost/pan_resource.c').read_text()
begin = src.index('static bool\npanfrost_imported_cpu_sync(')
end = src.index('\nstatic void *\npanfrost_ptr_map(', begin)
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <linux/dma-buf.h>
#define PIPE_MAP_READ (1U << 0)
#define PIPE_MAP_WRITE (1U << 1)
struct panfrost_resource {int imported_dma_buf_fd; bool has_imported_dma_buf;};
static int calls, fail; static uint64_t seen; static int seen_fd;
static int drmIoctl(int fd,unsigned long request,void *ptr) {
 assert(request == DMA_BUF_IOCTL_SYNC);calls++;seen_fd=fd;seen=((struct dma_buf_sync *)ptr)->flags;return fail;
}
#define mesa_loge(...) ((void)0)
''' + src[begin:end] + r'''
int main(void) {
 struct panfrost_resource r={.imported_dma_buf_fd=42};
 assert(panfrost_imported_cpu_sync(&r,PIPE_MAP_READ,true) && !calls);
 r.has_imported_dma_buf=true;
 assert(panfrost_imported_cpu_sync(&r,0,true) && !calls);
 assert(panfrost_imported_cpu_sync(&r,PIPE_MAP_READ,true) && calls==1 && seen_fd==42 && seen==(DMA_BUF_SYNC_START|DMA_BUF_SYNC_READ));
 assert(panfrost_imported_cpu_sync(&r,PIPE_MAP_READ,false) && seen==(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ));
 assert(panfrost_imported_cpu_sync(&r,PIPE_MAP_WRITE,true) && seen==(DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE));
 assert(panfrost_imported_cpu_sync(&r,PIPE_MAP_READ|PIPE_MAP_WRITE,false) && seen==(DMA_BUF_SYNC_END|DMA_BUF_SYNC_RW));
 fail=1;assert(!panfrost_imported_cpu_sync(&r,PIPE_MAP_READ,true));
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-mesa-sync-') as tmp:
    p = Path(tmp)
    (p / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
print('PANFROST_IMPORTED_DMABUF_SYNC_FLAGS_PASSED')
