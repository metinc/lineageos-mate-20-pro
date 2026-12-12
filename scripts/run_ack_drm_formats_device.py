#!/usr/bin/env python3
"""Execute guarded native DRM probes; visual evidence must be checked separately."""
from lya_local import NATIVE_SERIAL
from pathlib import Path
import json,hashlib,subprocess,datetime,sys
import argparse
r=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description='Present four real DRM RGB patterns on the verified native ACK kernel.')
parser.add_argument('--device-report',type=Path,required=True)
parser.add_argument('--work-dir',type=Path,required=True)
args=parser.parse_args()
o=args.work_dir.resolve();main=args.device_report.resolve()
assert o.is_relative_to(r/'work') and main.is_relative_to(r/'reports')
d=json.loads(main.read_text());assert d['reference_restored_and_ramdisk_unchanged']
a=['adb','-s',NATIVE_SERIAL]
identity=subprocess.run(a+['shell','/system/bin/toybox id -u; /system/bin/toybox cat /proc/sys/kernel/random/boot_id; /system/bin/toybox cat /proc/sys/kernel/tainted'],capture_output=True,text=True,timeout=15)
assert identity.returncode==0 and identity.stdout.splitlines()==['0',d['boot_id'],'0']
spec_path=r/'reports/kernel-ack-drm-formats-probes-build.json';spec=json.loads(spec_path.read_text())
for n,h in spec['inputs'].items():assert hashlib.sha256((r/n).read_bytes()).hexdigest()==h,n
for name,v in spec['variants'].items():
 p=r/v['path'];assert hashlib.sha256(p.read_bytes()).hexdigest()==v['sha256'];subprocess.run(a+['push',str(p),'/data/local/tmp/lya-drm-'+name],check=True,timeout=20)
capture=o/'rgb-formats.mkv';subprocess.run([sys.executable,str(r/'scripts/phone_boot_capture.py'),'start',str(capture),'--seconds','70'],check=True,timeout=20)
records={}
for name,v in spec['variants'].items():
 remote='/data/local/tmp/lya-drm-'+name
 script=f'''set -e
tb() {{ /system/bin/toybox "$@"; }}
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = {d['boot_id']} ]
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
[ "$(tb sha256sum {remote})" = "{v['sha256']}  {remote}" ]
tb chmod 0700 {remote}
{remote} --show
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
echo ACK_GRAPHICS_{name.upper()}_PASSED
'''
 (o/(name+'-graphics.sh')).write_text(script);start=datetime.datetime.now(datetime.timezone.utc).isoformat();q=subprocess.run(a+['shell','/system/bin/sh'],input=script,text=True,capture_output=True,timeout=40);log=o/(name+'-graphics.txt');log.write_text(q.stdout+q.stderr);print(name,q.returncode,q.stdout[-140:],flush=True)
 assert q.returncode==0 and 'DRM_DEMO_EXIT 0' in q.stdout and 'DRM_FRAME_PRESENTED 4' in q.stdout and 'ACK_GRAPHICS_'+name.upper()+'_PASSED' in q.stdout
 records[name]=dict(started_utc=start,ended_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),binary=v,returncode=q.returncode,log=str(log.relative_to(r)),log_sha256=hashlib.sha256(log.read_bytes()).hexdigest(),visual_verified=False)
 (o/'graphics-results.json').write_text(json.dumps(records,indent=2)+'\n')
q=subprocess.run(a+['shell','dmesg'],capture_output=True,timeout=20);(o/'dmesg-after-graphics.txt').write_bytes(q.stdout+q.stderr)
d=json.loads(main.read_text());d.update(status='four_native_drm_formats_presented_visual_check_pending',graphics_probe_report=str(spec_path.relative_to(r)),graphics_probe_report_sha256=hashlib.sha256(spec_path.read_bytes()).hexdigest(),native_graphics_results=records,graphics_capture=str(capture.relative_to(r)),android17_ui_verified=False);main.write_text(json.dumps(d,indent=2)+'\n')
print('ALL_FOUR_FORMAT_IOCTL_AND_DRAW_TESTS_PASSED',flush=True)
