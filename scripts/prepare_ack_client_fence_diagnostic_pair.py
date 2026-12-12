#!/usr/bin/env python3
"""Pair the unchanged verified vendor with the SurfaceFlinger-only derivative."""
import hashlib, json
from pathlib import Path
from check_image import Ext4
R=Path(__file__).resolve().parents[1]
def sha(p):
 with p.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()
sysreport=R/'reports/ack-client-fence-diagnostic-system.json'; oldvendor=R/'reports/ack-client-release-vendor.json'; oldhashes=R/'work/ack-client-release-system-v2/system-file-hashes.json'; out=R/'work/ack-client-fence-diagnostic-system'; target=R/'reports/ack-client-fence-diagnostic-vendor-paired.json'; hashes=out/'system-file-hashes.json'
assert not target.exists() and not hashes.exists()
system=json.loads(sysreport.read_text()); vendor=json.loads(oldvendor.read_text()); assert sha(R/system['image']['path'])==system['image']['sha256']
assert vendor['system_image_sha256']==system['base_image']['sha256'] and sha(R/vendor['image']['path'])==vendor['image']['sha256']
for name,digest in vendor['inputs'].items(): assert sha(R/name)==digest,name
fs=Ext4(R/system['image']['path'],out); inventory=json.loads(oldhashes.read_text())
for name,item in inventory.items():
 if name == 'system/bin/surfaceflinger': continue
 data=fs.read('/'+name,limit=256*1024**2); assert len(data)==item['bytes'] and hashlib.sha256(data).hexdigest()==item['sha256'],name
name='system/bin/surfaceflinger'; data=fs.read('/'+name,limit=64*1024**2); inventory[name]={'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
assert inventory[name]['sha256']==system['files']['/'+name]['new_sha256']
hashes.write_text(json.dumps(inventory,indent=2)+'\n')
paired=dict(vendor); paired['status']='vendor_reused_with_surfaceflinger_derivative_not_device_tested'; paired['system_image_sha256']=system['image']['sha256']; paired['derived_from_vendor_report']={'path':str(oldvendor.relative_to(R)),'sha256':sha(oldvendor)}; paired['inputs']=dict(vendor['inputs']); paired['inputs'][str(oldvendor.relative_to(R))]=sha(oldvendor); paired['inputs'][str(sysreport.relative_to(R))]=sha(sysreport); paired['inputs'][str(Path(__file__).resolve().relative_to(R))]=sha(Path(__file__).resolve()); paired['inputs'][str(hashes.relative_to(R))]=sha(hashes)
target.write_text(json.dumps(paired,indent=2)+'\n'); print('CLIENT_FENCE_DIAGNOSTIC_VENDOR_PAIRED',len(inventory))
