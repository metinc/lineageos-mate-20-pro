#!/usr/bin/env python3
"""Check LYA's actual DMA-BUF synchronization and error cleanup paths."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'work/android/external/minigbm/dumb_driver.c').read_text()
start = source.index('static int lya_bo_cpu_sync(')
end = source.index('\n}', source.index('static int lya_bo_flush(', start)) + 2
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <linux/dma-buf.h>
#define BO_MAP_READ 1
#define BO_MAP_WRITE 2
struct bo { int unused; };
struct vma { unsigned map_flags; };
struct mapping { struct vma *vma; };
static int export_result=7, mode, calls, closed; static unsigned long long last_flags;
static int drv_prime_bo_export(struct bo *b, int plane) { (void)b; assert(!plane); return export_result; }
static int fake_ioctl(int fd, unsigned long op, struct dma_buf_sync *arg) {
 assert(fd==7 && op==DMA_BUF_IOCTL_SYNC); calls++;last_flags=arg->flags;
 if(mode==1 && calls==1){errno=EINTR;return -1;}
 if(mode==2){errno=EIO;return -1;}
 return 0;
}
static int fake_close(int fd) {assert(fd==7);closed++;errno=EBADF;return 0;}
#define ioctl fake_ioctl
#define close fake_close
''' + source[start:end] + r'''
int main(void) {
 struct bo b={0};struct vma v={BO_MAP_WRITE};struct mapping m={&v};
 mode=1;assert(!lya_bo_invalidate(&b,&m) && calls==2 && closed==1);
 assert(last_flags==(DMA_BUF_SYNC_START|DMA_BUF_SYNC_WRITE));
 mode=0;v.map_flags=BO_MAP_READ;assert(!lya_bo_flush(&b,&m));
 assert(last_flags==(DMA_BUF_SYNC_END|DMA_BUF_SYNC_READ));
 v.map_flags=BO_MAP_READ|BO_MAP_WRITE;assert(!lya_bo_invalidate(&b,&m));
 assert(last_flags==(DMA_BUF_SYNC_START|DMA_BUF_SYNC_RW));
 mode=2;assert(lya_bo_invalidate(&b,&m)==-EIO);
 assert(closed==4);v.map_flags=0;assert(lya_bo_invalidate(&b,&m)==-EINVAL);
 export_result=-ENOSPC;v.map_flags=BO_MAP_WRITE;assert(lya_bo_flush(&b,&m)==-ENOSPC && closed==4);
 return 0;
}
'''
# Verify the error propagation is actually wired into both gralloc entry paths.
drv = (root / 'work/android/external/minigbm/drv.c').read_text()
gralloc = (root / 'work/android/external/minigbm/cros_gralloc/cros_gralloc_buffer.cc').read_text()
assert 'if (drv_bo_invalidate(bo, *map_data)) {' in drv
section = drv[drv.index('exact_match:'):drv.index('\nint drv_bo_unmap(', drv.index('exact_match:'))]
assert section.index('pthread_mutex_unlock(&drv->mappings_lock)') < section.index('drv_bo_invalidate(')
assert 'drv_bo_unmap(bo, failed);\n\t\treturn MAP_FAILED;' in drv
assert 'int ret = drv_bo_invalidate(bo_, lock_data_[0]);' in gralloc
assert 'int ret = drv_bo_flush_or_unmap(bo_, lock_data_[0]);\n\t\t\tlock_data_[0] = nullptr;\n\t\t\treturn ret;' in gralloc
with tempfile.TemporaryDirectory(prefix='lya-minigbm-sync-') as tmp:
    c = Path(tmp) / 'test.c'
    exe = Path(tmp) / 'test'
    c.write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(c), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print('LYA_MINIGBM_CPU_DMABUF_SYNC_HOST_PASSED')
