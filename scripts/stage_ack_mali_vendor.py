#!/usr/bin/env python3
"""Stage isolated graphics files; no image, policy build, flash or device I/O."""
import hashlib
import json
from pathlib import Path
import shutil

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-mali-vendor-candidate'
BASE=ROOT/'work/ack-graphics-vendor-v11/root'
MESA=ROOT/'reports/ack-mesa-panfrost-host.json'
BUILD=ROOT/'reports/ack-graphics-driver-selection-build.json'
VENDOR=ROOT/'reports/kernel-ack-graphics-vendor.json'
OVERLAY=ROOT/'device/huawei/lya_ack_mali'
ZLIB32=ROOT/'work/android/out/gapps/target/product/lya_ack/system/lib/libz.so'
ZLIB32_SHA='0ede9abd8a6f934c783df2ce35e7a72c47899084cecf652baf03e69a610d12b6'

def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def copy_checked(src,dst,expected):
 assert src.is_file() and sha(src)==expected,src
 dst.parent.mkdir(parents=True,exist_ok=True)
 shutil.copyfile(src,dst)
 assert sha(dst)==expected

assert not OUT.exists(),f'Candidate already exists: {OUT}'
base=json.loads(VENDOR.read_text()); mesa=json.loads(MESA.read_text()); build=json.loads(BUILD.read_text())
for name,item in base['files'].items():
 assert name.startswith('vendor/')
 p=BASE/name.removeprefix('vendor/')
 assert p.is_file() and sha(p)==item['sha256'],p
assert sha(ROOT/base['image']['path'])==base['image']['sha256']
for file,item in mesa['artifacts'].items():
 assert sha(ROOT/file)==item['sha256'],file
for file,item in build['files'].items():
 assert sha(ROOT/file)==item['sha256'],file
OUT.mkdir(parents=True)
tree=OUT/'vendor'
shutil.copytree(BASE,tree,symlinks=False)
changed={}
# The 32-bit Mesa sphal namespace cannot resolve system libz through its
# namespace links. Pin the build-matched library inside vendor for that ABI.
copy_checked(ZLIB32, tree/'lib/libz.so', ZLIB32_SHA)
changed['vendor/lib/libz.so']=ZLIB32_SHA
for file,item in mesa['artifacts'].items():
 src=ROOT/file
 rel=Path(file).relative_to('work/ack-mesa-host/candidate')
 dst=tree/rel
 copy_checked(src,dst,item['sha256']); changed['vendor/'+rel.as_posix()]=item['sha256']
for file,item in build['files'].items():
 rel=Path(file).relative_to('work/android/out/gapps/target/product/lya_ack/vendor')
 if rel.as_posix() not in ('lib/libminigbm_gralloc.so','lib64/libminigbm_gralloc.so',
                            'bin/hw/android.hardware.composer.hwc3-service.drm'):
  continue
 copy_checked(ROOT/file,tree/rel,item['sha256']); changed['vendor/'+rel.as_posix()]=item['sha256']
for source,rel in [('ueventd.rc','etc/ueventd.rc'),('init.lya-ack-graphics.rc','etc/init/init.lya-ack-graphics.rc')]:
 src=OVERLAY/source; shutil.copyfile(src,tree/rel); changed['vendor/'+rel]=sha(src)
props=tree/'build.prop'; lines=props.read_text().splitlines()
new=(OVERLAY/'vendor-properties.txt').read_text().splitlines()
keys=[s.split('=',1)[0] for s in new]
for key in keys:
 count=sum(s.startswith(key+'=') for s in lines)
 assert count==(1 if key=='vendor.hwc.drm.device' else 0),(key,count)
 lines=[s for s in lines if not s.startswith(key+'=')]
props.write_text('\n'.join(lines+new)+'\n'); changed['vendor/build.prop']=sha(props)
policy_files=sorted((OVERLAY/'sepolicy/vendor').iterdir())
assert all(p.is_file() for p in policy_files)
report={'status':'staged_only_not_built_or_device_tested','base_vendor_image':base['image'],
        'mesa_report_sha256':sha(MESA),'module_build_report_sha256':sha(BUILD),
        'files_changed':changed,'policy_sources':{str(p.relative_to(ROOT)):sha(p) for p in policy_files},
        'limits':['No image was created or flashed.',
                  'Overlay SELinux policy has not been compiled or linked.',
                  'System EGL selection and RenderEngine backend are not switched.',
                  'Panfrost access, GPU execution, fences and direct scanout remain unverified.']}
(OUT/'stage-report.json').write_text(json.dumps(report,indent=2)+'\n')
print('Staged vendor candidate:',len(changed),'changed files; image and policy remain unbuilt')
