#!/usr/bin/env python3
"""Verify declared AIDL thermal HAL, real telemetry and a bounded kernel-emulation callback cycle."""
import argparse,hashlib,json,re,subprocess,time
from pathlib import Path
from verify_ack_ufs_resources_device import build_id
ROOT=Path(__file__).resolve().parents[1]
SERIAL='LYA-ACK-ANDROID17'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def shell(text,timeout=30):
    return subprocess.run(['adb','-s',SERIAL,'shell','-T','/system/bin/nsenter','-t','1','-m','--','/system/bin/sh'],input=text,text=True,capture_output=True,check=True,timeout=timeout).stdout

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ['device-report','image-manifest','client-report','work-dir','output']:parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--normal-only',action='store_true')
    args=parser.parse_args();args.work_dir.mkdir(parents=True,exist_ok=False)
    trial=json.loads(args.device_report.read_text());image=json.loads(args.image_manifest.read_text());client=json.loads(args.client_report.read_text())
    assert trial['status']=='handoff_and_diagnostic_profile_verified'
    assert trial['thermal_hal_image_profile']['vendor_sha256']==image['vendor_sha256']
    for p,digest in image['inputs'].items():assert sha(ROOT/p)==digest,p
    for p,digest in client['inputs'].items():assert sha(ROOT/p)==digest,p
    assert sha(ROOT/client['binary'])==client['binary_sha256']
    assert shell('id -u').strip()=='0';assert shell('cat /proc/sys/kernel/random/boot_id').strip()==trial['boot_id']
    notes=subprocess.run(['adb','-s',SERIAL,'exec-out','cat','/sys/kernel/notes'],capture_output=True,check=True,timeout=20).stdout
    assert build_id(notes)==trial['kernel_build_id'] and shell('cat /proc/sys/kernel/tainted').strip()=='0'
    assert shell('sha256sum /vendor/bin/hw/android.hardware.thermal-service.lya').split()[0]==image['files']['/bin/hw/android.hardware.thermal-service.lya']['sha256']
    framework=shell('dumpsys thermalservice');(args.work_dir/'framework-before.txt').write_text(framework)
    assert 'HAL Ready: true' in framework and 'ThermalHAL AIDL 3  connected: yes' in framework
    process=shell('ps -AZ | grep android.hardware.thermal-service.lya');(args.work_dir/'process.txt').write_text(process)
    assert 'u:r:hal_thermal_default:s0' in process and 'system' in process
    zones={}
    for line in shell('for z in /sys/class/thermal/thermal_zone*; do echo "$z $(cat $z/type)"; done').splitlines():
        path,name=line.split();zones[name]=path
    assert all(name in zones for name in ['cluster0','cluster1','gpu','battery'])
    baseline={}
    for line in shell('for p in /sys/devices/system/cpu/cpufreq/policy*; do echo "$p $(cat $p/scaling_max_freq)"; done').splitlines():
        path,value=line.split();baseline[path]=int(value)
    assert len(baseline)==3
    remote='/data/local/tmp/lya-thermal-hal-client-v2'
    subprocess.run(['adb','-s',SERIAL,'push',str(ROOT/client['binary']),remote],capture_output=True,check=True,timeout=20)
    query=shell('chmod 0755 '+remote+'\n'+remote+'\n');(args.work_dir/'binder-query.txt').write_text(query)
    assert 'THERMAL_BINDER_QUERY_PASS' in query
    values={name:float(value)for name,value in re.findall(r'^TEMPERATURE (\w+) value=([\d.]+) severity=0$',query,re.M)}
    assert values.keys()=={'cluster0','cluster1','gpu','battery'}
    readings={name:int(shell('cat '+zones[name]+'/temp').strip())/1000 for name in values}
    assert all(abs(values[name]-readings[name])<=5 for name in values),(values,readings)
    if args.normal_only:
        health=shell('set -e\ntest ! -e /sys/bus/platform/devices/battery-power/diagnostic_charge_temperature\nfor z in /sys/class/thermal/thermal_zone*; do test ! -e "$z/emul_temp"; done\ncat /sys/bus/platform/devices/battery-power/sample /sys/bus/platform/devices/lya-gpu-power/thermal_state /proc/sys/kernel/tainted\nsha256sum /dev/block/sdd40 /dev/block/sdd42\ncmd power set-wakelock list\n')
        (args.work_dir/'normal-health.txt').write_text(health)
        assert 'control_faulted=0 control_current_ma=400 monitor_awake=1' in health
        assert 'enabled=1 faulted=0 cooling_state=0' in health
        assert '\n0\n' in health and 'held=true' not in health
        assert '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689' in health
        assert '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25' in health
        labels=shell('ls -Zd /sys/class/thermal /sys/class/thermal/thermal_zone*/temp /sys/class/thermal/thermal_zone*/type /sys/class/thermal/cooling_device*/cur_state')
        (args.work_dir/'thermal-labels.txt').write_text(labels)
        assert all('u:object_r:sysfs_thermal:s0' in line for line in labels.splitlines())
        dmesg=shell('dmesg');(args.work_dir/'dmesg.txt').write_text(dmesg)
        denials=[line for line in dmesg.splitlines() if 'avc:' in line and 'denied' in line and 'scontext=u:r:hal_thermal_default:s0' in line]
        assert not denials,denials
        report={key:trial[key]for key in ['boot_id','kernel_build_id','kernel_sha256']}
        report.update(status='normal_build_android_thermal_hal_real_binder_telemetry_and_narrow_read_policy_verified',
                      framework_hal_ready=True,real_vendor_binder_transactions=True,thermal_emulation_compiled=False,
                      thermal_labels_verified=True,hal_selinux_denials=[],whole_system_enforcing_tested=False,
                      selinux='Existing permissive diagnostic profile; thermal HAL read paths require no additional denials.',
                      taint=0,initial_hal_celsius=values,kernel_celsius=readings,
                      inputs={str(q.resolve().relative_to(ROOT)):sha(q)for q in [Path(__file__).resolve(),args.device_report,args.image_manifest,args.client_report]},
                      evidence={str(q.resolve().relative_to(ROOT)):sha(q)for q in args.work_dir.iterdir()if q.is_file()})
        args.output.write_text(json.dumps(report,indent=2)+'\n');print('THERMAL_HAL_NORMAL_BUILD_AND_READ_POLICY_DEVICE_PASS');return
    log='/data/local/tmp/lya-thermal-binder-watch-'+trial['boot_id']+'.log'
    snapshots=[]
    def snapshot(label):
        data=shell('set -e\ndumpsys thermalservice\nfor p in /sys/devices/system/cpu/cpufreq/policy*; do echo "CPU_POLICY $p $(cat $p/scaling_max_freq)"; done\ncat /sys/bus/platform/devices/lya-gpu-power/thermal_state /sys/bus/platform/devices/battery-power/sample\n')
        (args.work_dir/(label+'.txt')).write_text(data);snapshots.append(label)
        return data
    try:
        shell('test -w '+zones['cluster0']+'/emul_temp')
        shell('nohup '+remote+' --watch </dev/null >'+log+' 2>&1 &\necho CLIENT_PID=$!')
        for unused in range(15):
            observed=shell('cat '+log)
            if 'THERMAL_BINDER_WATCH_READY' in observed:break
            time.sleep(0.2)
        assert 'THERMAL_BINDER_WATCH_READY' in observed
        shell('echo 72000 > '+zones['cluster0']+'/emul_temp')
        time.sleep(3)
        hot=snapshot('hot')
        caps={p:int(v)for p,v in re.findall(r'^CPU_POLICY (\S+) (\d+)$',hot,re.M)}
        assert all(caps[p]<baseline[p]for p in baseline),caps
        assert 'cooling_state=1' in hot and 'target_khz=139000' in hot
        assert re.search(r'Temperature\{mValue=72\.0, mType=0, mName=cluster0, mStatus=2}',hot)
        shell('echo 68000 > '+zones['cluster0']+'/emul_temp');time.sleep(2)
        hold=snapshot('hysteresis')
        assert re.search(r'Temperature\{mValue=68\.0, mType=0, mName=cluster0, mStatus=2}',hold)
        assert 'cooling_state=1' in hold
        shell('echo 64000 > '+zones['cluster0']+'/emul_temp');time.sleep(3)
        recovered=snapshot('recovered')
        assert re.search(r'Temperature\{mValue=64\.0, mType=0, mName=cluster0, mStatus=0}',recovered)
        assert 'cooling_state=0' in recovered and 'target_khz=208000' in recovered
        caps={p:int(v)for p,v in re.findall(r'^CPU_POLICY (\S+) (\d+)$',recovered,re.M)}
        assert caps==baseline,caps
        observed=shell('cat '+log);(args.work_dir/'binder-callbacks.txt').write_text(observed)
        assert 'THERMAL_BINDER_WATCH_RESULT=1' in observed
    finally:
        if shell('cat /proc/sys/kernel/random/boot_id').strip()==trial['boot_id']:
            shell('echo 0 > '+zones['cluster0']+'/emul_temp')
    final=snapshot('final')
    identity=shell('cat /proc/sys/kernel/random/boot_id /proc/sys/kernel/tainted\nsha256sum /dev/block/sdd40 /dev/block/sdd42\ncmd power set-wakelock list\n')
    (args.work_dir/'final-identity.txt').write_text(identity)
    assert identity.splitlines()[:2]==[trial['boot_id'],'0'] and 'held=true' not in identity
    assert '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689' in identity
    assert '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25' in identity
    assert 'control_faulted=0 control_current_ma=400 monitor_awake=1' in final
    report={k:trial[k]for k in ['boot_id','kernel_build_id','kernel_sha256']}
    report.update(status='android_framework_aidl_v3_real_telemetry_and_cpu_gpu_callback_recovery_verified',framework_hal_ready=True,
                  real_vendor_binder_transactions=True,thermal_emulation_used=True,real_overtemperature_tested=False,
                  kernel_emulation_cleared=True,cpu_all_three_policies_capped_and_recovered=True,gpu_capped_and_recovered=True,
                  android_framework_cached_severity_hysteresis_verified=True,callback_cpu_type_filter_verified=True,
                  callback_gpu_cooling_filter_verified=True,taint=0,selinux='Permissive diagnostic profile; enforcing qualification remains open.',
                  initial_hal_celsius=values,kernel_celsius=readings,snapshots=snapshots,
                  inputs={str(p.resolve().relative_to(ROOT)):sha(p)for p in [Path(__file__).resolve(),args.device_report,args.image_manifest,args.client_report]},
                  evidence={str(p.resolve().relative_to(ROOT)):sha(p)for p in args.work_dir.iterdir()if p.is_file()})
    args.output.write_text(json.dumps(report,indent=2)+'\n');print('THERMAL_FRAMEWORK_AND_BINDER_CALLBACK_DEVICE_PASS')
if __name__=='__main__':main()
