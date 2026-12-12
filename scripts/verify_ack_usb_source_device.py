#!/usr/bin/env python3
"""Verify one supervised live source rescan on an identified Android trial."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

from verify_ack_ufs_resources_device import build_id

ROOT=Path(__file__).resolve().parents[1]
SERIAL='LYA-ACK-ANDROID17'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def shell(script, timeout=30):
    return subprocess.run(['adb','-s',SERIAL,'shell','-T','/system/bin/nsenter','-t','1','-m','--','/system/bin/sh'],input=script,text=True,capture_output=True,check=True,timeout=timeout).stdout


def state(line):
    return dict(item.split('=',1) for item in line.split())


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--work-dir',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--require-vbus-irqs',action='store_true')
    args=parser.parse_args()
    assert not args.work_dir.exists(),'Preserve evidence: use a fresh directory'
    args.work_dir.mkdir(parents=True)
    trial=json.loads(args.device_report.read_text());manifest=json.loads(args.manifest.read_text())
    assert trial['status']=='handoff_and_diagnostic_profile_verified'
    assert manifest['image_sha256']==trial['kernel_sha256']
    assert manifest['unified_inputs']['display']['usb_source_managed']
    for name,digest in manifest['unified_inputs']['display']['inputs'].items():
        assert sha(ROOT/name)==digest,name
    assert shell('id -u').strip()=='0'
    assert shell('cat /proc/sys/kernel/random/boot_id').strip()==trial['boot_id']
    notes=subprocess.run(['adb','-s',SERIAL,'exec-out','cat','/sys/kernel/notes'],capture_output=True,check=True,timeout=20).stdout
    assert build_id(notes)==trial['kernel_build_id']
    assert 'held=true' not in shell('cmd power set-wakelock list')
    initial=state(shell('cat /sys/bus/platform/devices/usb2-dwc3/source_state').strip())
    assert all(initial[k]==v for k,v in {'managed':'1','kind':'1','present':'1','data':'1','fault':'0','pm':'0','stopping':'0'}.items()),initial
    vbus=None
    if args.require_vbus_irqs:
        vbus=state(shell('cat /sys/bus/platform/devices/pmic-powerkey/vbus_state').strip())
        interrupts=shell('cat /proc/interrupts')
        (args.work_dir/'interrupts-before.txt').write_text(interrupts)
        assert vbus['enabled']=='1' and initial['irq_epoch']==initial['seen_epoch']==vbus['epoch']
        assert 'lya-vbus-connect' in interrupts and 'lya-vbus-disconnect' in interrupts
    probe=ROOT/'scripts/ack_usb_source_rescan_test.sh'
    remote='/data/local/tmp/lya-source-rescan-test.sh'
    logfile='/data/local/tmp/lya-source-rescan-test-'+trial['boot_id']+'.log'
    subprocess.run(['adb','-s',SERIAL,'push',str(probe),remote],capture_output=True,check=True,timeout=20)
    shell(f'nohup /system/bin/sh {remote} {trial["boot_id"]} {hashlib.sha256(notes).hexdigest()} </dev/null >{logfile} 2>&1 &\necho PROBE_PID=$!')
    log=''
    deadline=time.monotonic()+40
    while time.monotonic()<deadline:
        try:
            log=shell('cat '+logfile,timeout=5)
            if 'RESCAN_RESULT=' in log:
                break
        except (subprocess.CalledProcessError,subprocess.TimeoutExpired):
            pass
        time.sleep(1)
    (args.work_dir/'observer.log').write_text(log)
    match=re.search(r'^EVIDENCE_DIR=(/data/local/tmp/lya-source-rescan-[a-z0-9-]+)$',log,re.M)
    assert match,'Missing observer evidence directory'
    evidence=args.work_dir/'device'
    subprocess.run(['adb','-s',SERIAL,'pull',match[1],str(evidence)],capture_output=True,check=True,timeout=30)
    assert (evidence/'result.txt').read_text().strip()=='0',log
    before=(evidence/'before.txt').read_text();after=(evidence/'after.txt').read_text()
    a=state(after.splitlines()[0]);b=state(before.splitlines()[0])
    assert int(a['generation'])==int(b['generation'])+1
    assert all(a[k]==v for k,v in {'managed':'1','kind':'1','present':'1','data':'1','fault':'0','pm':'0','stopping':'0'}.items()),a
    assert not int(a['stopped_dctl'],16)&(1<<31) and int(a['stopped_dsts'],16)&(1<<22)
    assert 'control_faulted=0 control_current_ma=400 monitor_awake=1' in after
    assert 'input_code=2 charge_enabled=1 charge_ma=400 voltage_mv=4400' in after
    assert before.splitlines()[-1]=='1' and after.splitlines()[-2:]==['1','0']
    assert 'held=false, refCount=0' in (evidence/'wakelock-release.txt').read_text()
    final=shell('set -e\ncat /proc/sys/kernel/random/boot_id\ncat /proc/sys/kernel/tainted\ncat /sys/bus/platform/devices/lya-gpu-power/thermal_state\ncat /sys/devices/system/cpu/online\nsha256sum /dev/block/sdd40 /dev/block/sdd42\ncmd power set-wakelock list\n')
    (args.work_dir/'final-health.txt').write_text(final)
    assert final.splitlines()[:2]==[trial['boot_id'],'0']
    assert 'enabled=1 faulted=0' in final and '\n0-7\n' in final
    assert '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689  /dev/block/sdd40' in final
    assert '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25  /dev/block/sdd42' in final
    assert 'held=true' not in final
    if args.require_vbus_irqs:
        vbus_after=state(shell('cat /sys/bus/platform/devices/pmic-powerkey/vbus_state').strip())
        assert a['irq_epoch']==a['seen_epoch']==vbus_after['epoch']==vbus['epoch']
    report={'vbus_irq_provider':vbus,'vbus_irq_delivery_tested':False,'vbus_attach_wake_tested':False,
            'status':'live_sdp_rescan_controller_halt_rebind_and_charge_recovery_verified',
            'boot_id':trial['boot_id'],'kernel_build_id':trial['kernel_build_id'],'kernel_sha256':trial['kernel_sha256'],
            'source_before':b,'source_after':a,'charger_after':after.splitlines()[1:3],
            'rebind_after_suspend_preserved':True,'temporary_wakelock_released':True,'taint':0,
            'physical_cable_changed':False,'dcp_hardware_tested':False,'pm_hardware_tested':False,
            'inputs':{str(p.resolve().relative_to(ROOT)):sha(p) for p in [Path(__file__).resolve(),probe,args.device_report,args.manifest]},
            'evidence':{str(p.resolve().relative_to(ROOT)):sha(p) for p in sorted(args.work_dir.rglob('*')) if p.is_file()}}
    args.output.write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_USB_SOURCE_RESCAN_DEVICE_PASS',trial['kernel_build_id'])


if __name__=='__main__':main()
