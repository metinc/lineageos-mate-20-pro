#!/usr/bin/env python3
"""Stage the separate thermal HAL vendor image as a fresh unencrypted inode on EMUI9."""
from lya_local import REFERENCE_SERIAL
import argparse,base64,hashlib,json,re,subprocess
from pathlib import Path
from verify_ack_ufs_resources_device import build_id
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-thermal-hal-integration-v1'
SERIAL=REFERENCE_SERIAL
PROBE_SHA='fd2ff072ec81974634e5e74057267c5858fd1678178c7f330e0d3413e9a91f66'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def adb(*args,**kwargs):return subprocess.run(['adb','-s',SERIAL,*map(str,args)],check=True,**kwargs)
def root(text,timeout=90):return adb('shell','-T','su','-c','sh',input=text,text=True,capture_output=True,timeout=timeout).stdout

def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision',type=int,choices=[1,2,3,4],default=1)
    args=parser.parse_args()
    suffix='' if args.revision==1 else '-v'+str(args.revision)
    OUT=ROOT/('work/ack-thermal-hal-integration-v'+str(args.revision))
    name='vendor-thermal-v'+str(args.revision)
    report=ROOT/('reports/ack-thermal-hal-staged'+suffix+'.json');assert not report.exists(),'Preserve prior staging evidence'
    manifest=OUT/'manifest.json';m=json.loads(manifest.read_text())
    assert m['vendor_name']==name+'.img'
    for input_name,digest in m['inputs'].items():assert sha(ROOT/input_name)==digest,input_name
    assert re.fullmatch(r'vendor-thermal-v[1234]',name)
    for key in ['vendor','handoff','mounts']:assert sha(ROOT/m[key+'_path'])==m[key+'_sha256']
    probe=ROOT/'work/ack-persistent-data-v1/fscrypt-policy-probe';assert sha(probe)==PROBE_SHA
    boot=root('set -e\n[ "$(id -u)" = 0 ]\n[ "$(getprop sys.boot_completed)" = 1 ]\n[ "$(getprop ro.build.version.sdk)" = 28 ]\ncat /proc/sys/kernel/random/boot_id\n').strip()
    assert re.fullmatch('[0-9a-f-]{36}',boot)
    notes=base64.b64decode(root('cat /sys/kernel/notes | base64\n'))
    assert build_id(notes)=='ca2af5b7bcf5abfad4c633551c2e56d20d0793f2'
    check=f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d' ' -f1)" = 8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689 ]
[ "$(sha256sum /dev/block/sdd42 | cut -d' ' -f1)" = 47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25 ]
[ "$(cat /sys/class/power_supply/Battery/capacity)" -ge 25 ]
[ "$(cat /sys/class/power_supply/Battery/temp)" -le 380 ]
[ "$(sha256sum /data/unencrypted/lya-ack/system.img | cut -d' ' -f1)" = {m['system_sha256']} ]
[ "$(sha256sum /data/unencrypted/lya-ack/vendor-display-v1.img | cut -d' ' -f1)" = {m['base_vendor_sha256']} ]
[ ! -e /data/unencrypted/lya-ack/{name}.img ]
[ ! -e /data/unencrypted/lya-ack/{name}.tmp ]
'''
    root(check)
    available,unit=map(int,root("stat -f -c '%a %S' /data\n").split());assert available*unit>(ROOT/m['vendor_path']).stat().st_size*2+1024**3
    adb('push',probe,'/data/local/tmp/lya-thermal-fscrypt-probe',capture_output=True,timeout=30)
    uploaded=root('if [ -f /data/local/tmp/lya-thermal-vendor.upload ]; then sha256sum /data/local/tmp/lya-thermal-vendor.upload; fi\n').strip()
    if uploaded:
        assert uploaded.split()[0]==m['vendor_sha256'],'Preserve unexpected vendor upload'
    else:
        adb('push',ROOT/m['vendor_path'],'/data/local/tmp/lya-thermal-vendor.upload',capture_output=True,timeout=180)
    text=check+f'''
[ "$(sha256sum /data/local/tmp/lya-thermal-fscrypt-probe | cut -d' ' -f1)" = {PROBE_SHA} ]
[ "$(sha256sum /data/local/tmp/lya-thermal-vendor.upload | cut -d' ' -f1)" = {m['vendor_sha256']} ]
chmod 0700 /data/local/tmp/lya-thermal-fscrypt-probe
umask 077
cat /data/local/tmp/lya-thermal-vendor.upload > /data/unencrypted/lya-ack/{name}.tmp
sync
[ "$(sha256sum /data/unencrypted/lya-ack/{name}.tmp | cut -d' ' -f1)" = {m['vendor_sha256']} ]
/data/local/tmp/lya-thermal-fscrypt-probe /data/unencrypted/lya-ack/{name}.tmp
mv /data/unencrypted/lya-ack/{name}.tmp /data/unencrypted/lya-ack/{name}.img
sync
/data/local/tmp/lya-thermal-fscrypt-probe /data/unencrypted/lya-ack/{name}.img
[ "$(sha256sum /data/unencrypted/lya-ack/{name}.img | cut -d' ' -f1)" = {m['vendor_sha256']} ]
echo THERMAL_HAL_VENDOR_STAGED_PLAINTEXT
'''
    (OUT/'stage.sh').write_text(text)
    result=root(text,timeout=180);(OUT/'stage.log').write_text(result)
    assert result.count('FSCRYPT_POLICY_ENODATA')==2 and 'THERMAL_HAL_VENDOR_STAGED_PLAINTEXT' in result
    report.write_text(json.dumps({'status':'thermal_hal_vendor_staged_plaintext_on_reference_not_booted','boot_id':boot,'kernel_build_id':build_id(notes),
                                 'manifest_sha256':sha(manifest),'vendor_sha256':m['vendor_sha256'],'fscrypt_policy':'ENODATA','default_vendor_preserved':True,
                                 'inputs':{str(p.relative_to(ROOT)):sha(p)for p in [Path(__file__).resolve(),manifest,OUT/'stage.sh',OUT/'stage.log']}},indent=2)+'\n')
    print(result.strip())
if __name__=='__main__':main()
