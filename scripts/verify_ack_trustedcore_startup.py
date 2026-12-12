#!/usr/bin/env python3
"""Exercise composed bootstrap/cache/lifetime flow with synthetic firmware."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from sync_ack_build import ROOT, WORK


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def extract(text,name):
    match=re.search(r'^LYA_TC_CFC_TEXT_FN int '+name+r'\([^;]*?\)\s*\{',text,re.M)
    assert match,name
    opening=text.index('{',match.start());end,depth=opening+1,1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[match.start():end]


def main():
    fixture_headers = ROOT / 'scripts/tests/trustedcore-include'
    out=WORK/'tee-port/startup-tests';out.mkdir(parents=True,exist_ok=True)
    tee=ROOT/'device/huawei/lya/ack/tee'
    cfc=tee/'lya-trustedcore-cfc.c'
    binding=out/'cfc-binding.inc'
    binding.write_text('\n'.join(extract(cfc.read_text(),n) for n in ['lya_tc_cfc_ready','lya_tc_cfc_startup_ready','lya_tc_cfc_bind_bootstrap'])+'\n')
    fixtures=WORK/'tee-port/bootstrap-tests/bootstrap-fixtures.h'
    old=json.loads((ROOT/'reports/kernel-ack-trustedcore-bootstrap-tests.json').read_text())
    assert sha(fixtures)==old['inputs'][str(fixtures.relative_to(ROOT))]
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True);(inc/'asm').mkdir(exist_ok=True)
    shims={
        'linux/types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t __u8; typedef uint32_t __u32; typedef uint64_t __u64; typedef uint32_t u32; typedef uint64_t u64;\n',
        'linux/errno.h':'#include <asm-generic/errno.h>\n#define EPROBE_DEFER 517\n',
        'linux/mutex.h':'#pragma once\nstruct mutex { int unused; };\n',
        'linux/string.h':'#include <string.h>\nvoid memzero_explicit(void *,size_t);\n',
        'linux/crc32.h':'#include <stddef.h>\n#include <linux/types.h>\nu32 crc32_le(u32,const void *,size_t);\n',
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
    for name,data in shims.items():(inc/name).write_text(data)
    production=[tee/n for n in ['lya-trustedcore-startup.c','lya-trustedcore-bootstrap.c','lya-trustedcore-smc.c']]
    test=ROOT/'scripts/tests/ack-trustedcore-startup-test.c';binary=out/'test'
    command=['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
        '-fsanitize=address,undefined','-fno-pie','-no-pie','-I'+str(fixture_headers),'-I'+str(inc),'-I'+str(out),
        '-I'+str(fixtures.parent),'-I'+str(tee),str(test),*[str(p) for p in production],'-o',str(binary)]
    subprocess.run(command,check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,
        env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    (out/'host.log').write_text(run.stdout+run.stderr)
    assert run.stdout.strip()=='TRUSTEDCORE_STARTUP_PASS complete_paths=1 retained_and_unpublished_failures=18 invalid_cases=4',run.stdout
    assert not run.stderr,run.stderr
    inputs=[Path(__file__),test,cfc,binding,fixtures,ROOT/'reports/kernel-ack-trustedcore-bootstrap-tests.json',
            *production,*[tee/n for n in ['lya-trustedcore-startup.h','lya-trustedcore-bootstrap.h','lya-trustedcore-abi.h','lya-trustedcore-smc.h']],
            *[inc/n for n in shims]]
    inputs.extend(sorted(fixture_headers.glob('linux/*.h')))
    inputs.append(tee / 'lya-trustedcore-cpu0.h')
    report=dict(status='composed_startup_cache_order_binding_and_page_lifetime_passed_host',
        output=run.stdout.strip(),complete_paths=1,retained_and_unpublished_failures=18,invalid_cases=4,
        successful_callback_order='describe,ready,allocate,clean_code,clean_rules,clean_queue,SMC,invalidate_queue,clean_wiped_queue,bind_CFC',
        actual_production_components=['startup coordinator','bootstrap codec','SMC config retry engine','CFC readiness/binding functions'],
        sanitizers=['address','undefined','leak'],
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},hardware_tested=False,firmware_calls_made=False,
        limits=['Host CFC anchors and firmware/root replies are synthetic and never linked into the phone kernel.',
                'Native allocation, __pa_symbol, workqueue and PoC cache instructions need full-kernel verification; host callbacks only check their required order.',
                'Only pre-publication failures free a page. Post-publication failures keep it and erase only the private root copy when shared memory is uncertain.',
                'Synthetic peers are explicitly torn down after assertions; production exposes no release path for a published queue.',
                'Real client markers/rules, session crypto and user/IRQ/agent transport remain required before hardware activation.'])
    (ROOT/'reports/kernel-ack-trustedcore-startup-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_STARTUP_COMPOSITION_HOST_PASS')


if __name__=='__main__':main()
