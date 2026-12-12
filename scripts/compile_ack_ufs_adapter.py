#!/usr/bin/env python3
"""Compile the unintegrated UFS adapter against generated pinned ACK headers."""
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'work/kernel-ack-6.18'
OUT = BASE/'ufs-port'


def identity(p):
    return {'path': str(p.relative_to(ROOT)), 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}


def main():
    source = BASE/'common'
    pin = json.loads((ROOT/'config/kernel-ack.json').read_text())['commit']
    actual = subprocess.check_output(['git', '-C', str(source), 'rev-parse', 'HEAD'], text=True).strip()
    if actual != pin or subprocess.check_output(['git', '-C', str(source), 'status', '--porcelain']):
        raise RuntimeError('ACK baseline differs from clean pinned source')
    archive = BASE/'bazel-bin/common/kernel_aarch64/out-dir-kernel-headers.tar.gz'
    headers = OUT/'kernel-headers'
    headers.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive) as tar:
        selected = [m for m in tar.getmembers() if m.name.startswith(('include/', 'arch/arm64/include/'))]
        tar.extractall(headers, members=selected, filter='data')
    clang = BASE/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    api_root=OUT/'clock-api/include'
    clock_api=ROOT/'device/huawei/lya/ack/usb/lya-usb-gates.h'
    api_dest=api_root/'linux/soc/hisilicon/lya-usb-gates.h'
    api_dest.parent.mkdir(parents=True,exist_ok=True)
    api_dest.write_bytes(clock_api.read_bytes())
    prepared_manifest=BASE/'ufs-port/kernel-inputs.json'
    prepared=json.loads(prepared_manifest.read_text())
    patched_ufs_header=BASE/'ufs-kernel/include/ufs/ufshcd.h'
    if identity(patched_ufs_header)['sha256'] != prepared['prepared_files']['include/ufs/ufshcd.h']:
        raise RuntimeError('Prepared UFS core header changed')
    patched_dest=api_root/'ufs/ufshcd.h'
    patched_dest.parent.mkdir(parents=True,exist_ok=True)
    patched_dest.write_bytes(patched_ufs_header.read_bytes())
    inputs = [ROOT/'device/huawei/lya/ack/ufs'/name for name in (
        'lya-ufs-mphy-ack.c', 'lya-ufs-mphy-fw.c', 'lya-ufs-mphy-dme.c',
        'lya-ufs-sequence.c', 'lya-ufs-reset.c', 'lya-ufs-soc-ack.c', 'lya-ufs-pmic-ack.c', 'lya-ufs-mphy-setup.c', 'lya-ufs-link-ack.c', 'lya-ufs-pmic-adopt.c', 'lya-ufs-host-ack.c', 'lya-ufs-vcc-ack.c')]
    flags = ['--target=aarch64-linux-gnu', '-D__KERNEL__', '-DMODULE', '-O2', '-Wall', '-Werror',
             '-Wno-address-of-packed-member', '-Wno-unused-parameter',
             '-Wno-gnu-variable-sized-type-not-at-end', '-fno-strict-aliasing',
             '-fno-common', '-mgeneral-regs-only', '-nostdinc', '-I'+str(api_root)]
    for p in [source/'arch/arm64/include', headers/'arch/arm64/include/generated',
              source/'include', headers/'include', source/'arch/arm64/include/uapi',
              headers/'arch/arm64/include/generated/uapi', source/'include/uapi',
              headers/'include/generated/uapi']:
        flags += ['-I'+str(p)]
    for name in ('compiler-version.h', 'kconfig.h', 'compiler_types.h'):
        flags += ['-include', str(source/'include/linux'/name)]
    flags += ['-DKBUILD_MODNAME="lya_ufs"', '-DKBUILD_MODFILE="lya_ufs"']
    outputs = []
    commands = []
    for p in inputs:
        out = OUT/(p.stem+'.kernel.arm64.o')
        argv = [str(clang), *flags, '-c', str(p), '-o', str(out)]
        result = subprocess.run(argv, capture_output=True, text=True)
        (OUT/(p.stem+'.compile.log')).write_text(result.stdout+result.stderr)
        if result.returncode:
            raise RuntimeError(result.stdout+result.stderr)
        outputs.append(identity(out))
        commands.append(argv)
    paths = inputs + list((ROOT/'device/huawei/lya/ack/ufs').glob('*.h')) + [clock_api,patched_ufs_header,prepared_manifest,Path(__file__)]
    report = {'status':'ack_header_object_compile_passed_not_linked_or_hardware_tested',
              'ack_commit':actual, 'header_archive':identity(archive),
              'config':identity(headers/'include/generated/autoconf.h'),
              'compiler':identity(clang), 'inputs':[identity(p) for p in paths],
              'outputs':outputs, 'commands':commands,
              'limits':['Direct object compilation, not Kbuild/Kleaf or a linked kernel.',
                        'Generated headers use the GKI baseline config, not the USB diagnostic target.',
                        'No hardware lifecycle integration, device accesses or registration performed.']}
    (ROOT/'reports/kernel-ack-ufs-adapter-compile.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_UFS_ADAPTER_OBJECTS_COMPILED', len(outputs))


if __name__ == '__main__':
    main()
