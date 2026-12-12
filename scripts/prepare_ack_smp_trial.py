#!/usr/bin/env python3
"""Package the explicitly shortened SMP trial with honest evidence labels."""
import argparse, gzip, hashlib, json, struct
from pathlib import Path
from elftools.elf.elffile import ELFFile
from ack_geometry import target_build, target_report
from prepare_ack_usb_observe_test import package_stock
from verify_ack_ufs_resources_device import build_id

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--kernel-inputs',type=Path,default=BASE/'keymint-test-v42/kernel-inputs.json')
manifest_path=parser.parse_args().kernel_inputs.resolve()
manifest=json.loads(manifest_path.read_text())
assert 2 <= manifest['boot_cpus'] <= 8 and manifest['fast_handoff']
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def identity(p):return {'path':str(p.relative_to(ROOT)),'sha256':sha(p),'bytes':p.stat().st_size}
for group,prefix in [('prepared_files',BASE/'keymint-kernel'),('parent_inputs',ROOT)]:
 for name,digest in manifest[group].items():assert sha(prefix/name)==digest,name
out=target_build('lya_keymint_test');raw=(out/'Image').read_bytes();packed=(out/'Image.gz').read_bytes()
assert gzip.decompress(packed)==raw and raw[56:60]==b'ARM\x64'
config=gzip.decompress(raw[raw.index(b'IKCFG_ST')+8:raw.index(b'IKCFG_ED')]);assert f"maxcpus={manifest['boot_cpus']}".encode() in config
assert 'Build completed successfully' in (manifest_path.parent/'kernel-build.log').read_text()
host={}
for name in ('idmap-host-tests','boot-map-host-tests','checkpoint-placement'):
 p=target_report(name,'lya_keymint_test');r=json.loads(p.read_text());assert r['image_sha256']==sha(out/'Image')
 if name=='checkpoint-placement':assert r['vmlinux_sha256']==sha(out/'vmlinux')
 host[name]=identity(p)
symbols={w[2]:int(w[0],16) for line in (out/'System.map').read_text().splitlines() if len(w:=line.split())==3}
offset=symbols['__dtb_start']-symbols['_text'];magic,size=struct.unpack_from('>II',raw,offset);assert magic==0xd00dfeed
dt=raw[offset:offset+size];image=package_stock(packed);digest=hashlib.sha256(image).hexdigest()
dest=ROOT/'artifacts'/('kernel-ack-keymint-test-'+digest[:12]);dest.mkdir(exist_ok=True)
outputs={'kernel.img':image,'Image':raw,'Image.gz':packed,'vmlinux':(out/'vmlinux').read_bytes(),'System.map':(out/'System.map').read_bytes(),'embedded.dtb':dt,'kernel.config':config}
for name,data in outputs.items():
 path=dest/name;assert not path.exists() or path.read_bytes()==data;path.write_bytes(data)
with (out/'vmlinux').open('rb') as stream:kernel_id=build_id(ELFFile(stream).get_section_by_name('.notes').data())
r={'status':'smp_candidate_repeated_mmu_tests_omitted_not_device_tested','target':'lya_keymint_test','kernel':identity(dest/'kernel.img'),'kernel_build_id':kernel_id,'artifacts':{n:identity(dest/n) for n in outputs},'source_manifest':identity(manifest_path),'source_inputs':{str(Path(__file__).resolve().relative_to(ROOT)):sha(Path(__file__).resolve())},'host_reports':host,'driver_tests':{},'hardware_tested':False,'ufs_access_verified':False,'android_boot_verified':False,'repeated_mmu_checks_omitted':True,'fallback_kernel_sha256':'8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689','required_ramdisk_sha256':'47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'}
(ROOT/'reports/kernel-ack-keymint-test-preparation.json').write_text(json.dumps(r,indent=2)+'\n')
print('SMP_TRIAL_PACKAGED',digest,kernel_id)
