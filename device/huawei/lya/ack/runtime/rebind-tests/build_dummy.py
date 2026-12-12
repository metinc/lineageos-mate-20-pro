#!/usr/bin/env python3
"""Build disposable-key USB-rebind fixture from production source; never flash."""
import hashlib,json,stat,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/'scripts/prepare_ack_usb_initramfs.py').is_file())
WORK=ROOT/'work/kernel-ack-6.18/usb-rebind-reproducible'
WORK.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(ROOT/'scripts'))
import prepare_ack_usb_initramfs as original
from prepare_ack_usb_startup_initramfs import read_archive,verify_entries,stage_files
from prepare_ack_recovery_runtime import elf_info
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
baseline=ROOT/'artifacts/ack-usb-startup-initramfs-517b78e82b78-388036bd0856'
old=json.loads((baseline/'manifest.json').read_text());payload=(baseline/'lya-usb-startup-initramfs.cpio').read_bytes()
assert hashlib.sha256(payload).hexdigest()==old['cpio_sha256']=='517b78e82b788a69c11ce2fb08a76569d45f9226f106844b41f4e5d0ae58f52a'
files=read_archive(payload);verify_entries(files,old['entries'])
original.RUNTIME=WORK/'runtime-source';original.RUNTIME.mkdir(parents=True,exist_ok=True)
for name in ['init.cpp','rebind.h','properties.cpp','socket_filter.h','test_socket_filter.cpp']:
 (original.RUNTIME/name).write_bytes((HERE.parent/name).read_bytes())
(original.RUNTIME/'test_usbfs.cpp').write_bytes((HERE/'test_rebind_usbfs.cpp').read_bytes())
original.WORKDIR=WORK/'build/dummy';original.WORKDIR.mkdir(parents=True,exist_ok=True)
for name in ['properties.cpp','socket_filter.h','test_socket_filter.cpp']:
 assert (original.RUNTIME/name).read_bytes()==(ROOT/'device/huawei/lya/ack/runtime'/name).read_bytes()
public,keys=original.disposable_keys();key,keyinfo=original.public_key(public)
binary,property_test,commands,sources=original.compile_runtime(True)
assert elf_info(binary)==old['supervisor']['elf_info']
files['sbin/lya-usb-init']=(stat.S_IFREG|0o755,binary.read_bytes(),0,0)
files['adb_keys']=(stat.S_IFREG|0o444,key,0,0)
files['etc/lya-udc']=(stat.S_IFREG|0o444,b'dummy_udc.0\n',0,0)
files['test']=(stat.S_IFDIR|0o755,b'',0,0)
for name,path in [('test/trusted.pem',keys/'trusted.pem'),('test/untrusted.pem',keys/'untrusted.pem'),('system/bin/lya-usb-test',original.WORKDIR/'test_usbfs'),('system/bin/lya-property-test',property_test),('system/bin/lya-socket-probe',original.WORKDIR/'socket-probe')]:
 files[name]=(stat.S_IFREG|(0o400 if name.endswith('.pem') else 0o755),path.read_bytes(),0,0)
for source in [Path(__file__),HERE.parent/'init.cpp',HERE.parent/'rebind.h',HERE/'test_rebind_usbfs.cpp',HERE/'test_system.py']:
 sources[str(source.relative_to(ROOT))]=sha(source)
# Every original recovery ELF and the early static wrapper stay byte-identical.
allowed={'sbin/lya-usb-init','adb_keys','etc/lya-udc'}
oldfiles=read_archive(payload)
assert all(files[n]==item for n,item in oldfiles.items() if n not in allowed)
entries=[(n,*files[n]) for n in sorted(files,key=lambda n:(not stat.S_ISDIR(files[n][0]),n.count('/'),n))]
cpio=original.archive(entries);digest=hashlib.sha256(cpio).hexdigest()
bundle=hashlib.sha256(json.dumps(sources,sort_keys=True).encode()).hexdigest()[:8]
artifact=WORK/'artifacts'/(digest[:16]+'-'+bundle);artifact.mkdir(parents=True,exist_ok=True)
path=artifact/'initramfs.cpio';assert not path.exists() or path.read_bytes()==cpio;path.write_bytes(cpio)
stage_files(artifact/'root',entries)
report={**old,'status':'production_source_dummy_rebind_fixture_built_not_device_allowed','dummy_test_only':True,'physical_device_allowed':False,'ready_for_kernel_integration':False,'contains_disposable_test_private_keys':True,'exact_udc':'dummy_udc.0','cpio_sha256':digest,'source_hashes':sources,'compile_commands':commands,'supervisor_sha256':sha(binary),'baseline_cpio_sha256':old['cpio_sha256'],'recovery_elf_and_static_wrapper_unchanged':True,'public_key':keyinfo,'entries':{n:{'mode':oct(m),'bytes':len(v),'sha256':hashlib.sha256(v).hexdigest(),'uid':0,'gid':0,'rdev_major':ma,'rdev_minor':mi} for n,m,v,ma,mi in entries}}
report['associated_qemu_usb_evidence']=None
report.pop('qemu_evidence',None)
report['historical_manifest']={'path':str((baseline/'manifest.json').relative_to(ROOT)),'sha256':sha(baseline/'manifest.json')}
report['supervisor']={**old['supervisor'],'sha256':sha(binary),'byte_identical_to_original':False,'source':str((original.RUNTIME/'init.cpp').relative_to(ROOT)),'helper':str((original.RUNTIME/'rebind.h').relative_to(ROOT)),'dummy_test_launcher_enabled':True}
report['limits']=['Disposable-key dummy-only fixture for supervisor rebind testing; never allowed on a physical phone.','Recovery ELFs and early static wrapper are unchanged; the Bionic supervisor and dummy host test are new production-source test builds.']
text=json.dumps(report,indent=2)+'\n';manifest=artifact/'manifest.json';assert not manifest.exists() or manifest.read_text()==text;manifest.write_text(text)
(WORK/'dummy-artifact.json').write_text(json.dumps({'cpio':str(path.relative_to(ROOT)),'sha256':digest,'manifest':str(manifest.relative_to(ROOT))},indent=2)+'\n')
print('DUMMY_REBIND_BUILT',path,digest)
