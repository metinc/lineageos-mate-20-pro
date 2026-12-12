#!/usr/bin/env python3
"""Exercise the shared-lock state machine around IRQ, cancel, and retry."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory(prefix='lya-ldi-window-') as tmp:
    tmp = Path(tmp)
    (tmp / 'test.c').write_text(r'''
#include <assert.h>
#include <stdbool.h>
#include "lya-dss-ldi-window.h"
int main(void) {
 struct lya_ldi_window w = {0};
 assert(!lya_ldi_window_arm(0));
 assert(!lya_ldi_window_stopped(&w));
 assert(lya_ldi_window_arm(&w));
 assert(!lya_ldi_window_arm(&w));
 /* Timeout before IRQ: the later IRQ must not stop the controller. */
 assert(!lya_ldi_window_cancel(&w));
 assert(!lya_ldi_window_stopped(&w));
 assert(lya_ldi_window_arm(&w));
 /* IRQ wins the lock: timeout/abort must request restart exactly once. */
 assert(lya_ldi_window_stopped(&w));
 assert(!lya_ldi_window_arm(&w));
 assert(!lya_ldi_window_stopped(&w));
 assert(lya_ldi_window_cancel(&w));
 assert(!lya_ldi_window_cancel(&w));
 assert(lya_ldi_window_arm(&w));
 assert(lya_ldi_window_stopped(&w));
 /* Successful submit consumes the stopped state before another arm. */
 assert(lya_ldi_window_cancel(&w));
 assert(lya_ldi_window_arm(&w));
 return 0;
}
''')
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I',
                    str(root / 'device/huawei/lya/ack/display'), str(tmp / 'test.c'),
                    '-o', str(tmp / 'test')], check=True)
    subprocess.run([str(tmp / 'test')], check=True)
print('LDI_WINDOW_SERIALIZED_STATE_MODEL_PASSED')
