#!/usr/bin/env python3
"""Exercise the actual diagnostic event-order tracker with stale/coalesced IRQs."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
header = ROOT / 'device/huawei/lya/ack/display/lya-dss-frame-observe.h'
with tempfile.TemporaryDirectory(prefix='lya-frame-observe-') as temp:
    temp = Path(temp)
    (temp / 'linux').mkdir()
    (temp / 'linux/types.h').write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32;\ntypedef uint64_t u64;\n')
    (temp / 'linux/bits.h').write_text('#define BIT(n) (1U << (n))\n')
    code = r'''
#include <assert.h>
#include "lya-dss-frame-observe.h"
int main(void) {
 struct lya_frame_observation o = {0};
 assert(!lya_frame_observation_arm(&o, 0));
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_ACTIVE_START, 0x1000);
 assert(!o.started && !o.complete);
 assert(lya_frame_observation_arm(&o, 0x1000));
 assert(!lya_frame_observation_arm(&o, 0x2000));
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_FRAME_END, 0x1000);
 assert(!o.complete);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_ACTIVE_START | LYA_DSS_IRQ_FRAME_END, 0x1000);
 assert(!o.started && !o.complete);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_ACTIVE_START, 0x2000);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_FRAME_END, 0x1000);
 assert(!o.complete);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_ACTIVE_START, 0x1000);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_FRAME_END, 0x2000);
 assert(!o.started && !o.complete);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_ACTIVE_START, 0x1000);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_TE, 0x2000);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_FRAME_END, 0x1000);
 assert(o.complete);
 lya_frame_observation_reset(&o);
 assert(!o.armed && !o.complete && !o.address);
 lya_frame_observation_irq(&o, LYA_DSS_IRQ_FRAME_END, 0x1000);
 assert(lya_frame_observation_arm(&o, 0x2000) && !o.started && !o.complete);
 return 0;
}
'''
    (temp / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-I', str(temp),
                    '-I', str(header.parent), str(temp / 'test.c'), '-o', str(temp / 'test')], check=True)
    subprocess.run([str(temp / 'test')], check=True)
print('DSS frame observation: stale, coalesced, mismatched and ordered IRQs passed')
