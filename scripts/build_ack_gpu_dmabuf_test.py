#!/usr/bin/env python3
"""Build the Android-Bionic GLES/DMABUF diagnostic; never run on the phone."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
import tempfile
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/ack-mesa-host'
SYSROOT = ROOT / 'work/out-vanilla/soong/ndk/sysroot'
PRODUCT = ROOT / 'work/out-vanilla/target/product/lya'
COMPILER = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
SOURCE = ROOT / 'device/huawei/lya/ack/display/lya-gpu-dmabuf-test.c'
OUTPUT = WORK / 'lya-gpu-dmabuf-test'
MESA = WORK / 'candidate/lib64'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify_uapi():
    """Compare ABI constants and structure layout actually used by the test."""
    ack = ROOT/'work/kernel-ack-6.18/display-port/uapi/include'
    code = '''#include <stddef.h>\n#include <drm/drm.h>\n#include <drm/drm_fourcc.h>\n#include <drm/drm_mode.h>\n#include <linux/dma-buf.h>\nconst unsigned long values[]={
DRM_IOCTL_VERSION,DRM_IOCTL_MODE_CREATE_DUMB,DRM_IOCTL_MODE_DESTROY_DUMB,
DRM_IOCTL_PRIME_HANDLE_TO_FD,DMA_BUF_IOCTL_SYNC,DMA_BUF_SYNC_START,DMA_BUF_SYNC_END,
DMA_BUF_SYNC_READ,DRM_FORMAT_ABGR8888,sizeof(struct drm_version),
sizeof(struct drm_mode_create_dumb),offsetof(struct drm_mode_create_dumb,pitch),
offsetof(struct drm_mode_create_dumb,size),sizeof(struct drm_prime_handle),
sizeof(struct dma_buf_sync),DRM_IOCTL_MODE_GETRESOURCES,DRM_IOCTL_MODE_GETCONNECTOR,
DRM_IOCTL_MODE_ADDFB2,DRM_IOCTL_MODE_SETCRTC,DRM_IOCTL_MODE_PAGE_FLIP,
DRM_MODE_PAGE_FLIP_EVENT,DRM_EVENT_FLIP_COMPLETE,sizeof(struct drm_mode_card_res),
sizeof(struct drm_mode_get_connector),sizeof(struct drm_mode_fb_cmd2),sizeof(struct drm_mode_crtc),
sizeof(struct drm_mode_crtc_page_flip),sizeof(struct drm_event_vblank),
offsetof(struct drm_event_vblank,user_data),offsetof(struct drm_event_vblank,sequence)};\n'''
    with tempfile.TemporaryDirectory(prefix='lya-gpu-uapi-') as tmp:
        p=Path(tmp); (p/'test.c').write_text(code)
        for name in ('drm/drm.h','drm/drm_mode.h','drm/drm_fourcc.h','linux/dma-buf.h'):
            dest=p/'ack'/name;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(ack/name,dest)
        sections=[]
        for name, include in (('ndk',[]),('ack',['-I'+str(p/'ack')])):
            obj=p/(name+'.o')
            subprocess.run([str(COMPILER),'--target=aarch64-linux-android31',
                            '--sysroot='+str(SYSROOT),'-std=gnu11','-Wall','-Werror',
                            *include,'-c',str(p/'test.c'),'-o',str(obj)],check=True)
            with obj.open('rb') as stream:
                sections.append(ELFFile(stream).get_section_by_name('.rodata').data())
        assert sections[0] == sections[1], 'NDK and ACK diagnostic ioctl ABI differ'
        return hashlib.sha256(sections[0]).hexdigest()


def main():
    uapi_hash = verify_uapi()
    candidate = json.loads((ROOT/'reports/ack-mesa-panfrost-host.json').read_text())
    for name in ('egl/libEGL_mesa.so', 'egl/libGLESv2_mesa.so', 'libgallium_dri.so'):
        path = MESA / name
        assert sha(path) == candidate['artifacts'][str(path.relative_to(ROOT))]['sha256'], path
    cmd = [str(COMPILER), '--target=aarch64-linux-android31', '--sysroot='+str(SYSROOT),
           '-B'+str(WORK/'crt64'), '-fuse-ld=lld', '-std=gnu11', '-O2', '-Wall', '-Wextra', '-Werror',
           str(SOURCE), '-L'+str(MESA/'egl'), '-L'+str(MESA),
           '-Wl,-rpath-link,'+str(MESA), '-Wl,-rpath-link,'+str(PRODUCT/'system/lib64'),
           '-l:libEGL_mesa.so', '-l:libGLESv2_mesa.so', '-o', str(OUTPUT)]
    subprocess.run(cmd, check=True, cwd=ROOT)
    with OUTPUT.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf.elfclass == 64 and elf['e_machine'] == 'EM_AARCH64'
        interp = next(p for p in elf.iter_segments() if p['p_type'] == 'PT_INTERP')
        assert interp.get_interp_name() == '/system/bin/linker64'
        tags = list(elf.get_section_by_name('.dynamic').iter_tags())
        needed = [t.needed for t in tags if t.entry.d_tag == 'DT_NEEDED']
        assert {'libEGL_mesa.so','libGLESv2_mesa.so','libc.so'} <= set(needed)
        assert not any(t.entry.d_tag in ('DT_RPATH','DT_RUNPATH') for t in tags)
    qemu = shutil.which('qemu-aarch64')
    emulation = 'not_available'
    if qemu:
        libraries = [MESA/'egl', MESA, PRODUCT/'system/lib64/bootstrap',
                     PRODUCT/'system/lib64', PRODUCT/'vendor/lib64']
        args = [qemu,'-L',str(PRODUCT),'-E','LD_LIBRARY_PATH='+':'.join(map(str,libraries)),
                str(PRODUCT/'system/bin/bootstrap/linker64'),str(OUTPUT)]
        run = subprocess.run(args, text=True, capture_output=True, timeout=20)
        assert run.returncode == 64 and 'usage:' in run.stderr, (run.returncode,run.stderr)
        emulation = 'android_bootstrap_linker_usage_exit_64'
    inputs = [SOURCE,COMPILER,MESA/'egl/libEGL_mesa.so',MESA/'egl/libGLESv2_mesa.so',
              MESA/'libgallium_dri.so',SYSROOT/'usr/include/drm/drm.h',
              SYSROOT/'usr/include/drm/drm_mode.h',SYSROOT/'usr/include/drm/drm_fourcc.h',
              SYSROOT/'usr/include/linux/dma-buf.h']
    report = {'status':'android_arm64_gles_dmabuf_diagnostic_built_not_device_tested',
              'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},
              'binary':{'path':str(OUTPUT.relative_to(ROOT)),'sha256':sha(OUTPUT)},
              'needed':needed,'qemu':emulation,'ack_uapi_layout_sha256':uapi_hash,
              'limits':['The diagnostic has not executed a GPU job on the phone.',
                        'It renders and reads a shared buffer but does not perform direct scanout.',
                        'Bionic/Mesa execution and permissions before Android init are not yet established.']}
    (ROOT/'reports/ack-gpu-dmabuf-test-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Built GLES DMA-BUF diagnostic; no phone execution:',report['binary']['sha256'])


if __name__ == '__main__':
    main()
