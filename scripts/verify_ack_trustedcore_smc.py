#!/usr/bin/env python3
"""Compare SMC frames/resumption to the pinned original C control flow.

Inline asm is replaced only in the host oracle. The production source uses
ACK's real arm_smccc_smc; its backend is exercised with a synthetic host peer.
No phone, firmware call, private resume value or session key is read.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import PINNED, VENDOR, structure
from verify_ack_trustedcore_bootstrap import function


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    fixture_headers = ROOT / 'scripts/tests/trustedcore-include'
    out=WORK/'tee-port/smc-tests';out.mkdir(parents=True,exist_ok=True)
    source=VENDOR/'smc_smp.c';wire=VENDOR/'teek_ns_client.h'
    assert sha(source)==PINNED['smc_smp.c'] and sha(wire)==PINNED['teek_ns_client.h']
    text=source.read_text();header=wire.read_text(encoding='latin1')
    assert re.search(r'^#define TSP_REQUEST\s+0xB2000008$',header,re.M)
    assert re.search(r'^#define TSP_CRASH\s+0xB200000B$',header,re.M)
    enum=structure(text,r'(enum smc_ops_exit \{.*?\};)')
    result_type=structure(text,r'(typedef struct smc_cmd_ret \{.*?\} smc_cmd_ret_t;)')
    fill=function(text,'secret_fill');smp=function(text,'smp_smc_send')
    assert len(re.findall(r'asm volatile\(.*?\);',smp,re.S))==1
    smp=re.sub(r'asm volatile\(.*?\);','legacy_smp_enter(x0,x1,x2,x3,x4,&ret,&exit_reason,&ta,&target);',smp,flags=re.S)
    raw=text[text.index('int raw_smc_send('):text.index('\nvoid siq_dump(')].strip()
    assert raw.endswith('}') and len(re.findall(r'asm volatile\(.*?\);',raw,re.S))==1
    raw=re.sub(r'asm volatile\(.*?\);','x0 = legacy_raw_enter(x0,x1,x2,x3);',raw,flags=re.S)
    raw,count=re.subn(r'register u64 (x[0-3]) asm\("x[0-3]"\)',r'u64 \1',raw)
    assert count==4
    (out/'legacy-smc.h').write_text(enum+'\n'+result_type+'\n'+fill+'\n'+smp+'\n'+raw+'\n')
    include=out/'include';(include/'linux').mkdir(parents=True,exist_ok=True);(include/'asm').mkdir(exist_ok=True)
    shims={
        'linux/types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint32_t u32; typedef uint64_t u64;\n',
        'linux/errno.h':'#include <asm-generic/errno.h>\n',
        'linux/smp.h':'#include <linux/preempt.h>\n',
        'linux/preempt.h':'#pragma once\nunsigned int model_get_cpu(void); void model_put_cpu(void);\n#define get_cpu() model_get_cpu()\n#define put_cpu() model_put_cpu()\n',
        'asm/barrier.h':'void model_barrier(int);\n#define isb() model_barrier(1)\n#define wmb() model_barrier(0)\n',
        'linux/arm-smccc.h':'''#pragma once
struct arm_smccc_res { unsigned long a0,a1,a2,a3; };
void model_smc(unsigned long,unsigned long,unsigned long,unsigned long,
               unsigned long,unsigned long,unsigned long,unsigned long,struct arm_smccc_res *);
#define arm_smccc_smc(...) model_smc(__VA_ARGS__)
''',
    }
    for name,data in shims.items():(include/name).write_text(data)
    tee=ROOT/'device/huawei/lya/ack/tee';production=tee/'lya-trustedcore-smc.c'
    test=ROOT/'scripts/tests/ack-trustedcore-smc-test.c';binary=out/'test'
    command=['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
             '-fsanitize=address,undefined','-fno-pie','-no-pie',
             '-I'+str(fixture_headers),'-I'+str(include),'-I'+str(out),'-I'+str(tee),str(test),str(production),'-o',str(binary)]
    subprocess.run(command,check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,
                       env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    (out/'host.log').write_text(run.stdout+run.stderr)
    assert run.stdout.strip()=='TRUSTEDCORE_SMC_PASS original_calls=3840 original_config=36 fault_cases=7 invalid_cases=10',run.stdout
    assert not run.stderr,run.stderr
    inputs=[Path(__file__),ROOT/'scripts/verify_ack_trustedcore_bootstrap.py',source,wire,
            production,tee/'lya-trustedcore-smc.h',test,out/'legacy-smc.h',*[include/n for n in shims]]
    inputs.extend(sorted(fixture_headers.glob('linux/*.h')))
    inputs.append(tee / 'lya-trustedcore-cpu0.h')
    report=dict(status='trustedcore_smc_frames_and_resume_match_original_host',
                output=run.stdout.strip(),original_request_cases=3840,original_config_cases=36,
                fault_cases=7,invalid_cases=10,
                sanitizers=['address','undefined','leak'],
                original_host_normalizations=['Replace the two inline asm blocks with synthetic peer calls.',
                    'Remove only the four fixed ARM64 register bindings in the host raw-call oracle.'],
                compared='Normal x0..x4 and all continuation fields plus ISB/WMB counts; raw-config x0..x3. Unspecified input registers are explicitly zeroed by the port.',
                port_differences=['Finite retry budgets fail and poison instead of looping forever.',
                    'The native backend runs secondary-CPU callers on CPU0 and keeps preemption pinned across the firmware call.',
                    'Return status remains64 bits; crash control retains the original low32-bit comparison.',
                    'Raw config also receives the before/after ISB/WMB ordering used by normal requests.',
                    'Unknown exits and crash replies fail without another request; publication lifetime remains the caller obligation.'],
                inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                hardware_tested=False,firmware_calls_made=False,
                limits=['Host entry is a synthetic peer, not a Kirin firmware emulator.',
                    'Cache/DMA synchronization, protected marker/rules registration and SECS/SPI power ownership are required before actual use.',
                    'There is no initcall, activated dispatcher, IRQ/agent service, userspace interface or full session transport.',
                    'An SMC failure/timeout does not allow freeing a possibly published queue or active slot.',
                    'No live TEE exchange, Keymaster or Android UI verification.'])
    (ROOT/'reports/kernel-ack-trustedcore-smc-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_SMC_HOST_PASS')


if __name__=='__main__':
    main()
