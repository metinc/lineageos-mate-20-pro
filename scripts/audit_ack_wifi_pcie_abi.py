#!/usr/bin/env python3
"""Compare HI1103 PCIe shared-memory layouts using the ARM64 compiler."""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / 'work/kernel/source/drivers/connectivity/hi11xx/hi1103/platform/inc/oal/oal_pcie_comm.h'
NEW = ROOT / 'work/lya-hi1103-kbuild/hi1105/platform/inc/oal/pcie_comm.h'
CLANG = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
TAGS = ('edma_paddr_t_', 'pcie_ringbuf_', 'pcie_write_ringbuf_item_',
        'pcie_read_ringbuf_item_', 'pcie_ringbuf_res_', 'pcie_share_mem_stru_')
FIELDS = {
    'pcie_ringbuf': ('idx', 'rd', 'wr', 'size', 'item_len', 'item_mask', 'base_addr'),
    'pcie_write_ringbuf_item': ('buff_paddr',),
    'pcie_read_ringbuf_item': ('buf_len', 'reserved0', 'buff_paddr'),
    'pcie_ringbuf_res': ('st_d2h_buf', 'st_h2d_buf', 'st_d2h_msg', 'st_h2d_msg', 'st_ringbuf'),
    'pcie_share_mem_stru': ('ringbuf_res_paddr', 'write_llt_paddr', 'read_llt_paddr',
                             'device_stat_paddr', 'device_addr'),
}


def layout(path):
    text = path.read_bytes().decode('latin1')
    text = re.sub(r'/\*.*?\*/|//[^\n]*', '', text, flags=re.S)
    blocks = []
    for tag in TAGS:
        match = re.search(r'typedef\s+(?:struct|union)\s+_' + re.escape(tag) + r'\s*\{', text)
        if not match:
            raise ValueError(f'{path}: missing {tag}')
        depth = 1
        pos = match.end()
        while depth and pos < len(text):
            depth += (text[pos] == '{') - (text[pos] == '}')
            pos += 1
        end = text.index(';', pos) + 1
        blocks.append(text[match.start():end])
    prefix = '''typedef unsigned char uint8_t; typedef unsigned short uint16_t;
typedef unsigned int uint32_t; typedef unsigned long long uint64_t;
typedef uint8_t oal_uint8; typedef uint16_t oal_uint16;
typedef uint32_t oal_uint32; typedef uint64_t oal_uint64;
#define PCIE_EDMA_MAX_CHANNELS 2
#define PCIE_H2D_QTYPE_BUTT 2
#define PCIE_COMM_RINGBUF_BUTT 6
#define PCIE_SHARED_ADDR_BUTT 16
#define _PRE_PLAT_FEATURE_PCIE_DEVICE_STAT 1
'''
    expressions = []
    for typ, fields in FIELDS.items():
        expressions.append(f'sizeof({typ})')
        expressions.extend(f'__builtin_offsetof({typ}, {field})' for field in fields)
    source = prefix + '\n'.join(blocks) + '\nconst unsigned long layout[] = {' + ','.join(expressions) + '};\n'
    result = subprocess.run([str(CLANG), '-target', 'aarch64-linux-gnu', '-S', '-emit-llvm',
                             '-x', 'c', '-', '-o', '-'], input=source, text=True,
                            capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr)
    line = next(line for line in result.stdout.splitlines() if line.startswith('@layout = '))
    return [int(n) for n in re.findall(r'i64 (\d+)', line)]


def main():
    old, new = layout(OLD), layout(NEW)
    if old != new:
        raise SystemExit(f'PCIe ABI layouts differ: old={old}, new={new}')
    print(f'HI1103_PCIE_ABI_MATCH: {len(old)} ARM64 sizes/offsets; DEVICE_STAT enabled')


if __name__ == '__main__':
    main()
