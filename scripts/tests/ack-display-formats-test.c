/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define __user
#include "format-fourcc.h"
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint32_t __le32;
#define __iomem
#define GFP_KERNEL 0
#define DRM_FORMAT_MAX_PLANES 4
#define ARCH_KMALLOC_MINALIGN 64
#define round_up(x, a) (((x) + (a) - 1) & ~((a) - 1))
#define DIV_ROUND_UP(x, a) (((x) + (a) - 1) / (a))
#define GENMASK(h, l) ((~0ULL << (l)) & (~0ULL >> (63 - (h))))
#define cpu_to_le32(x) (x)
#define le32_to_cpup(p) (*(p))
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error Host fixture currently requires little endian
#endif
struct drm_rect { int x1, y1, x2, y2; };
static unsigned drm_rect_width(const struct drm_rect *r) { return r->x2-r->x1; }
static unsigned drm_rect_height(const struct drm_rect *r) { return r->y2-r->y1; }
struct drm_format_info { u32 format; unsigned cpp[4], num_planes; };
struct drm_framebuffer { const struct drm_format_info *format; unsigned pitches[4]; };
struct iosys_map { union { void *vaddr, *vaddr_iomem; }; bool is_iomem; };
struct drm_format_conv_state { void *mem; size_t size; };
static void *drm_format_conv_state_reserve(struct drm_format_conv_state *s, size_t n, int flags) {
    (void)flags;
    if(n>s->size) { s->mem=realloc(s->mem,n); assert(s->mem); s->size=n; }
    return s->mem;
}
static unsigned drm_format_info_bpp(const struct drm_format_info *f,unsigned i) { return f->cpp[i]*8; }
static void iosys_map_incr(struct iosys_map *m,size_t n) { m->vaddr=(char*)m->vaddr+n; }
static void iosys_map_memcpy_to(struct iosys_map *m,size_t n,const void *s,size_t len) { memcpy((char*)m->vaddr+n,s,len); }
static void memcpy_toio(void *d,const void *s,size_t n) { memcpy(d,s,n); }
static unsigned warnings;
#define drm_warn_once(...) (++warnings)
#define UNUSED_CONVERTER(name) \
static void name(struct iosys_map *d,const unsigned *p,const struct iosys_map *s, \
                const struct drm_framebuffer *f,const struct drm_rect *r, \
                struct drm_format_conv_state *c) { \
    (void)d;(void)p;(void)s;(void)f;(void)r;(void)c;abort(); \
}
static void drm_fb_swab(struct iosys_map *d,const unsigned *p,const struct iosys_map *s,
                       const struct drm_framebuffer *f,const struct drm_rect *r,bool cached,
                       struct drm_format_conv_state *c) {
    (void)d;(void)p;(void)s;(void)f;(void)r;(void)cached;(void)c;abort();
}
#include "actual-format-functions.h"

int main(void) {
    unsigned cases=0;
    const u32 formats[]={DRM_FORMAT_XRGB8888,DRM_FORMAT_ARGB8888,
                         DRM_FORMAT_XBGR8888,DRM_FORMAT_ABGR8888,DRM_FORMAT_RGB565};
    const u32 targets[]={DRM_FORMAT_ARGB8888,DRM_FORMAT_XRGB8888};
    const unsigned widths[]={1,2,7,33,65};
    for(unsigned fi=0;fi<5;fi++)for(unsigned ti=0;ti<2;ti++)
    for(unsigned io=0;io<2;io++)for(unsigned wi=0;wi<5;wi++)
    for(unsigned hi=1;hi<=3;hi+=2)for(unsigned pad=0;pad<2;pad++)
    for(unsigned origin=0;origin<=2;origin+=2) {
        unsigned w=widths[wi],h=hi,sp=(w+4)*4,dp=w*4+pad*16;
        uint8_t source[4096],dest[4096],expected[4096];
        for(unsigned i=0;i<sizeof(source);i++)source[i]=(i*37+i/13)&255;
        memset(dest,0xa5,sizeof(dest));memcpy(expected,dest,sizeof(dest));
        struct drm_format_info fmt={.format=formats[fi],.cpp={4},.num_planes=1};
        struct drm_framebuffer fb={.format=&fmt,.pitches={sp}};
        struct drm_rect clip={origin,1,origin+(int)w,1+(int)h};
        struct iosys_map src={.vaddr=source},dst={.vaddr=dest+32,.is_iomem=io};
        struct drm_format_conv_state state={0};
        bool supported=fi!=4 && !(fi==1 && ti==1);
        if(supported)for(unsigned y=0;y<h;y++)for(unsigned x=0;x<w;x++) {
            const uint8_t *s=source+(y+1)*sp+(x+origin)*4;
            uint8_t *d=expected+32+y*dp+x*4;
            if(fi>=2) { d[0]=s[2];d[1]=s[1];d[2]=s[0];d[3]=255; }
            else { memcpy(d,s,4);if(fi==0 && ti==0)d[3]=255; }
        }
        int ret=drm_fb_blit(&dst,pad ? &dp : NULL,targets[ti],&src,&fb,&clip,&state);
        assert(ret==(supported ? 0 : -EINVAL));
        assert(!memcmp(dest,expected,sizeof(dest)));
        free(state.mem);cases++;
    }
    assert(warnings>0);
    printf("ACK_ANDROID_RGB_REAL_BLITTER_CASES=%u\n",cases);
    return 0;
}
