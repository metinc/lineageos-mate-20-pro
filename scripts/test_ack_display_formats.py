#!/usr/bin/env python3
"""Run the actual patched DRM blitter and upstream conversion bodies on a host.

Only allocation, I/O maps and kernel type wrappers are modeled. This does not
verify ARM64 code generation, the allocator HAL, panel scanout or Android UI.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
from ack_display_formats import prepare
from test_ack_boot_display import function

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
SOURCE=BASE/'display-kernel/drivers/gpu/drm'
OUT=BASE/'display-formats'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    driver=ROOT/'device/huawei/lya/ack/display/lya-boot-display.c'
    original=SOURCE/'drm_format_helper.c'
    patched_driver,patched=prepare(driver.read_bytes(),original.read_bytes())
    (OUT/'lya-boot-display.c').write_bytes(patched_driver)
    (OUT/'drm_format_helper.c').write_bytes(patched)
    internal=SOURCE/'drm_format_internal.h'
    pixels=internal.read_text();core=patched.decode()
    fourcc=BASE/'display-kernel/include/uapi/drm/drm_fourcc.h'
    (OUT/'format-fourcc.h').write_bytes(fourcc.read_bytes())
    drm_headers=[fourcc.parent/name for name in ['drm.h','drm_mode.h']]
    for p in drm_headers:
        (OUT/p.name).write_bytes(p.read_bytes())
    bodies=[function(pixels,'static inline u32 '+n+'(') for n in [
        'drm_pixel_xrgb8888_to_argb8888','drm_pixel_xrgb8888_to_xbgr8888',
        'drm_pixel_xrgb8888_to_abgr8888']]
    signatures=['static unsigned int clip_offset(', 'static int __drm_fb_xfrm(',
                'static int __drm_fb_xfrm_toio(', 'static int drm_fb_xfrm(',
                'static __always_inline void drm_fb_xfrm_line_32to32(',
                'void drm_fb_memcpy(',
                'static void drm_fb_xrgb8888_to_argb8888_line(',
                'void drm_fb_xrgb8888_to_argb8888(',
                'static void drm_fb_xrgb8888_to_abgr8888_line(',
                'void drm_fb_xrgb8888_to_abgr8888(', 'int drm_fb_blit(']
    bodies += [function(core,n) for n in signatures]
    blit=bodies[-1]
    actual={'drm_fb_blit','drm_fb_memcpy','drm_fb_swab',
            'drm_fb_xrgb8888_to_argb8888','drm_fb_xrgb8888_to_abgr8888'}
    stubs='\n'.join('UNUSED_CONVERTER('+n+')' for n in sorted(
        set(re.findall(r'\b(drm_fb_\w+)\(',blit))-actual))
    header=stubs+'\n'+'\n\n'.join(bodies)+'\n'
    path=OUT/'actual-format-functions.h';path.write_text(header)
    test=ROOT/'scripts/tests/ack-display-formats-test.c'
    command=['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
             '-fsanitize=address,undefined','-fno-pie','-no-pie',
             '-I',str(OUT),str(test),'-o',str(OUT/'test')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(OUT/'test')],capture_output=True,text=True)
    (OUT/'host.log').write_text(result.stdout+result.stderr)
    assert result.returncode==0,(result.stdout,result.stderr)
    assert 'ACK_ANDROID_RGB_REAL_BLITTER_CASES=800' in result.stdout
    mutations={
        'missing_rb_exchange':header.replace('drm_pixel_xrgb8888_to_xbgr8888(pix);','pix;'),
        'missing_abgr_dispatch':header.replace('fb_format == DRM_FORMAT_ABGR8888) &&',
                                              'fb_format == DRM_FORMAT_RGB565) &&'),
        'missing_source_clip_offset':header.replace(
            'vaddr += clip_offset(clip, fb->pitches[0], fb->format->cpp[0]);','vaddr += 0;'),
    }
    rejected=[]
    for name,mutated in mutations.items():
        assert mutated!=header,name
        path.write_text(mutated)
        subprocess.run(command,check=True)
        p=subprocess.run([str(OUT/'test')],capture_output=True,text=True)
        (OUT/(name+'.log')).write_text(p.stdout+p.stderr)
        assert p.returncode!=0,name
        rejected.append(name)
    path.write_text(header)
    subprocess.run(command,check=True)
    inputs=[Path(__file__),ROOT/'scripts/ack_display_formats.py',
            ROOT/'scripts/test_ack_boot_display.py',test,driver,original,internal,fourcc,*drm_headers]
    report=dict(status='actual_drm_blitter_android_rgb_sanitized_tests_passed',
                cases=800,mutations_rejected=rejected,hardware_tested=False,
                patched_driver_sha256=sha(OUT/'lya-boot-display.c'),
                patched_core_sha256=sha(OUT/'drm_format_helper.c'),
                result=result.stdout.strip(),inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                limitations=['Kernel allocations and I/O-memory wrappers are host fixtures.',
                             'Other color-conversion branches abort if unexpectedly called.',
                             'ARM64 build, actual DRM buffers and Android scanout need separate verification.'])
    (ROOT/'reports/kernel-ack-display-formats-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout,end='');print('MUTATIONS_REJECTED',len(rejected))


if __name__=='__main__':main()
