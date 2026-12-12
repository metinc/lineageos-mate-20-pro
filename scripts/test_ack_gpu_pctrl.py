#!/usr/bin/env python3
"""Execute the actual PCTRL state machine with mocked register IO."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root / 'device/huawei/lya/ack/gpu/lya-gpu-pctrl-owner.c').read_text()
start = source.index('int lya_gpu_pctrl_set(')
end = source.index('\nEXPORT_SYMBOL_GPL(lya_gpu_pctrl_set);', start)
function = source[start:end]
fixture = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <errno.h>
typedef uint32_t u32;
#define LYA_GPU_PCTRL_CTRL93 0x234U
#define LYA_GPU_PCTRL_SLEEP_MASK 0x3fffeU
struct mutex { int unused; };
struct lya_hwlocks {
    unsigned char *base;
    struct mutex gpu_lock;
    u32 gpu_saved;
    bool gpu_active, gpu_faulted;
};
static bool reject_write;
static void mutex_lock(struct mutex *m) { (void)m; }
static void mutex_unlock(struct mutex *m) { (void)m; }
static u32 readl(void *p) { return *(u32 *)p; }
static void writel(u32 value, void *p) { if (!reject_write) *(u32 *)p = value; }
''' + function + r'''
int main(void) {
    u32 regs[256] = {0};
    struct lya_hwlocks hw = { .base = (unsigned char *)regs };
    u32 *reg = &regs[LYA_GPU_PCTRL_CTRL93 / 4];
    u32 initial = 0xb5aa7355U;
    *reg = initial;
    assert(lya_gpu_pctrl_set(&hw, true) == 0);
    assert(hw.gpu_active && *reg == (initial & ~LYA_GPU_PCTRL_SLEEP_MASK));
    assert(lya_gpu_pctrl_set(&hw, true) == 0);
    *reg ^= 0x40000000U;
    assert(lya_gpu_pctrl_set(&hw, false) == 0);
    assert(*reg == (initial ^ 0x40000000U) && !hw.gpu_active);
    assert(lya_gpu_pctrl_set(&hw, true) == 0);
    *reg |= 2U;
    assert(lya_gpu_pctrl_set(&hw, false) == -EAGAIN);
    assert(hw.gpu_faulted && (*reg & 2U));
    assert(lya_gpu_pctrl_set(&hw, true) == -EIO);
    hw = (struct lya_hwlocks){ .base = (unsigned char *)regs };
    *reg = initial; reject_write = true;
    assert(lya_gpu_pctrl_set(&hw, true) == -EIO && hw.gpu_faulted);
    assert(lya_gpu_pctrl_set(NULL, true) == -EINVAL);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-gpu-pctrl-') as temp:
    src = Path(temp) / 'test.c'
    exe = Path(temp) / 'test'
    src.write_text(fixture)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic',
                    str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print('PCTRL state machine: saved bits, unrelated bits, conflict and readback passed')
