#!/usr/bin/env python3
"""Exercise the actual LYA gralloc lock/unlock and mapping release branches."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
gral = (root/'work/android/external/minigbm/cros_gralloc/cros_gralloc_buffer.cc').read_text()
drv = (root/'work/android/external/minigbm/drv.c').read_text()
lock = gral[gral.index('int32_t cros_gralloc_buffer::lock('):gral.index('int32_t cros_gralloc_buffer::resource_info(')]
release = drv[drv.index('int drv_bo_flush_or_unmap('):drv.index('uint32_t drv_bo_get_width(')]
code = r'''
#include <cassert>
#include <cerrno>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <sys/mman.h>
#define DRV_MAX_PLANES 4
#define BO_MAP_READ 1
#define BO_MAP_WRITE 2
#define BO_USE_PROTECTED 1
#define ALOGE(...) ((void)0)
struct rectangle { int x,y,width,height; }; struct vma { unsigned map_flags; void *addr; int refcount; };
struct mapping { struct vma *vma; int refcount; }; struct meta { int use_flags; };
struct backend { int (*bo_flush)(struct bo *,struct mapping *); };
struct driver { struct backend *backend; }; struct bo { driver *drv; struct meta meta; };
struct handle { unsigned num_planes=1; }; static unsigned char memory[16];
static int starts,ends,unmaps,fail_end; static vma vm; static mapping map;
bool drv_bo_is_lya(bo *) {return true;}
void *drv_bo_map(bo *,const rectangle *,uint32_t flags,mapping **out,int) { vm={flags,memory,1};map={&vm,1};*out=&map;starts++;return memory; }
int drv_bo_invalidate(bo *,mapping *) {starts++;return 0;}
int drv_bo_flush(bo *,mapping *) {ends++;return fail_end ? -EIO : 0;}
int drv_bo_unmap(bo *,mapping *m) {assert(m->refcount==1);unmaps++;return 0;}
unsigned drv_bo_get_width(bo *) {return 4;} unsigned drv_bo_get_height(bo *) {return 4;}
unsigned drv_bo_get_plane_offset(bo *,unsigned) {return 0;}
int drv_bo_flush_or_unmap(bo *,mapping *);
class cros_gralloc_buffer {public: std::mutex cpu_mutex_; bo *bo_;handle *hnd_;int lockcount_=0;mapping *lock_data_[4]={};
 int32_t lock(const rectangle *,uint32_t,uint8_t **); int32_t unlock();};
''' + release + lock + r'''
int main() {
 backend b{};driver d{&b};bo x{&d,{0}};handle h; cros_gralloc_buffer c;c.bo_=&x;c.hnd_=&h;
 rectangle r{0,0,4,4};uint8_t *p[4];
 assert(!c.lock(&r,BO_MAP_READ,p));assert(!c.lock(&r,BO_MAP_READ,p));
 assert(starts==1);assert(c.lock(&r,BO_MAP_WRITE,p)==-EBUSY);
 assert(!c.unlock() && !ends && !unmaps);assert(!c.unlock() && ends==1 && unmaps==1);
 assert(!c.lock(&r,BO_MAP_WRITE,p));assert(c.lock(&r,BO_MAP_READ,p)==-EBUSY);
 fail_end=1;assert(c.unlock()==-EIO && ends==2 && unmaps==2);
}
'''
with tempfile.TemporaryDirectory(prefix='lya-cpu-life-') as tmp:
    src=Path(tmp)/'test.cc'; exe=Path(tmp)/'test'; src.write_text(code)
    subprocess.run(['c++','-std=c++17','-Wall','-Wextra','-Werror',str(src),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)
print('LYA_CPU_ACCESS_LIFETIME_HOST_PASSED')
