#!/usr/bin/env python3
"""Test the LDI voltage transaction using the shared USB fault fixture."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
usb = root / 'device/huawei/lya/ack/usb'
with tempfile.TemporaryDirectory(prefix='lya-ldi-voltage-') as temporary:
    tmp = Path(temporary)
    (tmp / 'linux').mkdir()
    (tmp / 'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32;\n')
    (tmp / 'linux/errno.h').write_text('#include <asm-generic/errno.h>\n')
    binary = tmp / 'test'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic',
                    '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    '-I' + str(tmp), '-I' + str(usb),
                    str(root / 'scripts/tests/ack-ldi-voltage-test.c'), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'))
