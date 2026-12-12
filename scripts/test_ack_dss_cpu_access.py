#!/usr/bin/env python3
"""Exercise direct-versus-shadow framebuffer CPU-access dispatch."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'device/huawei/lya/ack/display/lya-dss-kms-direct.inc').read_text()
start = source.index('static int lya_begin_fb_access(')
end = source.index('\nstatic void __iomem *lya_direct_bank(', start)
code = r'''
#include <assert.h>
#include <errno.h>
struct drm_device { int unused; };
struct drm_plane { struct drm_device *dev; };
struct drm_plane_state { int unused; };
struct lya_boot_display { void *direct; };
static struct lya_boot_display lya;
static int begins, ends, begin_result;
static struct lya_boot_display *to_lya(struct drm_device *dev) { (void)dev; return &lya; }
static int drm_gem_begin_shadow_fb_access(struct drm_plane *p, struct drm_plane_state *s)
{ (void)p; (void)s; begins++; return begin_result; }
static void drm_gem_end_shadow_fb_access(struct drm_plane *p, struct drm_plane_state *s)
{ (void)p; (void)s; ends++; }
''' + source[start:end] + r'''
int main(void)
{
 struct drm_device dev = {0}; struct drm_plane p = {&dev}; struct drm_plane_state s = {0};
 assert(!lya_begin_fb_access(&p, &s) && begins == 1);
 lya_end_fb_access(&p, &s); assert(ends == 1);
 begin_result = -ENOMEM; assert(lya_begin_fb_access(&p, &s) == -ENOMEM && begins == 2);
 lya.direct = &lya;
 assert(!lya_begin_fb_access(&p, &s) && begins == 2);
 lya_end_fb_access(&p, &s); assert(ends == 1);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-fb-access-') as temp:
    src, binary = Path(temp) / 'test.c', Path(temp) / 'test'
    src.write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', str(src), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('DSS CPU access: direct path skips shadow mapping; fallback and errors preserved')
