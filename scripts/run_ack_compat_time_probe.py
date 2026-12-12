#!/usr/bin/env python3
"""Execute the static ARM32 probe only in the matching Android17 ACK boot."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report',type=Path,required=True)
    parser.add_argument('--serial',default='LYA-ACK-ANDROID17')
    args=parser.parse_args()
    device=json.loads(args.device_report.read_text())
    spec_path=ROOT/'reports/kernel-ack-compat-time-probe-build.json'
    spec=json.loads(spec_path.read_text())
    for name,digest in spec['inputs'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
    binary=ROOT/spec['binary']['path']
    assert hashlib.sha256(binary.read_bytes()).hexdigest()==spec['binary']['sha256']
    adb=['adb','-s',args.serial]
    identity=subprocess.run(adb+['shell','-T','uname -r; getprop ro.build.version.sdk; cat /proc/sys/kernel/random/boot_id'],capture_output=True,text=True,timeout=15)
    lines=identity.stdout.splitlines()
    assert identity.returncode==0 and len(lines)==3,identity.stdout+identity.stderr
    assert lines[0].startswith('6.18.') and lines[1]=='37' and lines[2]==device['boot_id'],lines
    remote='/data/local/tmp/lya-compat-time-probe'
    subprocess.run(adb+['push',str(binary),remote],check=True,timeout=30)
    verified=subprocess.run(adb+['shell','-T',f'chmod 0755 {remote} && sha256sum {remote}'],capture_output=True,text=True,timeout=15)
    assert verified.returncode==0 and verified.stdout.split()[0]==spec['binary']['sha256'],verified.stdout+verified.stderr
    result=subprocess.run(adb+['exec-out',remote],capture_output=True,timeout=15)
    out=ROOT/'work/ack-compat-time-probe'/device['boot_id'];out.mkdir(exist_ok=True)
    snapshot=out/'device-report-at-probe.json';snapshot.write_bytes(args.device_report.read_bytes())
    (out/'results.bin').write_bytes(result.stdout);(out/'stderr.txt').write_bytes(result.stderr)
    assert result.returncode==0 and len(result.stdout)==24,(result.returncode,result.stdout,result.stderr)
    actual=list(struct.unpack('<6i',result.stdout))
    report={'status':'arm32_legacy_and_time64_futex_clock_device_probe_passed' if actual==spec['expected_int32_le'] else 'arm32_compat_time_device_probe_failed',
        'boot_id':device['boot_id'],'kernel_build_id':device['kernel_build_id'],
        'actual':actual,'expected':spec['expected_int32_le'],'operations':spec['operations'],
        'inputs':{str(p.resolve().relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in [Path(__file__),snapshot,spec_path,binary,out/'results.bin',out/'stderr.txt']}}
    (ROOT/'reports/kernel-ack-compat-time32-device.json').write_text(json.dumps(report,indent=2)+'\n')
    assert actual==spec['expected_int32_le'],actual
    print('ACK_ARM32_COMPAT_TIME_DEVICE_PROBE_PASSED',actual)


if __name__=='__main__':main()
