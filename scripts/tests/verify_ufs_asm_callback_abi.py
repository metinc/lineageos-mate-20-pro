#!/usr/bin/env python3
"""Run Huawei's actual UFS dispatch assembly against plugin-compiled callbacks."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re
import shlex
import struct
import subprocess
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'work/kernel-screen-log/kernel/source'
BUILD = ROOT / 'work/kernel-screen-log/out'
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('phase', choices=['before', 'after'])
args = parser.parse_args()
work = ROOT / 'work/kernel-ufs-abi' / args.phase
work.mkdir(parents=True, exist_ok=True)
assembly = (SOURCE / 'block/hisi-blk-iosched-ufs-mq.S').read_text()
start = assembly.index('ufs_mq_queue_rq:\n')
end = assembly.index('\n\t.size\tufs_mq_queue_rq, .-ufs_mq_queue_rq', start)
# Remove debug line directives referring to files outside this extracted function.
body = '\n'.join(line for line in assembly[start:end].splitlines()
                 if not re.match(r'\s*\.(loc|file)\s', line))
asm = work / 'dispatch.S'
asm.write_text('.text\n.align 2\n.global ufs_mq_queue_rq\n' + body +
               '\n.size ufs_mq_queue_rq, .-ufs_mq_queue_rq\n')
probe = work / 'probe.c'
probe.write_text(r'''
#include <linux/blkdev.h>
#include <linux/blk-mq.h>
#include <linux/hisi-bkops-core.h>
static struct request rq;
static struct request_queue q;
static struct blk_mq_hw_ctx ctx;
static struct blk_mq_queue_data bd = { .rq = &rq };
static volatile int called;
unsigned long __stack_chk_guard = 0x12345678;
static __attribute__((noreturn)) void finish(unsigned long value)
{
    register unsigned long x0 asm("x0") = value;
    register unsigned long x8 asm("x8") = 93;
    asm volatile("svc #0" : : "r"(x0), "r"(x8) : "memory");
    __builtin_unreachable();
}
void __attribute__((noreturn)) __stack_chk_fail(void) { finish(99); }
static int good_queue(struct blk_mq_hw_ctx *h, const struct blk_mq_queue_data *b)
{
    called = h == &ctx && b == &bd ? 1 : 3;
    return 123;
}
static void wrong_complete(struct request *r) { called = 2; }
static struct blk_mq_ops ops = { .queue_rq = good_queue, .complete = wrong_complete };
void hisi_blk_latency_req_check(struct request *r, int stage) { }
extern int ufs_mq_queue_rq(struct request *, struct blk_mq_hw_ctx *,
                         void *, const struct blk_mq_queue_data *, struct request_queue *);
const unsigned long lya_abi_values[] __attribute__((section(".lya_abi"), used)) = {
    offsetof(struct blk_mq_ops, queue_rq), offsetof(struct blk_mq_ops, timeout),
    offsetof(struct blk_mq_ops, complete), sizeof(struct blk_mq_ops),
    offsetof(struct bkops_ops, bkops_start_stop), offsetof(struct bkops_ops, bkops_status_query),
    sizeof(struct bkops_ops), offsetof(struct request_queue, mq_ops),
    offsetof(struct request_queue, softirq_done_fn), offsetof(struct request, special)
};
void __attribute__((noreturn)) _start(void)
{
    int ret;
    q.mq_ops = &ops;
    ret = ufs_mq_queue_rq(&rq, &ctx, NULL, &bd, &q);
    finish(called == 1 && ret == 123 ? 0 : (called == 2 ? 2 : 3));
}
''')
line = (BUILD / 'drivers/scsi/.scsi_lib.o.cmd').read_text().splitlines()[0]
command = shlex.split(line.split(':=', 1)[1])
assert command[-1].endswith('/drivers/scsi/scsi_lib.c')
command[-1] = str(probe)
command[command.index('-o') + 1] = str(work / 'probe.o')
command = [arg for arg in command if not arg.startswith('-Wp,-MD,')]
compiler = command[0]
subprocess.run(command, cwd=BUILD, check=True, capture_output=True, text=True)
subprocess.run([compiler, '-c', str(asm), '-o', str(work / 'dispatch.o')], check=True)
subprocess.run([compiler, '-nostdlib', '-static', '-Wl,-e,_start',
                str(work / 'probe.o'), str(work / 'dispatch.o'), '-o', str(work / 'probe')],
               check=True)
with (work / 'probe').open('rb') as f:
    e = ELFFile(f)
    values = list(struct.unpack('<10Q', e.get_section_by_name('.lya_abi').data()))
p = subprocess.run(['qemu-aarch64', str(work / 'probe')], capture_output=True,
                   text=True, timeout=10)
expected = 2 if args.phase == 'before' else 0
report = {
    'status': 'expected_mismatch_reproduced' if args.phase == 'before' and p.returncode == 2
              else 'callback_dispatch_passed' if p.returncode == 0 else 'failed',
    'tested_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'method': 'Actual Huawei ufs_mq_queue_rq assembly; kernel flags and RANDSTRUCT plugin; ARM64 QEMU.',
    'assembly_sha256': hashlib.sha256(asm.read_bytes()).hexdigest(),
    'compiler_argv': command,
    'offsets': dict(zip(['blk_mq_ops.queue_rq', 'blk_mq_ops.timeout', 'blk_mq_ops.complete',
                         'sizeof.blk_mq_ops', 'bkops_ops.start_stop', 'bkops_ops.status_query',
                         'sizeof.bkops_ops', 'request_queue.mq_ops',
                         'request_queue.softirq_done_fn', 'request.special'], values)),
    'qemu_returncode': p.returncode,
    'output': p.stdout + p.stderr,
    'returncodes': {'0': 'correct queue callback and arguments',
                    '2': 'incorrect completion callback invoked', '3': 'other dispatch failure'},
    'limitations': 'Exercises the dispatch branch used by the captured panic; no physical UFS I/O.'
}
(ROOT / f'reports/kernel-ufs-abi-{args.phase}-tests.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({k: report[k] for k in ['status', 'offsets', 'qemu_returncode']}, indent=2))
assert p.returncode == expected, report
if args.phase == 'after':
    assert values == [0, 8, 24, 80, 0, 8, 16, 280, 248, 552], values
