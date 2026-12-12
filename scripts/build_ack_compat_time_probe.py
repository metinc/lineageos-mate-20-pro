#!/usr/bin/env python3
"""Build an ARM32 syscall probe for the real Android ADB shell, not native adbd.

Native diagnostic adbd intentionally rejects non-AArch64 descendants through
its inherited seccomp filter. This executable must run after Android handoff.
It performs only nonblocking futex wait/wake checks and monotonic clock reads.
"""
import hashlib
import json
from pathlib import Path
import subprocess
from elftools.elf.elffile import ELFFile

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-compat-time-probe'


def main():
    OUT.mkdir(exist_ok=True)
    source=OUT/'probe.S'
    source.write_text('''.syntax unified
.arm
.text
.global _start
.macro futex nr, op, offset
 mov r0, sp
 mov r1, #\\op
 mov r2, #1
 mov r3, #0
 mov r4, #0
 mov r5, #0
 movw r7, #\\nr
 svc #0
 str r0, [sp, #\\offset]
.endm
.macro clock nr, offset
 mov r0, #1
 add r1, sp, #48
 movw r7, #\\nr
 svc #0
 str r0, [sp, #\\offset]
.endm
_start:
 sub sp, sp, #80
 mov r0, #0
 str r0, [sp]
 futex 240, 128, 8
 futex 240, 129, 12
 futex 422, 128, 16
 futex 422, 129, 20
 clock 263, 24
 clock 403, 28
 mov r0, #1
 add r1, sp, #8
 mov r2, #24
 mov r7, #4
 svc #0
 mov r0, #0
 mov r7, #1
 svc #0
''')
    compiler=ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
    binary=OUT/'compat-time-probe'
    command=[str(compiler),'--target=armv7a-linux-androideabi','-march=armv7-a','-marm',
        '-nostdlib','-static','-fuse-ld=lld','-Wl,-e,_start,--build-id=none',str(source),'-o',str(binary)]
    p=subprocess.run(command,capture_output=True,text=True)
    (OUT/'build.log').write_text(p.stdout+p.stderr)
    assert p.returncode==0,p.stderr
    with binary.open('rb') as f:
        elf=ELFFile(f);assert elf.elfclass==32 and elf['e_machine']=='EM_ARM'
        assert not any(s['p_type']=='PT_INTERP' for s in elf.iter_segments())
    table=ROOT/'work/kernel-ack-6.18/keymint-kernel/arch/arm64/tools/syscall_32.tbl'
    rows={int(line.split()[0]):line.split()[2:] for line in table.read_text().splitlines()
          if line and line[0].isdigit()}
    assert rows[240]==['futex','sys_futex_time32']
    assert rows[422]==['futex_time64','sys_futex']
    assert rows[263]==['clock_gettime','sys_clock_gettime32']
    assert rows[403]==['clock_gettime64','sys_clock_gettime']
    report={'status':'arm32_futex_time32_time64_probe_built_not_device_tested',
        'binary':{'path':str(binary.relative_to(ROOT)),'sha256':hashlib.sha256(binary.read_bytes()).hexdigest()},
        'expected_int32_le':[-11,0,-11,0,0,0],
        'operations':['futex_time32_wait_mismatch','futex_time32_wake_no_waiters',
                      'futex_time64_wait_mismatch','futex_time64_wake_no_waiters',
                      'clock_gettime32_monotonic','clock_gettime64_monotonic'],
        'runtime_requirement':'Android ADB after PID1 handoff; do not run under diagnostic adbd',
        'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),source,compiler,table]}}
    (ROOT/'reports/kernel-ack-compat-time-probe-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ARM32_COMPAT_TIME_PROBE_BUILT',report['binary'])


if __name__=='__main__':main()
