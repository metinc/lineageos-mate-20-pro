#!/usr/bin/env python3
"""Build isolated Mali system/vendor images from the verified frozen stages.

No device access, flashing or alteration of original images. These images are
not a combined GPU/direct-scanout test until the kernel side is ready.
"""
import hashlib
import json
import shutil
import stat
import subprocess
from pathlib import Path
from check_image import Ext4, debug_quote

ROOT=Path(__file__).resolve().parents[1]
STAGE=ROOT/'work/ack-mali-vendor-candidate'
OUT=ROOT/'work/ack-mali-images-v1'
TOOLS=ROOT/'work/out-gapps/host/linux-x86/bin'

def sha(path):
 with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(name,argv):
 p=subprocess.run([str(x) for x in argv],capture_output=True,text=True,timeout=900)
 (OUT/(name+'.log')).write_text(p.stdout+p.stderr)
 assert p.returncode==0,(name,p.returncode,p.stdout[-1200:],p.stderr[-1600:])
 return p

assert not OUT.exists(),f'Inspect existing candidate: {OUT}'
assert shutil.disk_usage(ROOT).free > 6*1024**3
stage_report=STAGE/'stage-report.json'; record=json.loads(stage_report.read_text())
summary=json.loads((ROOT/'reports/ack-mali-vendor-stage.json').read_text())
assert sha(stage_report)==summary['stage_report_sha256']
assert record['status']=='vendor_stage_with_policy_linked_to_frozen_system_not_image_or_device_tested'
assert record['policy_validation']['frozen_system_secilc']=='passed'
tree=STAGE/'vendor';assert tree.is_dir()
for name,digest in record['files_changed'].items():
 assert name.startswith('vendor/') and '..' not in Path(name).parts
 assert sha(STAGE/name)==digest,name
base_vendor=json.loads((ROOT/'reports/kernel-ack-graphics-vendor.json').read_text())
for name,item in base_vendor['files'].items():
 if name not in record['files_changed']:
  assert sha(STAGE/name)==item['sha256'],name
base_report=json.loads((ROOT/'reports/kernel-ack-graphics-system-v3-frozen-image.json').read_text())
base=ROOT/base_report['image']['path'];assert sha(base)==base_report['image']['sha256']
props=ROOT/record['system_property_candidate']['path'];assert sha(props)==record['system_property_candidate']['sha256']
lines=props.read_text().splitlines()
for line in ['ro.hardware.egl=mesa','ro.hardware.vulkan=pastel','drm.gpu.vendor_name=panfrost',
             'debug.renderengine.backend=skiaglthreaded']:
 assert lines.count(line)==1,line
OUT.mkdir()
system=OUT/'system.img';vendor=OUT/'vendor.img'
run('system-copy',['cp','--reflink=auto','--sparse=always',base,system])
batch=OUT/'system-debugfs-commands'
batch.write_text('rm /system/build.prop\nwrite '+debug_quote(str(props))+' /system/build.prop\n'
                 'set_inode_field /system/build.prop mode 0100600\n'
                 'set_inode_field /system/build.prop uid 0\nset_inode_field /system/build.prop gid 0\n')
p=run('system-debugfs',['debugfs','-w','-f',batch,system])
for error in ("Couldn't",'File not found','No space left','while writing'):
 assert error not in p.stderr,(error,p.stderr[-1000:])
helper=ROOT/'work/ack-graphics-system-v3/ack-ext4-labels'
contexts=ROOT/'work/ack-graphics-system-v3/file_contexts'
run('system-label-apply',[helper,'--apply',system,contexts])
verify=run('system-label-check',[helper,'--check',system,contexts])
assert 'changed=0' in verify.stderr,verify.stderr[-1000:]
sfs=Ext4(system,OUT);assert sfs.read('/system/build.prop')==props.read_bytes()
assert sfs.stat('/system/build.prop')['mode']==0o600
old=json.loads((ROOT/'work/ack-graphics-system-v3/image-file-hashes.json').read_text())
new={}
for path,item in old.items():
 data=sfs.read('/'+path,limit=256*1024**2)
 digest=hashlib.sha256(data).hexdigest()
 if path!='system/build.prop':assert digest==item['sha256'],path
 new[path]={'sha256':digest,'bytes':len(data)}
(OUT/'system-file-hashes.json').write_text(json.dumps(new,indent=2)+'\n')
run('system-e2fsck',['e2fsck','-fn',system])
# Rebuild only the compact vendor image from the previously verified stage.
entries=[tree,*sorted(tree.rglob('*'))]
assert all(not p.is_symlink() for p in entries)
payload=sum(p.stat().st_size for p in entries if p.is_file())
size=max(256*1024**2,((payload+64*1024**2+128*1024**2-1)//(128*1024**2))*(128*1024**2))
with vendor.open('wb') as f:f.truncate(size)
run('vendor-mke2fs',[TOOLS/'mke2fs','-t','ext4','-b','4096','-I','256','-m','0','-O','^has_journal','-L','lya-ack-vendor','-F',vendor])
config=OUT/'vendor-fs-config.txt'
config.write_text(''.join(('vendor/'+str(p.relative_to(tree)) if p!=tree else '/')+
                          ' 0 0 '+format(stat.S_IMODE(p.stat().st_mode),'o')+'\n' for p in entries))
contexts2=STAGE/'compiled-policy/combined-file-contexts'
assert contexts2.is_file()
run('vendor-e2fsdroid',[TOOLS/'e2fsdroid','-e','-f',tree,'-a','/vendor','-S',contexts2,'-C',config,vendor])
run('vendor-e2fsck',['e2fsck','-fn',vendor])
vfs=Ext4(vendor,OUT);files={}
for p in entries:
 if p==tree or not p.is_file():continue
 rel=p.relative_to(tree).as_posix();data=vfs.read('/'+rel,limit=max(128*1024**2,p.stat().st_size))
 digest=hashlib.sha256(data).hexdigest();assert digest==sha(p),rel
 files['vendor/'+rel]={'sha256':digest,'bytes':len(data),'mode':oct(stat.S_IMODE(p.stat().st_mode))}
(OUT/'vendor-file-hashes.json').write_text(json.dumps(files,indent=2)+'\n')
report={'status':'mali_images_host_built_not_flashed_or_device_tested',
        'system':{'path':str(system.relative_to(ROOT)),'sha256':sha(system),'bytes':system.stat().st_size},
        'vendor':{'path':str(vendor.relative_to(ROOT)),'sha256':sha(vendor),'bytes':size},
        'base_system':base_report['image'],'stage_report_sha256':sha(stage_report),
        'system_file_hashes_sha256':sha(OUT/'system-file-hashes.json'),
        'vendor_file_hashes_sha256':sha(OUT/'vendor-file-hashes.json'),
        'vendor_files_checked':len(files),'limits':['Not flashed or booted.',
          'System EGL choice, linker namespaces, GPU execution and direct scanout are not hardware verified.',
          'Existing diagnostic handoff and watchdog must be adapted and checked before use.']}
(ROOT/'reports/ack-mali-images-v1.json').write_text(json.dumps(report,indent=2)+'\n')
print('ACK_MALI_IMAGES_BUILT',report['system']['sha256'],report['vendor']['sha256'])
