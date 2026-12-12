#!/usr/bin/env python3
"""Verify the measured firmware-only SECS profile and its real power owner.

Reads stored public DT/status evidence only. Firmware calls in the host test
are synthetic; no phone power/clock command is executed by this verifier.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

from collect_lya_usb_reference import fdt_nodes
from sync_ack_build import ROOT, WORK


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def extract(text,name):
    matches=list(re.finditer(r'^(?:static )?(?:int|void) '+name+r'\([^;]*?\)\s*\{',text,re.M))
    assert len(matches)==1,name
    start=matches[0].start();opening=text.index('{',start);end,depth=opening+1,1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[start:end]


def main():
    fixture_headers = ROOT / 'scripts/tests/trustedcore-include'
    out=WORK/'tee-port/secs-tests';out.mkdir(parents=True,exist_ok=True)
    vendor=ROOT/'work/kernel/source-restored'
    sources={
        'drivers/hisi/secs_power_ctrl/secs_power_ctrl.c':'ffbee9dc9b04a990453c8b53713dcd782245a0dc10832ee987f77a1b5d90c9d2',
        'include/linux/hisi/hisi_drmdriver.h':'98dd69795b692840cee871ee1217a164ccfc0d38f84690a9bac7c06a7aee71f4',
        'drivers/spi/hisi-spi-pl022.c':'49905842e0e2bfc2027d738a68e89ce7c612c34b70d96ea82400e242e866de7b',
        'drivers/spi/spi-pl022.c':'dc291a8d835dbaee1aa07496771e76c0b9149ef95c29ba58ab7da866769d4322',
    }
    for name,digest in sources.items():assert sha(vendor/name)==digest,name
    text=(vendor/'drivers/hisi/secs_power_ctrl/secs_power_ctrl.c').read_text()
    dt=out/'reference-live.dtb';nodes=fdt_nodes(dt.read_bytes());secs=nodes['/secs_power_ctrl']
    assert secs['compatible']==b'hisilicon,secs_power_ctrl\0' and 'secs-atfd-power-ctrl' in secs
    assert 'sec-s-regulator-enable' not in secs and 'secs-clk-freq-adapt' not in secs
    for n in ['/amba/spi@ffd70000','/amba/spi@fdf08000']:
        assert nodes[n]['status']==b'disabled\0' and 'smc-flag' not in nodes[n]
    status=out/'reference-spi.txt';runtime=status.read_text().replace('\0','')
    assert runtime.startswith('1\n4.9.148-lya-diag-20261108+\n')
    assert runtime.count('disabledSMC_FLAG_ABSENT')==2
    assert '/sys/class/spi_master/spi0 ABSENT' in runtime and '/sys/class/spi_master/spi1 ABSENT' in runtime
    config=WORK/'tee-port/reference.config';assert 'CONFIG_HISI_SECS_CTRL=y' in config.read_text().splitlines()
    makefile=vendor/'drivers/hisi/secs_power_ctrl/Makefile'
    assert 'obj-$(CONFIG_HISI_SECS_CTRL) += secs_power_ctrl.o' in makefile.read_text()
    spi=(vendor/'drivers/spi/spi-pl022.c').read_text();assert 'u32 spi_smc_flag[5] = {0};' in spi
    names=['hisi_secs_timer_init','hisi_secs_adjust_freq','hisi_secs_power_on','hisi_secs_power_down']
    (out/'legacy-secs.h').write_text('\n'.join(extract(text,n) for n in names)+'\n')
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True)
    shims={
        'linux/types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint32_t u32; typedef uint64_t u64; typedef int32_t s32;\n#define READ_ONCE(x) __atomic_load_n(&(x),__ATOMIC_RELAXED)\n#define WRITE_ONCE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELAXED)\n',
        'linux/errno.h':'#include <asm-generic/errno.h>\n',
        'linux/limits.h':'#include <limits.h>\n',
        'linux/mutex.h':'''#pragma once
#include <pthread.h>
struct mutex { pthread_mutex_t value; };
#define DEFINE_MUTEX(name) struct mutex name={.value=PTHREAD_MUTEX_INITIALIZER}
void model_mutex_init(struct mutex *); void model_mutex_lock(struct mutex *); void model_mutex_unlock(struct mutex *);
#define mutex_init(m) model_mutex_init(m)
#define mutex_lock(m) model_mutex_lock(m)
#define mutex_unlock(m) model_mutex_unlock(m)
''',
        'linux/arm-smccc.h':'''#pragma once
struct arm_smccc_res { unsigned long a0,a1,a2,a3; };
void model_smc(unsigned long,unsigned long,unsigned long,unsigned long,
               unsigned long,unsigned long,unsigned long,unsigned long,struct arm_smccc_res *);
#define arm_smccc_smc(...) model_smc(__VA_ARGS__)
''',
    }
    for name,data in shims.items():(inc/name).write_text(data)
    tee=ROOT/'device/huawei/lya/ack/tee';production=tee/'lya-trustedcore-secs.c'
    test=ROOT/'scripts/tests/ack-trustedcore-secs-test.c';binary=out/'test'
    command=['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
             '-fsanitize=address,undefined','-fno-pie','-no-pie','-pthread',
             '-I'+str(fixture_headers),'-I'+str(inc),'-I'+str(out),'-I'+str(tee),str(test),str(production),'-o',str(binary)]
    subprocess.run(command,check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,
                       env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    (out/'host.log').write_text(run.stdout+run.stderr)
    assert run.stdout.strip()=='TRUSTEDCORE_SECS_PASS original_sequences=32 failures=4 topology=3 concurrent_cycles=1024',run.stdout
    assert not run.stderr,run.stderr
    inputs=[Path(__file__),*[vendor/n for n in sources],makefile,config,dt,status,
            production,tee/'lya-trustedcore-secs.h',test,out/'legacy-secs.h',*[inc/n for n in shims]]
    inputs.extend(sorted(fixture_headers.glob('linux/*.h')))
    inputs.append(tee / 'lya-trustedcore-cpu0.h')
    report=dict(status='secs_firmware_profile_and_serialized_power_owner_verified_host',
                output=run.stdout.strip(),original_reference_sequences=32,original_failure_prefixes=4,
                topology_cases=3,concurrent_cycles=1024,concurrent_callers=8,
                matched_original_helpers=names,
                selected_reference_variant=dict(firmware_power=True,frequency_adaptation=False,regulator_path=False,
                    spi0='disabled_without_smc_flag_and_without_master',spi1='disabled_without_smc_flag_and_without_master'),
                spi_helper_noop_inference='SPI flags initialize to zero; both corresponding controllers are disabled, lack smc-flag and have no registered master.',
                sanitizers=['address','undefined','leak'],
                inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                firmware_commands_executed_on_phone=False,hardware_tested=False,
                port_differences=['Failed/uncertain calls poison the owner instead of leaving a count that silently bypasses the failed power-up.',
                    'Reference underflow and overflow are rejected.',
                    'CPU0 issues power transitions. Delayed work renews the secure clock once per second on an online secondary CPU for the active lease.',
                    'Held flags track confirmed steps only; poisoned state does not prove physical power-off.'],
                limits=['Stored current reference DT and read-only runtime SPI status are checked; global SPI flags are inferred from source, not read from kernel memory.',
                    'Host mutex/CPU/firmware peer model does not validate physical rails, timing or real firmware acknowledgements.',
                    'No device node, automatic initcall, power transition, frequency change, suspend/resume or live TEE activation.',
                    'The future dispatcher still needs cache ownership, actual CFC client/rules binding and session/IRQ/agent protocols.'])
    (ROOT/'reports/kernel-ack-trustedcore-secs-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_SECS_PROFILE_AND_POWER_HOST_PASS')


if __name__=='__main__':
    main()
