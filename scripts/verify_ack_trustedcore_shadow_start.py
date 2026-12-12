#!/usr/bin/env python3
"""Compare dedicated shadow start/preemption frames to raw vendor source fragments."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import VENDOR, PINNED
from verify_ack_trustedcore_bootstrap import function


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/shadow-start-tests';out.mkdir(parents=True,exist_ok=True)
    vendor=VENDOR/'smc_smp.c';assert sha(vendor)==PINNED['smc_smp.c']
    body=function(vendor.read_text(),'shadow_thread_fn')
    initial=body[body.index('\tu64 x0 ='):body.index('\tint n_preempted')]
    assert initial.count('*(u64 *)arg')==1
    initial=initial.replace('*(u64 *)arg','initial_target').replace('current->pid','caller')
    branch=re.search(r'if \(exit_reason == SMC_EXIT_PREEMPTED\) \{(.*?)\} else if \(exit_reason == SMC_EXIT_NORMAL\)',body,re.S)
    assert branch
    preempt='if (exit_reason == SMC_EXIT_PREEMPTED) {'+branch[1].replace('current->pid','caller')+'}'
    assert len(re.findall(r'asm volatile\(.*?\);',body,re.S))==1
    legacy=out/'legacy-shadow-start.h'
    legacy.write_text('static u64 legacy_shadow_start(u64 initial_target,u64 caller,smc_cmd_ret_t *out) {\n'+initial+
        '\ndo {\n'+preempt+'\nisb();wmb();\nlegacy_smp_enter(x0,x1,x2,x3,x4,&ret,&exit_reason,&ta,&target);\n'+
        'isb();wmb();\n} while(exit_reason==SMC_EXIT_PREEMPTED);\n'+
        'out->exit=exit_reason;out->ta=ta;out->target=target;return ret;\n}\n')
    prior=ROOT/'reports/kernel-ack-trustedcore-smc-tests.json'
    for name,digest in json.loads(prior.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    fixture=WORK/'tee-port/smc-tests';tee=ROOT/'device/huawei/lya/ack/tee'
    source=tee/'lya-trustedcore-smc.c';test=ROOT/'scripts/tests/ack-trustedcore-shadow-start-test.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-I'+str(fixture/'include'),'-I'+str(fixture),'-I'+str(out),'-I'+str(tee),
        '-I'+str(ROOT/'scripts/tests/trustedcore-include'),str(test),str(source),'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    expected='TRUSTEDCORE_SHADOW_START_PASS original_cases=96 fault_paths=4 invalid_paths=2'
    assert run.stdout.splitlines()[-1]==expected,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),vendor,legacy,prior,test,ROOT/'scripts/tests/ack-trustedcore-smc-test.c',source,tee/'lya-trustedcore-smc.h']
    report=dict(status='raw_shadow_start_and_preemption_frames_match_vendor_fragments_host',output=expected,
        original_cases=96,fault_paths=4,invalid_paths=2,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},sanitizers=['address','undefined','leak'],
        firmware_calls_made=False,hardware_tested=False,
        limits=['Oracle extracts initial register declarations and preemption assignments from shadow_thread_fn; it is not the full shadow thread.',
                'Existing generic SMC oracle/regression remains unchanged; dedicated raw START_SHADOW supplies initial x4 target explicitly.',
                'Peer values are synthetic. Power, idle/probe loops, agents and native asynchronous shadow lifetime remain to be connected.',
                'No automatic firmware call, IRQ activation or full Shadow/FIQ execution proof is installed.'])
    (ROOT/'reports/kernel-ack-trustedcore-shadow-start-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_SHADOW_START_HOST_PASS')


if __name__=='__main__':main()
