#!/usr/bin/env python3
"""Compare notification wire ownership to Huawei and record measured GIC routing."""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_bootstrap import function
from verify_ack_trustedcore_abi import VENDOR
from collect_lya_usb_reference import fdt_nodes


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/notify-tests';out.mkdir(parents=True,exist_ok=True)
    vendor=VENDOR/'tz_spi_notify.c';constants=VENDOR/'teek_client_constants.h'
    assert sha(vendor)=='387a83e4c10a4b70f395721a751d93f1f90663599383d80658ce2314a24a5beb'
    assert sha(constants)=='414fdac62b97cdf96177aeac35666bae9d018239440e1c17a84a08c19481d293'
    assert 'GLOBAL_CMD_ID_REGISTER_NOTIFY_MEMORY = 0x8' in constants.read_text(encoding='latin1')
    text=vendor.read_text();start=text.index('struct TEEC_timer_property {');stop=text.index('static struct notify_data_struct *g_notify_data;')
    legacy=out/'legacy-notify.h'
    legacy.write_text(text[start:stop]+'\nstatic struct notify_data_struct *g_notify_data;\n'+
        function(text,'get_notify_data_entry')+'\n'+function(text,'TC_NS_register_notify_data_memery')+'\n')
    dt=WORK/'tee-port/reference-live.dtb';nodes=fdt_nodes(dt.read_bytes())
    assert nodes['/trusted_core']['compatible']==b'trusted_core\0'
    assert struct.unpack('>III',nodes['/trusted_core']['interrupts'])==(0,344,4)
    parent=nodes['/']['interrupt-parent'];gic=[(name,n) for name,n in nodes.items() if n.get('phandle')==parent]
    assert len(gic)==1 and gic[0][1]['compatible']==b'arm,gic-v3\0'
    assert gic[0][1]['#interrupt-cells']==struct.pack('>I',3)
    irq_file=out/'reference-irq.txt';irq_lines=irq_file.read_text().splitlines()
    assert irq_lines[0]=='1' and irq_lines[1]=='4.9.148-lya-diag-20261108+'
    irq_match=re.fullmatch(r'\s*(\d+):\s+(?:\d+\s+){8}GICv3\s+376\s+Level\s+tc_ns_client',irq_lines[3])
    assert irq_match,irq_lines
    prior=ROOT/'reports/kernel-ack-trustedcore-mailbox-tests.json'
    for name,digest in json.loads(prior.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True);(inc/'asm').mkdir(exist_ok=True)
    shims={
        'linux/atomic.h':'#include <linux/types.h>\n#define READ_ONCE(x) __atomic_load_n(&(x),__ATOMIC_RELAXED)\n#define WRITE_ONCE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELAXED)\n#define xchg(p,v) __atomic_exchange_n((p),(v),__ATOMIC_ACQ_REL)\n',
        'asm/barrier.h':'void model_notify_barrier(void);\n#define smp_mb() model_notify_barrier()\n',
        'linux/string.h':'#include <string.h>\nvoid memzero_explicit(void *,size_t);\n',
    }
    for name,value in shims.items():(inc/name).write_text(value)
    tee=ROOT/'device/huawei/lya/ack/tee';fixture=WORK/'tee-port/mailbox-tests'
    source=tee/'lya-trustedcore-notify.c';test=ROOT/'scripts/tests/ack-trustedcore-notify-test.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-I'+str(inc),'-I'+str(fixture/'include'),'-I'+str(out),'-I'+str(fixture),'-I'+str(tee),
        str(test),str(source),str(tee/'lya-trustedcore-mailbox.c'),str(tee/'lya-trustedcore-mailbox-native.c'),'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    expected='TRUSTEDCORE_NOTIFY_PASS original_registrations=16 original_events=280 fixed_slots=2 missed_masks=4 ownership_faults=7'
    assert run.stdout.splitlines()[-1]==expected,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),vendor,constants,legacy,dt,irq_file,prior,test,ROOT/'scripts/tests/ack-trustedcore-mailbox-test.c',
        source,tee/'lya-trustedcore-notify.h',tee/'lya-trustedcore-mailbox.h',*[inc/n for n in shims]]
    report=dict(status='notification_registration_and_entry_ownership_match_original_host',
        output=expected,original_registrations=16,original_events=280,fixed_slots=2,missed_masks=4,ownership_faults=7,
        reference_irq=dict(node='/trusted_core',controller=gic[0][0],type='GIC_SPI',spi=344,intid=376,flags=4,linux_irq=int(irq_match[1]),
                           kernel=irq_lines[1],boot_id=irq_lines[2]),
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},sanitizers=['address','undefined','leak'],
        firmware_calls_made=False,hardware_tested=False,
        limits=['Stored public reference DT is checked; no IRQ is requested or enabled and no firmware command is sent.',
                'Original readers and registration run against synthetic shared pages and physical addresses.',
                'Fixed timers, shadow/fiq scheduling, actual waiters, missed broadcast dispatch and native IRQ handling remain to be connected.',
                'Copied events and missed masks remain private until handled; faults retain them and published memory until reboot.'])
    (ROOT/'reports/kernel-ack-trustedcore-notify-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_NOTIFY_HOST_PASS')


if __name__=='__main__':main()
