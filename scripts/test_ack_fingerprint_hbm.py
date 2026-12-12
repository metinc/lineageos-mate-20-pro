#!/usr/bin/env python3
"""Test the LYA panel's illumination query and stock consumable HBM latch."""
from pathlib import Path
import subprocess
import tempfile


root = Path(__file__).resolve().parents[1]
src = (root / 'device/huawei/lya/ack/fingerprint/lya-fingerprint.c').read_text()
state = src[src.index('static DEFINE_SPINLOCK(lya_hbm_lock);'):src.index('struct lya_fp {')]
code = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>

typedef uint64_t u64;
#define DEFINE_SPINLOCK(name) int name
#define DECLARE_WAIT_QUEUE_HEAD(name) int name
#define spin_lock_irqsave(lock, flags) do { assert(!*(lock)); *(lock) = 1; (flags) = 0; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { assert(*(lock)); *(lock) = 0; (void)(flags); } while (0)

static u64 now = 100;
static u64 ktime_get_ns(void) { return now; }
static void wake_up_interruptible(int *waiters) { ++*waiters; }
''' + state + r'''
int main(void)
{
    assert(!lya_fingerprint_hbm_illuminated());
    lya_fingerprint_hbm_arm();
    lya_fingerprint_hbm_te(99);
    lya_fingerprint_hbm_te(100);
    lya_fingerprint_hbm_te(101);
    assert(!lya_fingerprint_hbm_illuminated());
    assert(!lya_fp_consume_hbm() && !lya_hbm_wait);
    lya_fingerprint_hbm_te(102);
    assert(lya_fingerprint_hbm_illuminated() && lya_hbm_wait == 1);
    assert(lya_fp_consume_hbm() && !lya_fp_consume_hbm());
    assert(lya_fingerprint_hbm_illuminated());
    lya_fingerprint_hbm_cancel();
    assert(!lya_fingerprint_hbm_illuminated() && !lya_fp_consume_hbm());
    lya_fingerprint_hbm_te(200);
    assert(lya_hbm_wait == 1);
    now = 300;
    lya_fingerprint_hbm_arm();
    lya_fingerprint_hbm_te(301);
    lya_fingerprint_hbm_cancel();
    lya_fingerprint_hbm_te(302);
    assert(!lya_fingerprint_hbm_illuminated() && lya_hbm_wait == 1);
    return 0;
}
'''

with tempfile.TemporaryDirectory(prefix='lya-fingerprint-hbm-') as tmp:
    source = Path(tmp) / 'test.c'
    binary = source.with_suffix('')
    source.write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    source, '-o', binary], check=True)
    subprocess.run([binary], check=True)
print('Fingerprint illumination: fresh TE, one-shot HAL latch and cancel passed')
