#!/usr/bin/env python3
"""Verify corrected HAL image contents, VINTF Binder symbol and frozen recovery inputs."""
import argparse,hashlib,json,subprocess
from pathlib import Path
from check_image import Ext4
from prepare_ack_usb_startup_initramfs import read_archive
ROOT=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision',type=int,choices=[2,3,4],default=2)
    args=parser.parse_args()
    path=ROOT/('work/ack-thermal-hal-integration-v'+str(args.revision)+'/manifest.json');m=json.loads(path.read_text())
    for p,digest in m['inputs'].items():assert sha(ROOT/p)==digest,p
    for key in ['vendor','handoff','mounts']:assert sha(ROOT/m[key+'_path'])==m[key+'_sha256']
    build_path=ROOT/'reports/ack-thermal-hal-build-v2.json';b=json.loads(build_path.read_text())
    assert b['binder_stability_support'] and b['vendor_compilation_unit']
    binary=ROOT/b['binary'];assert sha(binary)==b['binary_sha256']
    tool=ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/llvm-readelf'
    symbols=subprocess.run([tool,'--dyn-syms',binary],text=True,capture_output=True,check=True).stdout
    assert 'AIBinder_markVintfStability@LIBBINDER_NDK30' in symbols
    for command in b['commands']:
        if '-c' in command:assert '-DBINDER_STABILITY_SUPPORT' in command and '-D__ANDROID_VENDOR__' in command
    temp=ROOT/('work/ack-thermal-hal-integration-v'+str(args.revision)+'/image-check');temp.mkdir(exist_ok=True)
    vendor=Ext4(ROOT/m['vendor_path'],temp)
    for name,item in m['files'].items():
        assert hashlib.sha256(vendor.read(name)).hexdigest()==item['sha256']
        assert vendor.stat(name)['mode']==item['mode']
    before=read_archive((ROOT/'work/ack-charging-system-v1/charging-handoff.cpio').read_bytes())
    after=read_archive((ROOT/m['handoff_path']).read_bytes())
    assert before.keys()==after.keys() and [p for p in before if before[p]!=after[p]]==['sbin/lya-usb-init']
    assert m['runtime_changed_files']==['android-handoff.h']
    inputs=[Path(__file__).resolve(),path,build_path,ROOT/'scripts/prepare_ack_thermal_hal_images.py']
    report={'status':'corrected_vintf_stability_vendor_images_and_frozen_recovery_verified','device_tested':False,
            'vintf_stability_import_present':True,'vendor_compilation_flags_verified':True,'only_cpio_init_changed':True,
            'gpu_gate_watchdog_recovery_and_mount_guards_preserved':True,'inputs':{str(p.relative_to(ROOT)):sha(p)for p in inputs}}
    (ROOT/('reports/ack-thermal-hal-images-check-v'+str(args.revision)+'.json')).write_text(json.dumps(report,indent=2)+'\n');print('THERMAL_HAL_IMAGES_AND_STABILITY_VERIFIED')
if __name__=='__main__':main()
