#!/usr/bin/env python3
"""Replace SurfaceFlinger in the verified client-release system image."""
import hashlib,json,shutil,subprocess
from pathlib import Path
from check_image import Ext4,debug_quote
R=Path(__file__).resolve().parents[1];out=R/'work/ack-client-fence-diagnostic-system';report=R/'reports/ack-client-fence-diagnostic-system.json'
base_report=R/'reports/ack-client-release-system-v2.json'; base=json.loads(base_report.read_text()); src=R/base['image']['path']
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
assert not out.exists() and not report.exists()
assert sha(src)==base['image']['sha256'] and shutil.disk_usage(R).free>6*1024**3
out.mkdir(); original=Ext4(src,out); image=out/'system.img'
subprocess.run(['cp','--reflink=auto','--sparse=always',str(src),str(image)],check=True)
cmds=[]; files={}
for abi in ('bin',):
 path='/system/bin/surfaceflinger';new=R/'work/out-gapps/target/product/lya_ack/system/bin/surfaceflinger';old=out/(abi+'-old.so');original.dump(path,old)
 assert new.is_file() and sha(old)!=sha(new)
 readelf=R/'work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/llvm-readelf'
 def dyn(p):
  x=subprocess.check_output([str(readelf),'-d',str(p)],text=True)
  return sorted(line.split('Shared library: [',1)[1].split(']',1)[0] for line in x.splitlines() if 'Shared library: [' in line)
 assert dyn(old)==dyn(new),abi
 label=out/(abi+'.label');original.command('ea_get -f '+debug_quote(str(label))+' '+debug_quote(path)+' security.selinux');assert label.read_bytes().endswith(b'\0')
 stat=original.stat(path);mode=stat['mode'];assert mode in (0o644,0o755)
 cmds += ['rm '+path,'write '+debug_quote(str(new))+' '+path,'set_inode_field '+path+' mode 0'+format(0o100000|mode,'o'),'set_inode_field '+path+' uid 0','set_inode_field '+path+' gid 0','ea_set -f '+debug_quote(str(label))+' '+path+' security.selinux']
 files[path]={'old_sha256':sha(old),'new_sha256':sha(new),'label':label.read_bytes().decode().rstrip('\0'),'mode':oct(mode),'needed':dyn(new)}
batch=out/'commands';batch.write_text('\n'.join(cmds)+'\n');r=subprocess.run(['debugfs','-w','-f',str(batch),str(image)],capture_output=True,text=True);(out/'debugfs.log').write_text(r.stdout+r.stderr);assert r.returncode==0 and not any(x in r.stderr for x in ("Couldn't",'File not found','No space left','while writing')),r.stderr
fs=Ext4(image,out)
for path,v in files.items():
 data=fs.read(path,limit=64*1024**2);assert hashlib.sha256(data).hexdigest()==v['new_sha256'];assert fs.stat(path)['mode']==int(v['mode'],8)
 label=out/'check.label';fs.command('ea_get -f '+debug_quote(str(label))+' '+debug_quote(path)+' security.selinux');assert label.read_bytes()==(v['label']+'\0').encode()
r=subprocess.run(['e2fsck','-fn',str(image)],capture_output=True,text=True);(out/'e2fsck.log').write_text(r.stdout+r.stderr);assert r.returncode==0
result={'status':'system_surfaceflinger_derivative_built_not_device_tested','image':{'path':str(image.relative_to(R)),'sha256':sha(image),'bytes':image.stat().st_size},'base_image':base['image'],'files':files,'inputs':{str(x.relative_to(R)):sha(x) for x in [Path(__file__).resolve(),base_report,out/'commands',out/'debugfs.log',out/'e2fsck.log']},'limitations':['Only dependency names compared; full ABI compatibility is not established.','No Android boot or complete system/vendor compatibility check.']};report.write_text(json.dumps(result,indent=2)+'\n');print('CLIENT_FENCE_DIAGNOSTIC_SYSTEM_PREPARED',result['image']['sha256'])
