#!/usr/bin/env python3
"""Build the joint GLES/KMS diagnostic; never execute it on the phone."""
from pathlib import Path
import json
import argparse
import shutil
import subprocess
from elftools.elf.elffile import ELFFile
from build_ack_gpu_dmabuf_test import ROOT,WORK,SYSROOT,COMPILER,MESA,PRODUCT,sha,verify_uapi

SOURCE=ROOT/'device/huawei/lya/ack/display/lya-gpu-scanout-test.c'
SHARED=ROOT/'device/huawei/lya/ack/display/lya-gpu-dmabuf-test.c'


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--recycle',action='store_true')
    parser.add_argument('--three',action='store_true',help='Build a separate three-buffer recycle test')
    parser.add_argument("--power-cycle", action="store_true")
    parser.add_argument("--retain", action="store_true")
    parser.add_argument("--queued-producer", action="store_true")
    args=parser.parse_args()
    assert sum((args.recycle, args.three, args.power_cycle, args.retain, args.queued_producer)) <= 1
    output=WORK/('lya-gpu-scanout-three-test' if args.three else ('lya-gpu-scanout-recycle-test' if args.recycle else 'lya-gpu-scanout-test'))
    if args.power_cycle:
        output=WORK/"lya-gpu-scanout-power-test"
    if args.retain:
        output=WORK/"lya-gpu-scanout-retain-test"
    if args.queued_producer:
        output=WORK/"lya-gpu-scanout-queued-test"
    uapi_hash=verify_uapi()
    candidate=json.loads((ROOT/'reports/ack-mesa-panfrost-host.json').read_text())
    for name in ('egl/libEGL_mesa.so','egl/libGLESv2_mesa.so','libgallium_dri.so'):
        p=MESA/name
        assert sha(p)==candidate['artifacts'][str(p.relative_to(ROOT))]['sha256'],p
    cmd=[str(COMPILER),'--target=aarch64-linux-android31','--sysroot='+str(SYSROOT),
         '-B'+str(WORK/'crt64'),'-fuse-ld=lld','-std=gnu11','-O2','-Wall','-Wextra','-Werror',
         '-ffunction-sections','-fdata-sections',str(SOURCE),'-L'+str(MESA/'egl'),'-L'+str(MESA),
         '-Wl,--gc-sections,-rpath-link,'+str(MESA),'-Wl,-rpath-link,'+str(PRODUCT/'system/lib64'),
         '-l:libEGL_mesa.so','-l:libGLESv2_mesa.so','-o',str(output)]
    subprocess.run(cmd,check=True,cwd=ROOT)
    with output.open('rb') as stream:
        elf=ELFFile(stream);assert elf.elfclass==64 and elf['e_machine']=='EM_AARCH64'
        interp=next(p for p in elf.iter_segments() if p['p_type']=='PT_INTERP')
        assert interp.get_interp_name()=='/system/bin/linker64'
        tags=list(elf.get_section_by_name('.dynamic').iter_tags())
        needed=[t.needed for t in tags if t.entry.d_tag=='DT_NEEDED']
        assert {'libEGL_mesa.so','libGLESv2_mesa.so','libc.so'} <= set(needed)
        assert not any(t.entry.d_tag in ('DT_RPATH','DT_RUNPATH') for t in tags)
    subprocess.run(['python3',str(ROOT/'scripts/test_ack_gpu_scanout_event.py')],check=True,cwd=ROOT)
    subprocess.run(['python3',str(ROOT/'scripts/test_ack_gpu_fence_identity.py')],check=True,cwd=ROOT)
    qemu=shutil.which('qemu-aarch64');emulation='not_available'
    bundle=WORK/'gpu-diag-bundle-v1'
    if qemu and bundle.exists():
        command=[qemu,'-E','LD_LIBRARY_PATH='+str(bundle/'lib64'),str(bundle/'bin/linker64'),str(output)]
        p=subprocess.run(command,text=True,capture_output=True,timeout=20)
        assert p.returncode==64 and 'usage:' in p.stderr,(p.returncode,p.stderr)
        emulation='frozen_bundle_linker_usage_exit_64'
        if not Path('/proc/device-tree/boot-display@e8650000/huawei,experimental-dss-kms-direct').exists():
            p=subprocess.run(command+['--run'],text=True,capture_output=True,timeout=20)
            assert p.returncode==1 and 'GPU_KMS_REQUIRED_DT_PROPERTY_MISSING' in p.stderr,(p.returncode,p.stderr)
            emulation+='; absent_dt_option_rejected'
    inputs=[SOURCE,SHARED,COMPILER,MESA/'egl/libEGL_mesa.so',MESA/'egl/libGLESv2_mesa.so',
            MESA/'libgallium_dri.so',ROOT/'scripts/test_ack_gpu_scanout_event.py',ROOT/'scripts/test_ack_gpu_fence_identity.py']
    report={'status':'gles_kms_three_buffer_diagnostic_built_not_device_tested' if args.three else ('gles_kms_recycle_diagnostic_built_not_device_tested' if args.recycle else 'joint_gles_kms_diagnostic_built_not_device_tested'),
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},
            'binary':{'path':str(output.relative_to(ROOT)),'sha256':sha(output)},
            'needed':needed,'qemu':emulation,'ack_uapi_layout_sha256':uapi_hash,
            'limits':['This newly built test has not yet been run on the phone.',
                      'Recycle mode requires its own explicit diagnostic DT property.',
                      'A KMS event alone does not prove the RDMA path, correct displayed pixels or buffer release.',
                      'Native pre-Android execution, return watchdog and GPU/DSS hardware prerequisites remain to be integrated.']}
    name='ack-gpu-scanout-three-test-build.json' if args.three else ('ack-gpu-scanout-recycle-test-build.json' if args.recycle else 'ack-gpu-scanout-test-build.json')
    if args.power_cycle:
        name='ack-gpu-scanout-power-test-build.json'
        report['status']='gles_kms_power_cycle_diagnostic_built_not_device_tested'
    if args.retain:
        name='ack-gpu-scanout-retain-test-build.json'
        report['status']='gles_kms_retained_buffer_diagnostic_built_not_device_tested'
    if args.queued_producer:
        name='ack-gpu-scanout-queued-test-build.json'
        report['status']='gles_kms_queued_producer_diagnostic_built_not_device_tested'
    (ROOT/'reports'/name).write_text(json.dumps(report,indent=2)+'\n')
    print('Built joint GPU/KMS diagnostic; no phone execution:',report['binary']['sha256'])


if __name__=='__main__':
    main()
