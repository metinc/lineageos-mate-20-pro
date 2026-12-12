#!/usr/bin/env python3
"""Build the bounded external DMA-BUF import probe; do not run it."""
from pathlib import Path
import subprocess
import tempfile
import argparse
from elftools.elf.elffile import ELFFile
from build_ack_gpu_dmabuf_test import ROOT, WORK, SYSROOT, COMPILER, sha

source = ROOT / 'device/huawei/lya/ack/display/lya-dma-heap-import-test.c'
parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, default=ROOT / 'work/ack-mesa-host/dma-heap-import-test')
out = parser.parse_args().output.resolve()
assert out.is_relative_to(ROOT / 'work')
ack = ROOT / 'work/kernel-ack-6.18/common/include/uapi/linux/dma-heap.h'
ndk = SYSROOT / 'usr/include/linux/dma-heap.h'
with tempfile.TemporaryDirectory(prefix='lya-dma-heap-uapi-') as tmp:
    temp = Path(tmp)
    sections = []
    for name, header in [('ack', ack), ('ndk', ndk)]:
        c = temp / f'{name}.c'
        o = temp / f'{name}.o'
        c.write_text(f'#include "{header}"\n#include <stddef.h>\n'
                     'const unsigned long values[] = {DMA_HEAP_IOCTL_ALLOC, '
                     'sizeof(struct dma_heap_allocation_data), '
                     'offsetof(struct dma_heap_allocation_data, fd), '
                     'offsetof(struct dma_heap_allocation_data, heap_flags)};\n')
        subprocess.run([str(COMPILER), '--target=aarch64-linux-android31',
                        '--sysroot=' + str(SYSROOT), '-c', str(c), '-o', str(o)], check=True)
        with o.open('rb') as f:
            sections.append(ELFFile(f).get_section_by_name('.rodata').data())
    assert sections[0] == sections[1], 'NDK and ACK DMA heap ABI differ'
out.parent.mkdir(parents=True, exist_ok=True)
subprocess.run([str(COMPILER), '--target=aarch64-linux-android31',
                '--sysroot=' + str(SYSROOT), '-B' + str(WORK / 'crt64'),
                '-fuse-ld=lld', '-std=gnu11', '-O2', '-Wall', '-Wextra',
                '-Werror', str(source), '-o', str(out)], check=True)
print('DMA_HEAP_IMPORT_TEST_BUILT', sha(out))
