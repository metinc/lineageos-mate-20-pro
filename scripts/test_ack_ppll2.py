#!/usr/bin/env python3
"""Test inherited PPLL2 state decoding without accessing hardware."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='lya-ppll2-') as temporary:
    tmp = Path(temporary)
    (tmp / 'linux').mkdir()
    (tmp / 'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32;\n')
    binary = tmp / 'test'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic',
                    '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-fno-pie', '-no-pie',
                    '-I' + str(tmp), '-I' + str(root / 'device/huawei/lya/ack/usb'),
                    str(root / 'scripts/tests/ack-ppll2-test.c'), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True, env=dict(os.environ, ASAN_OPTIONS='detect_leaks=0'))
