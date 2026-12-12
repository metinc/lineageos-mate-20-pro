#!/usr/bin/env python3
"""Make a property-only system-image derivative; retain original images and reports."""
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from check_image import Ext4, debug_quote

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-mali-four-buffer-v1'
SYSTEM_REPORT=ROOT/'reports/ack-mali-four-buffer-system.json'
VENDOR_REPORT=ROOT/'reports/ack-mali-four-buffer-vendor.json'
BASE_REPORT=ROOT/'reports/ack-mali-three-buffer-system.json'
BASE_VENDOR=ROOT/'reports/ack-mali-three-buffer-vendor.json'
BASE_HASHES=ROOT/'work/ack-mali-three-buffer-v1/system-file-hashes.json'
PRODUCT=ROOT/'device/huawei/lya_ack/four-buffer-diagnostic.prop'
PROPERTY='ro.surface_flinger.max_frame_buffer_acquired_buffers=4'
OLD_PROPERTY='ro.surface_flinger.max_frame_buffer_acquired_buffers=3'

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def rel(p):return str(p.relative_to(ROOT))
def run(name,argv):
    p=subprocess.run([str(x) for x in argv],text=True,capture_output=True,timeout=900)
    (OUT/(name+'.log')).write_text(p.stdout+p.stderr)
    assert p.returncode==0,(name,p.returncode,p.stdout[-1000:],p.stderr[-1000:])
    return p

assert not OUT.exists() and not SYSTEM_REPORT.exists() and not VENDOR_REPORT.exists()
assert shutil.disk_usage(ROOT).free > 6*1024**3
base=json.loads(BASE_REPORT.read_text()); vendor=json.loads(BASE_VENDOR.read_text())
image=ROOT/base['image']['path']; assert sha(image)==base['image']['sha256']
for report in (base,vendor):
    for name,digest in report['inputs'].items(): assert sha(ROOT/name)==digest,name
assert vendor['system_image_sha256']==base['image']['sha256']
assert sha(ROOT/vendor['image']['path'])==vendor['image']['sha256']
assert PROPERTY in PRODUCT.read_text().splitlines() or any(PROPERTY in line for line in PRODUCT.read_text().splitlines())
OUT.mkdir()
old=json.loads(BASE_HASHES.read_text()); fs=Ext4(image,OUT)
props=fs.read('/system/build.prop'); assert hashlib.sha256(props).hexdigest()==old['system/build.prop']['sha256']
lines=props.decode().splitlines(); key=PROPERTY.split('=')[0]+'='
assert sum(line.startswith(key) for line in lines)==1
assert lines.count(OLD_PROPERTY)==1
new_props=props.replace(OLD_PROPERTY.encode()+b'\n', PROPERTY.encode()+b'\n')
assert new_props != props
props_path=OUT/'build.prop';props_path.write_bytes(new_props)
system=OUT/'system.img';run('system-copy',['cp','--reflink=auto','--sparse=always',image,system])
batch=OUT/'debugfs-commands';batch.write_text('rm /system/build.prop\nwrite '+debug_quote(str(props_path))+' /system/build.prop\nset_inode_field /system/build.prop mode 0100600\nset_inode_field /system/build.prop uid 0\nset_inode_field /system/build.prop gid 0\n')
r=run('debugfs',['debugfs','-w','-f',batch,system])
for error in ("Couldn't",'File not found','No space left','while writing'): assert error not in r.stderr,(error,r.stderr[-1000:])
helper=ROOT/'work/ack-graphics-system-v3/ack-ext4-labels';contexts=ROOT/'work/ack-graphics-system-v3/file_contexts'
run('label-apply',[helper,'--apply',system,contexts]);check=run('label-check',[helper,'--check',system,contexts]);assert 'changed=0' in check.stderr
newfs=Ext4(system,OUT); assert newfs.read('/system/build.prop')==new_props
assert newfs.stat('/system/build.prop')['mode']==0o600
new={}
for name,item in old.items():
    data=newfs.read('/'+name,limit=256*1024**2); digest=hashlib.sha256(data).hexdigest()
    if name!='system/build.prop': assert digest==item['sha256'],name
    new[name]={'sha256':digest,'bytes':len(data)}
hashes=OUT/'system-file-hashes.json';hashes.write_text(json.dumps(new,indent=2)+'\n')
run('e2fsck',['e2fsck','-fn',system])
spec={'path':rel(system),'sha256':sha(system),'bytes':system.stat().st_size}
inputs=[Path(__file__).resolve(),BASE_REPORT,BASE_VENDOR,BASE_HASHES,PRODUCT,image,props_path,hashes,helper,contexts]
report={'status':'property_only_four_buffer_system_host_built_not_device_tested','image':spec,
        'inputs':{rel(p):sha(p) for p in inputs},'base_image':base['image'],
        'property':PROPERTY,'checked_files':len(new),'changed_checked_files':['system/build.prop'],
        'limitations':['Property-only four-buffer derivative; requires a four-slot DSS kernel; Android has not booted this image.',
                       'Checked file hashes do not constitute a byte-for-byte filesystem diff.']}
SYSTEM_REPORT.write_text(json.dumps(report,indent=2)+'\n')
# The vendor bytes and all policy inputs remain unchanged; the system's checked
# policy files are identical. Re-run the full combined-image verifier separately.
newvendor=dict(vendor);newvendor['status']='vendor_reused_with_property_only_system_not_device_tested'
newvendor['system_image_sha256']=spec['sha256']
newvendor['derived_from_vendor_report']={'path':rel(BASE_VENDOR),'sha256':sha(BASE_VENDOR)}
newvendor['inputs']=dict(vendor['inputs']);newvendor['inputs'][rel(BASE_VENDOR)]=sha(BASE_VENDOR)
newvendor['inputs'][rel(SYSTEM_REPORT)]=sha(SYSTEM_REPORT)
VENDOR_REPORT.write_text(json.dumps(newvendor,indent=2)+'\n')
print('FOUR_BUFFER_SYSTEM_IMAGE_BUILT',spec['sha256'])
