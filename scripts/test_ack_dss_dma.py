#!/usr/bin/env python3
"""Exercise the real experimental DMA allocator guards against DRM stubs."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <stdlib.h>
typedef uint64_t u64;
#define U32_MAX UINT32_MAX
#define ALIGN(n,a) (((n)+(a)-1)&~((u64)(a)-1))
#define check_mul_overflow(a,b,p) __builtin_mul_overflow(a,b,p)
#define check_add_overflow(a,b,p) __builtin_add_overflow(a,b,p)
#define DMA_BIT_MASK(n) ((1ULL << (n))-1)
#define DRIVER_ATOMIC 1
#define DRIVER_GEM 2
#define DRIVER_MODESET 4
#define min_t(type,a,b) ((type)(a)<(type)(b)?(type)(a):(type)(b))
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x)>=(uintptr_t)-4095)
#define LYA_DISPLAY_WIDTH 1440U
#define LYA_DISPLAY_HEIGHT 3120U
#define DRM_FORMAT_MOD_LINEAR 0
#define DRM_MODE_ROTATE_0 1
#define DRM_FORMAT_XRGB8888 1
#define DRM_FORMAT_ARGB8888 2
#define DRM_FORMAT_XBGR8888 3
#define DRM_FORMAT_ABGR8888 4
struct drm_file {};
struct device;
struct drm_device {struct device *dev;};
struct lya_boot_display {bool direct_dma_import;};
static struct lya_boot_display lya;
static struct lya_boot_display *to_lya(struct drm_device *d) {(void)d;return &lya;}
struct drm_gem_object {u64 size;};
struct drm_gem_dma_object {struct drm_gem_object base;u64 dma_addr;};
#define to_drm_gem_dma_obj(p) ((struct drm_gem_dma_object *)(p))
struct drm_format_info {unsigned num_planes,format;};
struct drm_framebuffer {const struct drm_format_info *format;u64 modifier;unsigned width,height,pitches[1],offsets[1];struct drm_gem_object *obj;};
struct drm_plane_state {bool visible;struct drm_framebuffer *fb;unsigned src_x,src_y,src_w,src_h;int crtc_x,crtc_y;unsigned crtc_w,crtc_h,rotation;};
struct drm_plane {struct drm_device *dev;};
struct drm_atomic_state {struct drm_plane_state *plane;};
static struct drm_plane_state *drm_atomic_get_new_plane_state(struct drm_atomic_state *s,struct drm_plane *p) {(void)p;return s->plane;}
static struct drm_gem_object *drm_gem_fb_get_obj(struct drm_framebuffer *f,int i) {(void)i;return f->obj;}
struct dma_buf {u64 size;};
struct dma_buf_attachment {struct dma_buf *dmabuf;};
struct scatterlist {u64 phys,dma;unsigned length,dma_length;bool page;};
struct sg_table {struct scatterlist *sgl;unsigned orig_nents,nents;};
#define for_each_sg(list,sg,count,i) for((i)=0; (i)<(count) && (((sg)=&(list)[i]),1); (i)++)
#define sg_page(sg) ((sg)->page)
#define sg_phys(sg) ((sg)->phys)
#define sg_dma_address(sg) ((sg)->dma)
#define sg_dma_len(sg) ((sg)->dma_length)
struct drm_mode_create_dumb {uint32_t width,height,bpp,pitch; uint64_t size;uint32_t handle;};
struct node {int enabled;};
struct device {struct node *of_node; int domain,mask_result;};
struct drm_driver {int (*dumb_create)(struct drm_file*,struct drm_device*,struct drm_mode_create_dumb*); struct drm_gem_object *(*gem_prime_import_sg_table)(struct drm_device*,struct dma_buf_attachment*,struct sg_table*); const char *name,*desc; int major,minor,driver_features; const void *fops;};
static int created,imported,imported_direct,puts_count,handles,freed,fail;static struct drm_gem_object object;
static struct drm_gem_dma_object dma_obj;
static struct scatterlist local_sg;
static struct drm_gem_dma_object *drm_gem_dma_create(struct drm_device *d,u64 size) {
 (void)d;created++;if(fail==1)return ERR_PTR(-ENOMEM);
 dma_obj.base.size=ALIGN(size,4096);dma_obj.dma_addr=0x100000;
 local_sg=(struct scatterlist){0x100000,0,dma_obj.base.size,0,true};return &dma_obj;
}
static struct sg_table *drm_gem_dma_get_sg_table(struct drm_gem_dma_object *o) {
 (void)o;if(fail==2)return ERR_PTR(-ENOMEM);struct sg_table *t=malloc(sizeof(*t));assert(t);
 *t=(struct sg_table){&local_sg,1,1};if(fail==3)local_sg.phys+=4096;return t;
}
static void sg_free_table(struct sg_table *t) {(void)t;freed++;}
static void kfree(void *p) {free(p);}
static int drm_gem_handle_create(struct drm_file *f,struct drm_gem_object *o,uint32_t *h) {
 (void)f;(void)o;if(fail==4)return -ENOMEM;handles++;*h=42;return 0;
}
static void drm_gem_object_put(struct drm_gem_object *o) {(void)o;puts_count++;}
static struct drm_gem_object *drm_gem_dma_prime_import_sg_table_vmap(struct drm_device *d,struct dma_buf_attachment *a,struct sg_table *s) {(void)d;(void)a;(void)s;imported++;return fail==5?ERR_PTR(-EOPNOTSUPP):&object;}
static struct drm_gem_object *drm_gem_dma_prime_import_sg_table(struct drm_device *d,struct dma_buf_attachment *a,struct sg_table *s) {(void)d;(void)a;(void)s;imported_direct++;return &object;}
static int lya_drm_fops;
static const struct drm_driver lya_drm_driver = {.name="original"};
static bool of_property_read_bool(struct node *n,const char *p) { assert(!strcmp(p,"huawei,experimental-cma-buffers")); return n->enabled; }
static void *iommu_get_domain_for_dev(struct device *d) {return d->domain ? d : NULL;}
static int dma_set_mask_and_coherent(struct device *d, u64 mask) {assert(mask==0xffffffffULL);return d->mask_result;}
#include "lya-dss-dma.inc"
int main(void) {
 struct node n={0}; struct device dev={&n,0,0}; struct drm_mode_create_dumb a={1440,3120,32,0,0,0};
 assert(!lya_dma_prepare(&dev)); assert(lya_choose_drm_driver(&dev)==&lya_drm_driver);
 n.enabled=1; dev.domain=1; assert(lya_dma_prepare(&dev)==-EINVAL);
 dev.domain=0; dev.mask_result=-EIO; assert(lya_dma_prepare(&dev)==-EIO);
 dev.mask_result=0; assert(!lya_dma_prepare(&dev)); assert(lya_choose_drm_driver(&dev)==&lya_cma_drm_driver);
 assert(!lya_dma_dumb_create(NULL,NULL,&a)); assert(a.pitch==5760 && a.size==17971200 && created==1 && a.handle==42 && puts_count==1 && freed==1);
 a=(struct drm_mode_create_dumb){1,2,8,0,0,0}; assert(!lya_dma_dumb_create(NULL,NULL,&a)); assert(a.pitch==16 && a.size==32);
 for(fail=1;fail<=4;fail++) {
  int old_handles=handles,old_puts=puts_count,old_freed=freed;
  assert(lya_dma_dumb_create(NULL,NULL,&a)==(fail==3?-EINVAL:-ENOMEM));
  assert(handles==old_handles && puts_count==old_puts+(fail!=1) && freed==old_freed+(fail>=3));
 }
 fail=0;
 a.width=0; assert(lya_dma_dumb_create(NULL,NULL,&a)==-EINVAL);
 a.width=1; a.bpp=15; assert(lya_dma_dumb_create(NULL,NULL,&a)==-EINVAL);
 a.width=UINT32_MAX; a.bpp=32; assert(lya_dma_dumb_create(NULL,NULL,&a)==-EOVERFLOW);
 a.width=65536;a.height=65536;a.bpp=32;assert(lya_dma_dumb_create(NULL,NULL,&a)==-ERANGE);
 struct scatterlist sg[2]={{0x100000,0x100000,4096,4096,true},{0x101000,0x101000,4096,4096,true}};
 struct sg_table table={sg,2,2};struct dma_buf buf={8192};struct dma_buf_attachment attach={&buf};
 assert(!lya_dma_validate_sgt(&table,8192));
 assert(lya_dma_prime_import_sg_table(NULL,&attach,&table)==&object && imported==1);
 fail=5;assert(PTR_ERR(lya_dma_prime_import_sg_table(NULL,&attach,&table))==-EOPNOTSUPP && imported==2);
 lya.direct_dma_import=true;
 assert(lya_dma_prime_import_sg_table(NULL,&attach,&table)==&object && imported_direct==1 && imported==2);fail=0;
 table.nents=1;sg[0].dma_length=8192;sg[1].dma_length=0;
 assert(!lya_dma_validate_sgt(&table,8192));
 sg[1].phys+=4096;assert(lya_dma_validate_sgt(&table,8192)==-EINVAL);sg[1].phys-=4096;
 table.nents=2;sg[0].dma_length=4096;sg[1].dma_length=4096;
 sg[1].phys+=4096;assert(PTR_ERR(lya_dma_prime_import_sg_table(NULL,&attach,&table))==-EINVAL && imported==2 && imported_direct==1);sg[1].phys-=4096;
 sg[1].dma+=4096;assert(lya_dma_validate_sgt(&table,8192)==-EINVAL);sg[1].dma-=4096;
 sg[0].dma+=4096;assert(lya_dma_validate_sgt(&table,8192)==-EINVAL);sg[0].dma-=4096;
 sg[1].page=false;assert(lya_dma_validate_sgt(&table,8192)==-EINVAL);sg[1].page=true;
 assert(lya_dma_validate_sgt(&table,8193)==-EINVAL);
 sg[0].phys=0xfffff000ULL;assert(lya_dma_validate_sgt(&table,8192)==-ERANGE);sg[0].phys=0x100000;
 assert(!lya_dma_validate_sgt(&table,4097));
 struct drm_device drm={&dev};struct drm_plane plane={&drm};
 struct drm_format_info format={1,DRM_FORMAT_ABGR8888};
 struct drm_gem_dma_object scanout={{(u64)LYA_SCAN_WIDTH*4*LYA_SCAN_HEIGHT},0x100000};
 struct drm_framebuffer fb={&format,0,LYA_SCAN_WIDTH,LYA_SCAN_HEIGHT,{LYA_SCAN_WIDTH*4},{0},&scanout.base};
 struct drm_plane_state ps={.visible=true,.fb=&fb,.src_w=LYA_SCAN_WIDTH<<16,.src_h=LYA_SCAN_HEIGHT<<16,
  .crtc_w=LYA_SCAN_WIDTH,.crtc_h=LYA_SCAN_HEIGHT,.rotation=DRM_MODE_ROTATE_0};
 struct drm_atomic_state as={&ps};assert(!lya_dma_validate_plane(&plane,&as));
 fb.height=72;assert(lya_dma_validate_plane(&plane,&as)==-EINVAL);fb.height=LYA_SCAN_HEIGHT;
 fb.width=1920;assert(lya_dma_validate_plane(&plane,&as)==-EINVAL);fb.width=LYA_SCAN_WIDTH;
 ps.crtc_x=1;assert(lya_dma_validate_plane(&plane,&as)==-EINVAL);ps.crtc_x=0;
 fb.pitches[0]=LYA_SCAN_WIDTH*4+1;assert(lya_dma_validate_plane(&plane,&as)==-EINVAL);fb.pitches[0]=LYA_SCAN_WIDTH*4;
 fb.offsets[0]=16;assert(lya_dma_validate_plane(&plane,&as)==-ERANGE);fb.offsets[0]=0;
 scanout.dma_addr=0xfff00000ULL;assert(lya_dma_validate_plane(&plane,&as)==-ERANGE);scanout.dma_addr=0x100000;
 format.format=99;assert(lya_dma_validate_plane(&plane,&as)==-EINVAL);format.format=DRM_FORMAT_ABGR8888;
 fb.modifier=1;assert(lya_dma_validate_plane(&plane,&as)==-EINVAL);fb.modifier=0;
 ps.visible=false;assert(!lya_dma_validate_plane(&plane,&as));
 n.enabled=0;assert(!lya_dma_validate_plane(&plane,&as));
 puts("DSS CMA allocator/import: DMA identity, physical contiguity, range and overflow passed");
}
'''
with tempfile.TemporaryDirectory(prefix='lya-dss-dma-') as tmp:
 p=Path(tmp); (p/'test.c').write_text(code)
 for fhd in (0, 1):
  subprocess.run(['cc',f'-DLYA_BOE_FHD_SCANOUT={fhd}','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(root/'device/huawei/lya/ack/display'),str(p/'test.c'),'-o',str(p/'test')],check=True)
  subprocess.run([str(p/'test')],check=True)
