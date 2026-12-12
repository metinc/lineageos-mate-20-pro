#!/usr/bin/env python3
"""Verify/package the exact shared-supply stage; no device connection or writes."""
import gzip,hashlib,json,struct,subprocess
from pathlib import Path
from ack_geometry import target_build,target_report,target_source
from collect_lya_usb_reference import fdt_nodes
from prepare_ack_usb_observe_test import REPORT_STATUSES,verify_host_reports,package_stock
from sync_ack_build import ROOT,WORK
from verify_ack_early import require,sha

TARGET='lya_ufs_resources'
FILES=ROOT/'device/huawei/lya/ack/ufs'


def identity(p):
 return {'path':str(p.relative_to(ROOT)),'sha256':sha(p),'bytes':p.stat().st_size}


def main():
 out=target_build(TARGET);raw=(out/'Image').read_bytes();packed=(out/'Image.gz').read_bytes()
 require(gzip.decompress(packed)==raw,'gzip differs')
 require(raw[56:60]==b'ARM\x64','Not ARM64 Image')
 offset,size,flags=struct.unpack_from('<3Q',raw,8)
 require(offset==0x80000 and flags&7==2 and len(raw)<=size and offset+size<0x10000000,'Image placement differs')
 config=gzip.decompress(raw[raw.index(b'IKCFG_ST')+8:raw.index(b'IKCFG_ED')]);lines=config.decode().splitlines()
 require(config==(out.parent/(TARGET+'_config/out_dir/.config')).read_bytes(),'Embedded config differs')
 for line in (FILES/'lya_ufs_resources.fragment').read_text().splitlines():
  if line.startswith('CONFIG_') or (line.startswith('# CONFIG_') and line.endswith(' is not set')):
   require(line in lines,'Missing resource setting: '+line)
 for line in ['CONFIG_CFI=y','CONFIG_SHADOW_CALL_STACK=y','CONFIG_HUAWEI_LYA_UFS_PMIC_ADOPT=y','CONFIG_HUAWEI_LYA_UFS_RESOURCE_STAGE=y']:
  require(line in lines,'Missing protection/selection: '+line)
 syms={p[2]:int(p[0],16) for line in (out/'System.map').read_text().splitlines() if len(p:=line.split())==3}
 pos=syms['__dtb_start']-syms['_text'];magic,length=struct.unpack_from('>II',raw,pos)
 require(magic==0xd00dfeed,'Missing DT')
 dt=raw[pos:pos+length];nodes=fdt_nodes(dt)
 baseline=ROOT/'artifacts/kernel-ack-usb-rebind-test-756988ac66fb-7f5d9e5dee76'
 old=fdt_nodes((baseline/'embedded.dtb').read_bytes());pmic='/spmi/pmic@9'
 for path,props in old.items():
  expected=dict(props)
  if path==pmic:
   expected['compatible']=b'hisilicon,hi6421v700-lya-usb-ufs-adopt\0'
   expected.pop('hisilicon,adopt-enabled-ldo23')
   expected['hisilicon,adopt-enabled-ufs-usb']=b''
  require(nodes.get(path)==expected,'Unexpected existing DT property change: '+path)
 require(set(nodes)-set(old)=={pmic+'/regulators/ldo15'},'Unexpected new DT node')
 require(nodes[pmic+'/regulators/ldo15']['regulator-min-microvolt']==struct.pack('>I',2950000),'Wrong LDO15 voltage')
 require(nodes[pmic+'/regulators/ldo15']['regulator-max-microvolt']==struct.pack('>I',2950000),'Wrong LDO15 maximum')
 require('regulator-always-on' in nodes[pmic+'/regulators/ldo15'],'Rail retention missing')
 require('hisilicon,allow-writes' not in nodes['/spmi'],'SPMI writes must remain disabled')
 require(not any(p.lower().startswith('/ufs@') for p in nodes),'Must not instantiate UFS controller yet')
 archive=target_source(TARGET)/'usr/lya-usb-rebind-initramfs.cpio'
 series=json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
 require(sha(archive)==series['generated_files']['usr/lya-usb-rebind-initramfs.cpio'] and archive.read_bytes() in raw,'USB/auth initramfs changed')
 require('lya_joint_probe' in syms,'Shared PMIC driver not linked')
 reports={n:json.loads(target_report(n,TARGET).read_text()) for n in REPORT_STATUSES}
 coverage=verify_host_reports(reports,syms,lines,target=TARGET,pinned_outputs={n:sha(out/n) for n in ['Image','vmlinux']},source=target_source(TARGET))
 inputs=json.loads((WORK/'ufs-port/kernel-inputs.json').read_text())
 for p,digest in inputs['prepared_files'].items():require(sha(target_source(TARGET)/p)==digest,'Source changed: '+p)
 for p,digest in inputs['parent_inputs'].items():require(sha(ROOT/p)==digest,'Parent input changed: '+p)
 supply_path=ROOT/'reports/kernel-ack-ufs-supply-tests.json';supply=json.loads(supply_path.read_text())
 require(supply['status']=='actual_shared_supply_driver_host_tests_passed','Supply tests failed')
 for p,digest in supply['inputs'].items():require(sha(ROOT/p)==digest,'Supply test input changed: '+p)
 lifetime_path=ROOT/'reports/kernel-ack-built-in-dt-lifetime-tests.json'
 lifetime=json.loads(lifetime_path.read_text())
 require(lifetime['status']=='actual_setup_and_copy_helpers_host_test_passed','DT lifetime tests failed')
 for p,digest in lifetime['inputs'].items():require(sha(ROOT/p)==digest,'DT lifetime input changed: '+p)
 require('unflatten_and_copy_device_tree' in syms,'Built-in DT copy helper not linked')
 objdump=WORK/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/llvm-objdump'
 setup_disassembly=subprocess.check_output([str(objdump),'-d','--disassemble-symbols=setup_arch',str(out/'vmlinux')],text=True)
 require('<unflatten_and_copy_device_tree>' in setup_disassembly,'Linked setup_arch does not call the DT lifetime helper')
 image=package_stock(packed);digest=hashlib.sha256(image).hexdigest();dest=ROOT/'artifacts'/('kernel-ack-ufs-resources-'+digest[:12]);dest.mkdir(exist_ok=True)
 outputs={'kernel.img':image,'Image':raw,'Image.gz':packed,'embedded.dtb':dt,'kernel.config':config}
 for n,data in outputs.items():
  p=dest/n;require(not p.exists() or p.read_bytes()==data,'Refusing artifact replacement');p.write_bytes(data)
 for n in ['vmlinux','System.map']:
  p=dest/n;data=(out/n).read_bytes();require(not p.exists() or p.read_bytes()==data,'Refusing ELF replacement');p.write_bytes(data)
 report={'status':'host_verified_resource_stage_not_hardware_tested','target':TARGET,'coverage':coverage,
         'kernel':identity(dest/'kernel.img'),'artifacts':{n:identity(dest/n) for n in [*outputs,'vmlinux','System.map']},
         'test_reports':{n:identity(target_report(n,TARGET)) for n in REPORT_STATUSES},'supply_test':identity(supply_path),
         'dt_lifetime_test':identity(lifetime_path),
         'source_manifest':identity(WORK/'ufs-port/kernel-inputs.json'),'source_inputs':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),ROOT/'scripts/prepare_ack_usb_observe_test.py',ROOT/'scripts/ack_geometry.py']},
         'spmi_writes_enabled':False,'ufs_controller_instantiated':False,'hardware_tested':False,
         'fallback_kernel_sha256':'8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689',
         'required_ramdisk_sha256':'47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25',
         'limits':['Resource stage validates shared read-only supply adoption and USB continuation, not UFS access or Android graphics.','Firmware/HHEE and real PMIC/regulator hardware are absent in host/QEMU tests.']}
 text=json.dumps(report,indent=2)+'\n';(ROOT/'reports/kernel-ack-ufs-resources-preparation.json').write_text(text);(dest/'manifest.json').write_text(text)
 print('ACK_UFS_RESOURCES_PREPARED',identity(dest/'kernel.img'))
if __name__=='__main__':main()
