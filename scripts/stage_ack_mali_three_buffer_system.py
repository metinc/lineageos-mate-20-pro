#!/usr/bin/env python3
"""Select the checked property-only system image on an identified reference boot."""
from lya_local import REFERENCE_SERIAL
import hashlib,json,re,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ADB=['adb','-s',REFERENCE_SERIAL]
SYS=ROOT/'reports/ack-mali-three-buffer-system.json'
CHECK=ROOT/'reports/ack-mali-three-buffer-check.json'
REPORT=ROOT/'reports/ack-mali-three-buffer-staged.json'
HELPER=ROOT/'work/ack-mesa-host/check-plaintext-file'
OLD='39c5b205a2d1c22162f5a8f975ec5200a85ed7df883962a0010dcc52cfeef658'
VENDOR='106c2fdcee9903095d60864d89419a47fed9f88a80a92a88568d8072c8c9c7c4'
KERNEL='8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK='47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
HELPER_SHA='b6209adc9f285104213718b6724f456e3bba1c385036cdb853bdbd1713d4b0ab'
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def root(script,timeout=300):
    p=subprocess.run(ADB+['shell','-T','su','-c','sh'],input=script,text=True,capture_output=True,timeout=timeout)
    if p.returncode: raise RuntimeError((p.returncode,p.stdout,p.stderr))
    return p.stdout.strip()
assert not REPORT.exists(),'inspect earlier staging evidence'
spec=json.loads(SYS.read_text());checked=json.loads(CHECK.read_text());image=ROOT/spec['image']['path'];new=spec['image']['sha256']
assert re.fullmatch(r'[0-9a-f]{64}',new) and sha(image)==new and sha(HELPER)==HELPER_SHA
assert checked['combined_init_verified'] and checked['sphal_dependency_labels_verified']
assert checked['inputs'][str(SYS.relative_to(ROOT))]==sha(SYS)
for x in (spec,checked):
    for name,digest in x['inputs'].items():assert sha(ROOT/name)==digest,name
boot=root(f'''set -eu
[ "$(id -u)" = 0 ] && [ "$(getprop ro.serialno)" = {REFERENCE_SERIAL} ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /sys/class/power_supply/Battery/capacity)" -ge 25 ]
[ "$(cat /sys/class/power_supply/Battery/temp)" -le 380 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {KERNEL} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {RAMDISK} ]
[ "$(sha256sum /data/unencrypted/lya-ack/system.img | cut -d ' ' -f 1)" = {OLD} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor.img | cut -d ' ' -f 1)" = {VENDOR} ]
[ ! -L /data/unencrypted/lya-ack/system.img ]
[ ! -e /data/unencrypted/lya-ack/system-pre-three-39c5.img ]
[ ! -e /data/unencrypted/lya-ack/system-three.tmp ]
[ ! -e /data/local/tmp/lya-three-system-upload.img ]
[ "$(df -Pk /data | tail -1 | awk '{{print $4}}')" -gt 8500000 ]
cat /proc/sys/kernel/random/boot_id
''')
assert re.fullmatch(r'[0-9a-f-]{36}',boot),boot
REPORT.write_text(json.dumps({'status':'staging_started','boot_id':boot,'previous_sha256':OLD,'new_sha256':new},indent=2)+'\n')
subprocess.run(ADB+['push',str(HELPER),'/data/local/tmp/lya-plaintext-check'],check=True,timeout=60)
subprocess.run(ADB+['push',str(image),'/data/local/tmp/lya-three-system-upload.img'],check=True,timeout=600)
out=root(f'''set -eu
[ "$(id -u)" = 0 ] && [ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(sha256sum /data/local/tmp/lya-plaintext-check | cut -d ' ' -f 1)" = {HELPER_SHA} ]
chmod 0755 /data/local/tmp/lya-plaintext-check
[ "$(sha256sum /data/local/tmp/lya-three-system-upload.img | cut -d ' ' -f 1)" = {new} ]
[ "$(sha256sum /data/unencrypted/lya-ack/system.img | cut -d ' ' -f 1)" = {OLD} ]
new=/data/unencrypted/lya-ack/system-three.tmp
old=/data/unencrypted/lya-ack/system-pre-three-39c5.img
active=/data/unencrypted/lya-ack/system.img
[ ! -e "$new" ] && [ ! -e "$old" ]
umask 077
cat /data/local/tmp/lya-three-system-upload.img > "$new"
sync
[ "$(sha256sum "$new" | cut -d ' ' -f 1)" = {new} ]
/data/local/tmp/lya-plaintext-check "$new"
ln "$active" "$old"
[ "$(sha256sum "$old" | cut -d ' ' -f 1)" = {OLD} ]
mv -f "$new" "$active"
sync
[ "$(sha256sum "$active" | cut -d ' ' -f 1)" = {new} ]
/data/local/tmp/lya-plaintext-check "$active"
[ "$(sha256sum "$old" | cut -d ' ' -f 1)" = {OLD} ]
rm /data/local/tmp/lya-three-system-upload.img
echo THREE_BUFFER_SYSTEM_PLAINTEXT_SELECTED
''',timeout=600)
assert out=='THREE_BUFFER_SYSTEM_PLAINTEXT_SELECTED',out
REPORT.write_text(json.dumps({'status':'three_buffer_system_selected_plaintext_not_booted','boot_id':boot,'previous_sha256':OLD,'new_sha256':new,'previous_path':'/data/unencrypted/lya-ack/system-pre-three-39c5.img','fscrypt_policy':'ENODATA','system_report_sha256':sha(SYS),'image_check_report_sha256':sha(CHECK)},indent=2)+'\n')
print(out)
