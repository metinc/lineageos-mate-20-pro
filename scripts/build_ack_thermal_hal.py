#!/usr/bin/env python3
"""Compile the LYA thermal HAL against the local frozen AIDL v3 and Android sysroot."""
import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import subprocess
ROOT=Path(__file__).resolve().parents[1]
ANDROID=ROOT/'work/android'
OUT=ROOT/'work/ack-thermal-hal-v1'
SOURCE=ROOT/'device/huawei/lya/ack/thermal/hal'
AIDL=ANDROID/'hardware/interfaces/thermal/aidl/aidl_api/android.hardware.thermal/3'
SYSROOT=ROOT/'work/out-vanilla/soong/ndk/sysroot'
PRODUCT=ROOT/'work/out-vanilla/target/product/lya/system/lib64'
COMPILER=ANDROID/'prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang++'
def run(command):
    result=subprocess.run([str(x)for x in command],capture_output=True,text=True)
    if result.returncode:raise RuntimeError(result.stdout+result.stderr)
    return [str(x)for x in command]
def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision',type=int,choices=[1,2],default=1)
    args=parser.parse_args()
    OUT=ROOT/('work/ack-thermal-hal-v'+str(args.revision))
    OUT.mkdir(parents=True,exist_ok=True)
    api=OUT/'generated';api.mkdir(exist_ok=True)
    aidl=ROOT/'work/out-vanilla/host/linux-x86/bin/aidl'
    inputs=sorted(AIDL.rglob('*.aidl'))
    command=[aidl,'--lang=ndk','--structured','--stability=vintf','--version=3','--hash='+ (AIDL/'.hash').read_text().strip(),'-I'+str(AIDL),'-o'+str(api),'-h'+str(api),*inputs]
    commands=[run(command)]
    flags=[COMPILER,'--target=aarch64-linux-android35','--sysroot='+str(SYSROOT),'-B'+str(ROOT/'work/ack-mesa-host/crt64'),'-std=c++20','-DBINDER_STABILITY_SUPPORT','-D__ANDROID_VENDOR__','-O2','-Wall','-Wextra','-Werror',
           '-isystem'+str(COMPILER.parents[1]/'include/c++/v1'),'-I'+str(api),'-I'+str(ANDROID/'frameworks/native/libs/binder/ndk/include_cpp'),'-I'+str(ANDROID/'frameworks/native/libs/binder/ndk/include_ndk'),
           '-I'+str(ANDROID/'frameworks/native/libs/binder/ndk/include_platform'),'-I'+str(SOURCE)]
    sources=sorted(api.rglob('*.cpp'))+[SOURCE/name for name in ['Thermal.cpp','ThermalState.cpp','main.cpp']]
    objects=[OUT/(str(i)+'.o') for i in range(len(sources))]
    with concurrent.futures.ThreadPoolExecutor(max_workers=24) as pool:
        futures=[pool.submit(run,[*flags,'-c',source,'-o',obj])for source,obj in zip(sources,objects)]
        commands.extend(f.result()for f in futures)
    binary=OUT/'android.hardware.thermal-service.lya'
    commands.append(run([*flags,'-fuse-ld=lld',*objects,'-L'+str(PRODUCT),'-Wl,-rpath-link,'+str(PRODUCT),'-lbinder_ndk','-llog','-o',binary]))
    probe_object=OUT/'probe.o'
    commands.append(run([*flags,'-c',SOURCE/'probe.cpp','-o',probe_object]))
    probe=OUT/'lya-thermal-hal-probe'
    commands.append(run([*flags,'-fuse-ld=lld',*objects[:-1],probe_object,'-L'+str(PRODUCT),'-Wl,-rpath-link,'+str(PRODUCT),'-lbinder_ndk','-llog','-o',probe]))
    paths=[Path(__file__).resolve(),*inputs,AIDL/'.hash',*SOURCE.glob('*'),aidl,COMPILER]
    report={'binder_stability_support':True,'vendor_compilation_unit':True,'status':'android_arm64_frozen_aidl_v3_hal_compiled','hardware_tested':False,'framework_hal_ready_verified':False,
            'commands':commands,'binary':str(binary.relative_to(ROOT)),'binary_sha256':hashlib.sha256(binary.read_bytes()).hexdigest(),'probe':str(probe.relative_to(ROOT)),'probe_sha256':hashlib.sha256(probe.read_bytes()).hexdigest(),
            'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()for p in paths if p.is_file()}}
    (ROOT/('reports/ack-thermal-hal-build'+('' if args.revision==1 else '-v'+str(args.revision))+'.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('THERMAL_HAL_ARM64_BUILT',report['binary_sha256'])
if __name__=='__main__':main()
