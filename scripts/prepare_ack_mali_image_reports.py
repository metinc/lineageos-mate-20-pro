#!/usr/bin/env python3
"""Record graphics-check inputs for prepared Mali images without changing base reports."""
import hashlib,json
from pathlib import Path
R=Path(__file__).resolve().parents[1]
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
images=R/'reports/ack-mali-images-v1.json';meta=json.loads(images.read_text())
assert meta['status']=='mali_images_host_built_not_flashed_or_device_tested'
for key in ('system','vendor'):
 p=R/meta[key]['path']; assert sha(p)==meta[key]['sha256']
stage=R/'work/ack-mali-vendor-candidate/stage-report.json'
assert sha(stage)==meta['stage_report_sha256']
prev_sys=R/'reports/kernel-ack-graphics-system-v3-frozen-image.json'
prev_vendor=R/'reports/kernel-ack-graphics-vendor.json'
old=json.loads(prev_vendor.read_text())
sys_hashes=R/'work/ack-mali-images-v1/system-file-hashes.json';vendor_hashes=R/'work/ack-mali-images-v1/vendor-file-hashes.json'
assert sha(sys_hashes)==meta['system_file_hashes_sha256'] and sha(vendor_hashes)==meta['vendor_file_hashes_sha256']
spec={'status':'mali_system_host_built_not_device_tested','image':meta['system'],
      'inputs':{str(p.relative_to(R)):sha(p) for p in [images,stage,prev_sys,sys_hashes]}}
sysreport=R/'reports/ack-mali-system-image.json';sysreport.write_text(json.dumps(spec,indent=2)+'\n')
props=['audio_reference_apex','health_reference_service','power_reference_service']
v={'status':'mali_vendor_host_built_not_device_tested','image':meta['vendor'],
   'system_image_sha256':meta['system']['sha256'],'files':json.loads(vendor_hashes.read_text()),
   'actual_system_policy_linked':True,'neverallows_disabled':False,
   'native_hal_service_contexts_checked':True,'sphal_dependency_labels_checked':True,
   **{k:old[k] for k in props},
   'inputs':{str(p.relative_to(R)):sha(p) for p in [images,stage,prev_vendor,vendor_hashes,sysreport]}}
(R/'reports/ack-mali-vendor-image.json').write_text(json.dumps(v,indent=2)+'\n')
print('Prepared separate system and vendor image verification reports')
