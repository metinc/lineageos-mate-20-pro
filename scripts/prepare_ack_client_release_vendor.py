#!/usr/bin/env python3
"""Add the tested client-release opt-in to an otherwise unchanged vendor image."""
import hashlib,json,re,shutil,subprocess
from pathlib import Path
from check_image import Ext4,debug_quote
R=Path(__file__).resolve().parents[1];out=R/'work/ack-client-release-vendor';report=R/'reports/ack-client-release-vendor.json';base_report=R/'reports/ack-client-release-v2-vendor-paired.json';base=json.loads(base_report.read_text());src=R/base['image']['path'];system=R/'reports/ack-client-release-system-v2.json'
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
assert not out.exists() and not report.exists() and shutil.disk_usage(R).free>3*1024**3
assert sha(src)==base['image']['sha256']
for name,digest in base['inputs'].items():assert sha(R/name)==digest,name
out.mkdir(); old=Ext4(src,out); oldprops=old.read('/build.prop'); assert hashlib.sha256(oldprops).hexdigest()==base['files']['vendor/build.prop']['sha256']
line=b'vendor.hwc.drm.lya_release_sync=1'; assert line not in oldprops and b'vendor.hwc.drm.lya_release_sync=' not in oldprops
assert line.decode() in (R/'device/huawei/lya_ack/lya_ack_mali.mk').read_text()
entry=next(x for x in old.listdir('/') if x['name']=='build.prop'); assert (entry['mode']&0o777)==0o600
stat=old.command('stat /build.prop').stdout.decode();assert re.search(r'User:\s+0\s+Group:\s+0\b',stat)
label=out/'build-prop.label';old.command('ea_get -f '+debug_quote(str(label))+' /build.prop security.selinux');assert label.read_bytes().endswith(b'\0')
props=out/'build.prop';props.write_bytes(oldprops.rstrip(b'\n')+b'\n'+line+b'\n');image=out/'vendor.img';subprocess.run(['cp','--reflink=auto','--sparse=always',str(src),str(image)],check=True)
commands=out/'commands';commands.write_text('rm /build.prop\nwrite '+debug_quote(str(props))+' /build.prop\nset_inode_field /build.prop mode 0100600\nset_inode_field /build.prop uid 0\nset_inode_field /build.prop gid 0\nea_set -f '+debug_quote(str(label))+' /build.prop security.selinux\n')
r=subprocess.run(['debugfs','-w','-f',str(commands),str(image)],capture_output=True,text=True);(out/'debugfs.log').write_text(r.stdout+r.stderr);assert r.returncode==0 and not any(x in r.stderr for x in ("Couldn't",'File not found','No space left','while writing')),r.stderr
fs=Ext4(image,out);assert fs.read('/build.prop')==props.read_bytes() and fs.stat('/build.prop')['mode']==0o600
check=out/'check.label';fs.command('ea_get -f '+debug_quote(str(check))+' /build.prop security.selinux');assert check.read_bytes()==label.read_bytes()
r=subprocess.run(['e2fsck','-fn',str(image)],capture_output=True,text=True);(out/'e2fsck.log').write_text(r.stdout+r.stderr);assert r.returncode==0
spec=dict(base);spec['status']='vendor_client_release_property_host_built_not_device_tested';spec['image']={'path':str(image.relative_to(R)),'sha256':sha(image),'bytes':image.stat().st_size};spec['files']=dict(base['files']);spec['files']['vendor/build.prop']={'sha256':sha(props),'bytes':props.stat().st_size};spec['inputs']=dict(base['inputs']);
for p in (Path(__file__).resolve(),base_report,system,props,commands,out/'debugfs.log',out/'e2fsck.log'):spec['inputs'][str(p.relative_to(R))]=sha(p)
spec['property']='vendor.hwc.drm.lya_release_sync=1';spec['limitations']=['Vendor property derivative is not device-tested.','Full combined-image validation required.'];report.write_text(json.dumps(spec,indent=2)+'\n');print('CLIENT_RELEASE_VENDOR_PREPARED',spec['image']['sha256'])
