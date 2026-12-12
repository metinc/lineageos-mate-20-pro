#!/usr/bin/env python3
"""Verify normal EOC-aware charge control; do not claim physical termination."""
import argparse,hashlib,json,subprocess
from pathlib import Path
from verify_ack_ufs_resources_device import build_id
ROOT=Path(__file__).resolve().parents[1];SERIAL='LYA-ACK-ANDROID17'
def sha(p):
 with p.open('rb')as f:return hashlib.file_digest(f,'sha256').hexdigest()
def shell(text):return subprocess.run(['adb','-s',SERIAL,'shell','-T','/system/bin/nsenter','-t','1','-m','--','/system/bin/sh'],input=text,text=True,capture_output=True,check=True,timeout=30).stdout
def main():
 parser=argparse.ArgumentParser(description=__doc__)
 for name in ['device-report','build-manifest','screen-off-report','work-dir','output']:parser.add_argument('--'+name,type=Path,required=True)
 args=parser.parse_args();args.work_dir.mkdir(parents=True,exist_ok=False)
 trial=json.loads(args.device_report.read_text());build=json.loads(args.build_manifest.read_text());screen=json.loads(args.screen_off_report.read_text())
 assert trial['status']=='handoff_and_diagnostic_profile_verified'
 assert build['image_sha256']==trial['kernel_sha256'] and screen['boot_id']==trial['boot_id']
 assert screen['kernel_build_id']==trial['kernel_build_id'] and screen['taint']==0
 assert screen['status']=='normal_build_screen_off_usb_charging_without_shell_wakelock_verified'
 battery=build['unified_inputs']['battery'];assert battery['settings']['termination_current_ua']==160000
 for p,digest in battery['inputs'].items():assert sha(ROOT/p)==digest,p
 header=ROOT/'device/huawei/lya/ack/battery/lya-charge-termination.h'
 assert battery['files']['drivers/soc/hisilicon/lya-charge-termination.h']['staged']==sha(header)
 assert shell('id -u').strip()=='0' and shell('cat /proc/sys/kernel/random/boot_id').strip()==trial['boot_id']
 notes=subprocess.run(['adb','-s',SERIAL,'exec-out','cat','/sys/kernel/notes'],capture_output=True,check=True,timeout=20).stdout
 assert build_id(notes)==trial['kernel_build_id']
 samples_path=next(ROOT/p for p in screen['evidence']if p.endswith('/samples.jsonl'))
 assert sha(samples_path)==screen['evidence'][str(samples_path.relative_to(ROOT))]
 samples=[json.loads(line)for line in samples_path.read_text().splitlines()]
 assert len(samples)==46
 for observed in samples:
  sample=observed['sample'];regs=observed['registers']
  # All observations are below the actual CV qualification point. A hardware
  # taper/DONE transition must be tested separately near 4.40V, never inferred.
  assert sample['voltage_uv']<4380000 and sample['phase']!=3
  assert sample['eoc_armed']==sample['eoc_qualifying']==regs['termination_enabled']==0
  assert sample['control_faulted']==0 and sample['control_current_ma']==400
 client_path=ROOT/'reports/ack-thermal-hal-client-build-v2.json';client=json.loads(client_path.read_text())
 remote='/data/local/tmp/lya-thermal-hal-client-v2'
 assert shell('sha256sum '+remote).split()[0]==client['binary_sha256']
 query=shell(remote);(args.work_dir/'thermal-binder.txt').write_text(query);assert 'THERMAL_BINDER_QUERY_PASS' in query
 state=shell('set -e\ncat /sys/bus/platform/devices/battery-power/sample /sys/bus/i2c/devices/1-006b/configuration /sys/bus/platform/devices/lya-gpu-power/thermal_state /sys/devices/system/cpu/online /proc/sys/kernel/tainted\ndumpsys battery\ndumpsys thermalservice\nsha256sum /dev/block/sdd40 /dev/block/sdd42\ncmd power set-wakelock list\ntest ! -e /sys/bus/platform/devices/battery-power/diagnostic_charge_temperature\n')
 (args.work_dir/'normal-final.txt').write_text(state)
 assert 'eoc_armed=0 eoc_qualifying=0' in state and 'control_faulted=0 control_current_ma=400 monitor_awake=1' in state
 assert 'enabled=1 faulted=0 cooling_state=0' in state and '\n0-7\n0\n' in state
 assert 'HAL Ready: true' in state and 'ThermalHAL AIDL 3  connected: yes' in state and 'held=true' not in state
 assert '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689' in state
 assert '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25' in state
 report={k:trial[k]for k in ['boot_id','kernel_build_id','kernel_sha256']}
 report.update(status='normal_unified_eoc_current_qualification_build_and_screen_off_charging_verified',
               physical_full_charge_termination_tested=False,physical_recharge_tested=False,
               installed_termination_current_ua=160000,qualification_seconds=30,
               below_cv_samples_keep_eoc_disabled=True,samples=len(samples),
               last30_mean_current_into_battery_ua=screen['last30_mean_current_into_battery_ua'],
               inhibit_auto_recovery_verified=True,thermal_hal_real_binder_query_passed=True,
               thermal_emulation_compiled=False,taint=0,
               inputs={str(p.resolve().relative_to(ROOT)):sha(p)for p in [Path(__file__).resolve(),args.device_report,args.build_manifest,args.screen_off_report,client_path]},
               evidence={str(p.resolve().relative_to(ROOT)):sha(p)for p in args.work_dir.iterdir()if p.is_file()})
 args.output.write_text(json.dumps(report,indent=2)+'\n');print('EOC_NORMAL_BUILD_AND_SCREEN_OFF_CHARGING_DEVICE_PASS')
if __name__=='__main__':main()
