#!/usr/bin/env python3
"""Run the owned-cgroup probe only in an identified ACK with restored fallback."""
from lya_local import NATIVE_SERIAL
from pathlib import Path
import argparse
import datetime
import json
import subprocess
from build_ack_bpf_probe import ROOT, sha


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report',type=Path,required=True)
    parser.add_argument('--work-dir',type=Path,required=True)
    args=parser.parse_args();out=args.work_dir.resolve()
    assert out.is_relative_to(ROOT/'work') and out.is_dir()
    report_path=ROOT/'reports/kernel-ack-bpf-sockopt-device.json'
    assert not report_path.exists(),'Inspect existing device probe before another run'
    device=json.loads(args.device_report.read_text())
    assert device['reference_restored_and_ramdisk_unchanged']
    assert device['live_build_id_verified'] and device['live_dtb_verified']
    spec_path=ROOT/'reports/kernel-ack-bpf-sockopt-probe-build.json'
    spec=json.loads(spec_path.read_text())
    for name,digest in spec['inputs'].items():assert sha(ROOT/name)==digest,name
    control_path=ROOT/'reports/kernel-ack-bpf-sockopt-qemu.json'
    control=json.loads(control_path.read_text())
    assert control['status']=='qemu_owned_cgroup_socket_contract_passed'
    assert control['probe_sha256']==spec['binary']['sha256']
    for name,digest in control['inputs'].items():assert sha(ROOT/name)==digest,name
    binary=ROOT/spec['binary']['path'];assert sha(binary)==spec['binary']['sha256']
    adb=['adb','-s',NATIVE_SERIAL];remote='/data/local/tmp/lya-bpf-sockopt-probe'
    subprocess.run(adb+['push',str(binary),remote],check=True,timeout=20)
    script=f'''set -e
tb() {{ /system/bin/toybox "$@"; }}
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = {device['boot_id']} ]
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /proc/sys/net/core/bpf_jit_enable)" = 0 ]
[ "$(tb blockdev --getro /dev/sdd40)" = 1 ]
[ "$(tb blockdev --getro /dev/sdd42)" = 1 ]
[ "$(tb sha256sum {remote})" = "{spec['binary']['sha256']}  {remote}" ]
tb chmod 0700 {remote}
trap 'echo 0 > /proc/sys/net/core/bpf_jit_enable' EXIT
echo 1 > /proc/sys/net/core/bpf_jit_enable
if {remote}; then probe_result=0; else probe_result=$?; fi
echo 0 > /proc/sys/net/core/bpf_jit_enable
[ "$(tb cat /proc/sys/net/core/bpf_jit_enable)" = 0 ]
echo ACK_SOCKOPT_JIT_RESTORED_TO_ZERO
[ ! -e /tmp/lya-sockopt-contract ]
echo ACK_SOCKOPT_OWNED_CGROUP_REMOVED
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = {device['boot_id']} ]
echo ACK_SOCKOPT_SAME_BOOT_UNTAINTED
exit "$probe_result"
'''
    (out/'sockopt-probe.sh').write_text(script)
    r=subprocess.run(adb+['shell','/system/bin/sh'],input=script,capture_output=True,text=True,timeout=45)
    log=out/'sockopt-native.txt';log.write_text(r.stdout+r.stderr);print(r.stdout+r.stderr,flush=True)
    k=subprocess.run(adb+['shell','dmesg'],capture_output=True,timeout=20)
    kernel_log=out/'sockopt-native-dmesg.txt';kernel_log.write_bytes(k.stdout+k.stderr)
    markers=['ACK_BPF_SOCKOPT_CONTRACT_RESULT=0','ACK_SOCKOPT_JIT_RESTORED_TO_ZERO',
             'ACK_SOCKOPT_OWNED_CGROUP_REMOVED','ACK_SOCKOPT_SAME_BOOT_UNTAINTED']
    passed=r.returncode==0 and all(m in r.stdout for m in markers)
    report=dict(status='hardware_owned_cgroup_socket_contract_passed' if passed else 'hardware_owned_cgroup_socket_contract_failed',
                utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),physical_device_used=True,
                boot_id=device['boot_id'],kernel_sha256=device['kernel_sha256'],probe=spec['binary'],
                returncode=r.returncode,log_sha256=sha(log),kernel_log_sha256=sha(kernel_log),
                jit_restore_verified=markers[1] in r.stdout,owned_cgroup_cleanup_verified=markers[2] in r.stdout,
                same_boot_untainted_verified=markers[3] in r.stdout,
                inputs={str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),spec_path,control_path]},
                limits=['Tests a small equivalent program in an owned cgroup, not the complete Android Netd program.'])
    report_path.write_text(json.dumps(report,indent=2)+'\n')
    assert passed,report_path


if __name__=='__main__':main()
