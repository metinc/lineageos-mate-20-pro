#!/usr/bin/env python3
"""Test private DSS and HISP200 tables using the production headers."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='lya-dss-lpae-') as temp:
    path = Path(temp)
    linux = path / 'linux'
    linux.mkdir()
    (linux/'types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint64_t u64;\n')
    (linux/'errno.h').write_text('#include <asm-generic/errno.h>\n')
    (linux/'string.h').write_text('#include <string.h>\n')
    out = path/'test'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic',
                    '-I'+str(path), '-I'+str(root/'device/huawei/lya/ack/display'),
                    '-I'+str(root/'device/huawei/lya/ack/camera'),
                    str(root/'scripts/tests/ack-dss-lpae.c'), '-o', str(out)], check=True)
    subprocess.run([str(out)], check=True)
print('Huawei LPAE: DSS and HISP200 descriptors, bounds, overlap and cleanup passed')
