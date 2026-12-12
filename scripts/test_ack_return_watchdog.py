#!/usr/bin/env python3
"""Exercise the actual return watchdog using a mock syscall boundary only."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
OUT=BASE/'android-init/watchdog-tests'
WATCHDOG_CASES = 14
PASS_LINE = f'PASS {WATCHDOG_CASES} watchdog arming, RTC fallback, interruption and rejection cases\n'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    source=ROOT/'device/huawei/lya/ack/android-init/return-watchdog.c'
    fixture=ROOT/'scripts/tests/ack-return-watchdog.c'
    shutil.copyfile(source,OUT/'watchdog-under-test.c')
    cmd=['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-pie','-no-pie',
         '-I'+str(OUT),'-I'+str(BASE/'android-boot/primitives/uapi/include'),str(fixture),'-o',str(OUT/'test')]
    subprocess.run(cmd,check=True)
    p=subprocess.run([str(OUT/'test')],text=True,capture_output=True,check=True)
    assert p.stdout == PASS_LINE and not p.stderr
    report={'status':'passed_actual_watchdog_main_mock_syscalls','cases':WATCHDOG_CASES,'source_sha256':sha(source),
            'fixture_sha256':sha(fixture),'runner_sha256':sha(Path(__file__)),'stdout':p.stdout,'stderr':p.stderr,
            'compile_command':cmd,'hardware_used':False,'host_reboot_syscall_executed':False,
            'scope':'UID/parent/argc/readiness gates, RTC and BOOTTIME timers, interrupted and invalid reads, fixed recovery reboot arguments.'}
    (ROOT/'reports/kernel-ack-android-return-watchdog-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(p.stdout,end='')
if __name__=='__main__':main()
