"""Read early-table constants compiled with the actual device build headers."""
import gzip
from pathlib import Path
import struct
import subprocess
import tempfile
from elftools.elf.elffile import ELFFile
from sync_ack_build import ROOT, WORK


DEFAULT_TARGET = 'lya_screen'
TARGET_CONTEXTS = {
    DEFAULT_TARGET: ('', ''),
    'lya_usb': ('usb-observe', 'usb-observe-'),
    'lya_usb_power': ('usb-power-boot', 'usb-power-boot-'),
    'lya_usb2': ('usb2-boot', 'usb2-'),
    'lya_usb2_startup': ('usb2-startup-boot', 'usb2-startup-'),
    'lya_usb2_fault': ('usb2-fault-boot', 'usb2-fault-'),
    'lya_usb2_mm_trace': ('usb2-mm-trace-boot', 'usb2-mm-trace-'),
    'lya_usb2_mm_order': ('usb2-mm-order-boot', 'usb2-mm-order-'),
    'lya_usb2_no_cnp': ('usb2-no-cnp-boot', 'usb2-no-cnp-'),
    'lya_usb2_no_lse': ('usb2-no-lse-boot', 'usb2-no-lse-'),
    'lya_usb2_rebind': ('usb2-rebind-boot', 'usb2-rebind-'),
    'lya_ufs_compile': ('ufs-compile-boot', 'ufs-compile-'),
    'lya_ufs_resources': ('ufs-resources-boot', 'ufs-resources-'),
    'lya_display': ('display-boot', 'display-'),
    'lya_ufs_native': ('native-boot', 'ufs-native-'),
    'lya_ufs_android': ('android-boot', 'ufs-android-'),
    'lya_android_init': ('android-init-boot', 'android-init-'),
    'lya_keymint_test': ('keymint-test-boot', 'keymint-test-'),
    'lya_tc_cfc_board': ('cfc-board-boot', 'trustedcore-cfc-board-'),
}
TARGETS = tuple(TARGET_CONTEXTS)


def add_target_argument(parser):
    parser.add_argument('--target', choices=TARGETS, default=DEFAULT_TARGET,
                        help='Compiled device target (default: %(default)s)')


def _check_target(target):
    if target not in TARGETS:
        raise ValueError('Unsupported ACK verification target: '+str(target))


def target_build(target=DEFAULT_TARGET):
    _check_target(target)
    if target == 'lya_keymint_test':
        return WORK / 'bazel-bin/devices/huawei/lya/keymint-test' / target
    if target == 'lya_tc_cfc_board':
        return WORK / 'bazel-bin/devices/huawei/lya/tee' / target
    package = 'display' if target == 'lya_display' else ('ufs' if target in ('lya_ufs_compile', 'lya_ufs_resources', 'lya_ufs_native', 'lya_ufs_android', 'lya_android_init') else '')
    return WORK / 'bazel-bin/devices/huawei/lya' / package / target


def target_source(target=DEFAULT_TARGET):
    _check_target(target)
    if target == 'lya_keymint_test':
        return WORK / 'keymint-kernel'
    if target == 'lya_tc_cfc_board':
        return WORK / 'tee-kernel'
    if target in ('lya_display', 'lya_ufs_native', 'lya_ufs_android', 'lya_android_init'):
        return WORK / 'display-kernel'
    return WORK / ('ufs-kernel' if target in ('lya_ufs_compile', 'lya_ufs_resources', 'lya_ufs_native', 'lya_ufs_android', 'lya_android_init') else 'lya-kernel')


def target_work(name, target=DEFAULT_TARGET):
    _check_target(target)
    subdir, _ = TARGET_CONTEXTS[target]
    return (WORK/subdir) / name


def target_report(name, target=DEFAULT_TARGET):
    _check_target(target)
    prefix = 'kernel-ack-'+TARGET_CONTEXTS[target][1]
    return ROOT / 'reports' / (prefix+name+'.json')


def read_geometry(build, target=DEFAULT_TARGET):
    _check_target(target)
    source = target_source(target)
    config = target_build(target).parent / (target+'_config/out_dir')
    raw = (build / 'Image').read_bytes()
    embedded = gzip.decompress(raw[raw.index(b'IKCFG_ST')+8:raw.index(b'IKCFG_ED')])
    assert embedded == (config / '.config').read_bytes(), 'Config/Image mismatch'
    clang = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    assembly = '''#include <linux/kconfig.h>
#include <asm/memory.h>
#include <asm/kernel-pgtable.h>
.section .rodata.lya_geometry,"a"
.quad VA_BITS, IDMAP_VA_BITS, 4-CONFIG_PGTABLE_LEVELS, IDMAP_ROOT_LEVEL
.quad KIMAGE_VADDR, PAGE_OFFSET
'''
    with tempfile.TemporaryDirectory(prefix='lya-geometry-') as temp:
        obj = Path(temp) / 'geometry.o'
        subprocess.run([str(clang), '--target=aarch64-linux-gnu', '-D__ASSEMBLY__',
                        '-I'+str(config/'include'), '-I'+str(source/'include'),
                        '-I'+str(source/'arch/arm64/include'),
                        '-x', 'assembler-with-cpp', '-c', '-o', str(obj), '-'],
                       input=assembly, text=True, check=True)
        with obj.open('rb') as handle:
            values = struct.unpack('<6Q', ELFFile(handle).get_section_by_name('.rodata.lya_geometry').data())
    result = dict(zip(['kernel_va_bits', 'identity_va_bits', 'kernel_root_level',
                       'identity_root_level', 'kimage_vaddr', 'page_offset'], values))
    for kind in ['kernel', 'identity']:
        bits = result[kind+'_va_bits']
        assert bits in (39, 48)
        assert result[kind+'_root_level'] == (48-bits)//9
    return result
