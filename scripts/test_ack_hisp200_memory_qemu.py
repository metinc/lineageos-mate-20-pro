#!/usr/bin/env python3
"""Run the HISP200 memory preparation code in an isolated ARM64 ACK kernel."""
import argparse
import os
from pathlib import Path
import stat
import subprocess

from prepare_ack_isp_firmware import ROOT
from prepare_ack_usb_initramfs import archive

ACK = ROOT / 'work/kernel-ack-6.18'
ACK_BOARD = ROOT / 'device/huawei/lya/ack'
HISILICON = Path('drivers/soc/hisilicon')
FRAGMENT = """CONFIG_PRINTK=y
CONFIG_TTY=y
CONFIG_SERIAL_AMBA_PL011=y
CONFIG_SERIAL_AMBA_PL011_CONSOLE=y
CONFIG_BLK_DEV_INITRD=y
CONFIG_FW_LOADER=y
CONFIG_CRYPTO=y
CONFIG_CRYPTO_SHA256=y
CONFIG_ARM64_4K_PAGES=y
CONFIG_ZONE_DMA32=y
"""


def stage_kernel(source):
    common = ACK / 'common'
    local = [Path('.'), Path('drivers'), Path('drivers/soc'), HISILICON]
    makefile = HISILICON / 'Makefile'
    for directory in local:
        (source / directory).mkdir(parents=True, exist_ok=True)
        for path in (common / directory).iterdir():
            name = directory / path.name
            if name not in local and name != makefile and path.name != '.git':
                (source / name).symlink_to(path)

    for folder, name in [('display', 'lya-dss-lpae.h'), ('display', 'lya-dss-lpae-map.c'),
                         ('camera', 'lya-hisp200-memory.h'), ('camera', 'lya-hisp200-memory.c')]:
        (source / HISILICON / name).symlink_to(ACK_BOARD / folder / name)
    (source / HISILICON / 'hisp200-fixture.c').symlink_to(
        ROOT / 'scripts/tests/ack-hisp200-memory.c')
    (source / makefile).write_text((common / makefile).read_text() +
                                    '\nobj-y += lya-dss-lpae-map.o lya-hisp200-memory.o hisp200-fixture.o\n')


def log_run(command, log, **kwargs):
    with log.open('w') as stream:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=stream,
                                stderr=subprocess.STDOUT, **kwargs)
    if result.returncode:
        raise SystemExit(f'Command exited {result.returncode}. See {log}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('firmware', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--imx600-tuning', type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / 'work') or out.exists():
        parser.error('output must be a fresh directory under work/')
    os.umask(0o077)
    out.mkdir(parents=True)
    source, build = out / 'source', out / 'out'
    stage_kernel(source)
    config = out / 'config.fragment'
    config.write_text(FRAGMENT)

    env = os.environ.copy()
    env['KCONFIG_ALLCONFIG'] = str(config)
    env['PATH'] += os.pathsep + str(ACK / 'prebuilts/build-tools/path/linux-x86')
    clang = ACK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin'
    make = ['make', '-C', source, f'O={build}', 'ARCH=arm64', f'LLVM={clang}/']
    log_run(make + ['allnoconfig'], out / 'config.log', env=env)
    log_run(make + ['-j24', 'Image'], out / 'build.log', env=env)

    initrd = out / 'firmware.cpio'
    entries = [(name, stat.S_IFDIR | 0o755, b'', 0, 0) for name in ('lib', 'lib/firmware')]
    entries.append(('lib/firmware/isp_firmware.bin', stat.S_IFREG | 0o644,
                    args.firmware.read_bytes(), 0, 0))
    if args.imx600_tuning:
        entries.append(('lib/firmware/imx600-liteon-preview.bin', stat.S_IFREG | 0o644,
                        args.imx600_tuning.read_bytes(), 0, 0))
    initrd.write_bytes(archive(entries))
    command = ['qemu-system-aarch64', '-M', 'virt,dtb-randomness=off', '-cpu', 'cortex-a76',
               '-m', '512', '-nographic', '-monitor', 'none', '-net', 'none', '-no-reboot',
               '-kernel', build / 'arch/arm64/boot/Image', '-initrd', initrd,
               '-append', 'console=ttyAMA0 loglevel=8 panic=-1']
    log = out / 'boot.log'
    log_run(command, log, timeout=60)
    if 'HISP200_MEMORY_FIXTURE_RESULT=0' not in log.read_text():
        raise SystemExit(f'HISP200 memory test failed. See {log}')
    print(f'HISP200 memory test passed. Log at {log}')


if __name__ == '__main__':
    main()
