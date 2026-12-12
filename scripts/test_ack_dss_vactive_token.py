#!/usr/bin/env python3
"""Test one-time, bounded-age claims of observed vactive events."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
header = root / 'device/huawei/lya/ack/display/lya-dss-vactive-token.h'
with tempfile.TemporaryDirectory(prefix='lya-vactive-token-') as temp:
    temp = Path(temp)
    (temp / 'linux').mkdir()
    (temp / 'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint64_t u64;\n')
    (temp / 'test.c').write_text(r'''
#include <assert.h>
#include "lya-dss-vactive-token.h"
int main(void) {
 u64 used = 4;
 assert(!lya_vactive_token_claim(0, 10, 10, 20, &used));
 assert(!lya_vactive_token_claim(4, 10, 10, 20, &used));
 assert(!lya_vactive_token_claim(5, 0, 10, 20, &used));
 assert(!lya_vactive_token_claim(5, 10, 9, 20, &used));
 assert(!lya_vactive_token_claim(5, 10, 31, 20, &used));
 assert(!lya_vactive_token_claim(5, 10, 10, 20, 0));
 assert(used == 4);
 assert(lya_vactive_token_claim(5, 10, 30, 20, &used) && used == 5);
 assert(!lya_vactive_token_claim(5, 10, 30, 20, &used));
 assert(!lya_vactive_token_claim(4, 30, 30, 20, &used));
 assert(lya_vactive_token_claim(6, 31, 31, 20, &used) && used == 6);
 return 0;
}
''')
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I', str(temp),
                    '-I', str(header.parent), str(temp / 'test.c'), '-o', str(temp / 'test')], check=True)
    subprocess.run([str(temp / 'test')], check=True)
print('DSS vactive token: freshness, monotonicity and one-time claim passed')
