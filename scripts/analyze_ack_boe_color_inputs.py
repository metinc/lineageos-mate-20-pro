#!/usr/bin/env python3
"""Compare read-only V501 GET capture to old/new BOE source LUTs; no LUT values output."""
import hashlib,json,re,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/display-reliability/color-inputs'
PANELS=[ROOT/'work/kernel/source/drivers/devkit/lcdkit/lcdkit3.0/laya_tugl_boe_r66451_6p39_1440plus_cmd.h',ROOT/'work/reference/huawei-lya-harmony4/panel-selected/Code_Opensource/kernel/drivers/devkit/lcdkit/lcdkit3.0/laya_tugl_boe_r66451_laya.h']
def tables(path):
 result={}
 for m in re.finditer(r'static u32 (\w+)((?:\s*\[[^\]]*\])+)\s*=\s*\{([\s\S]*?)\};',path.read_text()):
  name=re.search(r'(gamma_lut_table_[RGB]|igm_lut_table_[RGB]|gmp_lut_table_(?:low32bit|high4bit)|xcc_table)$',m[1])
  if not name:continue
  body=re.sub(r'//[^\n]*|/\*[\s\S]*?\*/','',m[3])
  result[name[1]]=[int(x,0) for x in re.findall(r'0x[0-9a-fA-F]+|\b\d+\b',body)]
 assert len(result)==9
 return result
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 capture=BASE/'reference-color.bin';data=capture.read_bytes()
 assert len(data)==48684
 header=struct.unpack('<8I',data[:32])
 assert header==(0x4c594143,1,0x46d04d62,1744,257,4913,12,13),header
 identity=(BASE/'reference-identity.txt').read_text().splitlines()
 assert 'uid=0(root)' in identity[0] and identity[2]=='1'
 assert identity[3].startswith('94c51395b5626df38274c148783e1893cc87f39ed02b707c1e5382665da53abc')
 names=[('gamma_'+c,'gamma_lut_table_'+c,257) for c in 'RGB']
 names += [('gamma_pre_'+c,'gamma_lut_table_'+c,257) for c in 'RGB']
 names += [('degamma_'+c,'igm_lut_table_'+c,257) for c in 'RGB']
 names += [('GMP_low32','gmp_lut_table_low32bit',4913),('GMP_high4','gmp_lut_table_high4bit',4913),('XCC','xcc_table',12),('XCC_pre','xcc_table',12)]
 refs=[tables(p) for p in PANELS];off=32;chunks=[]
 from collect_lya_usb_reference import fdt_nodes
 dtb=ROOT/'work/root-recovery-20261111/ufs-reference/live.dtb'
 props=fdt_nodes(dtb.read_bytes())['/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd']
 assert int.from_bytes(props['lcd-kit,gamma-cal-support'],'big')==0
 for key in ('gamma_lut_table_R','gamma_lut_table_G','gamma_lut_table_B','igm_lut_table_R','igm_lut_table_G','igm_lut_table_B'):
  assert refs[1][key]==[i*16 for i in range(256)]+[4095]
 for name,key,count in names:
  raw=data[off:off+count*4];vals=list(struct.unpack('<'+'I'*count,raw));off+=len(raw)
  assert 0xdeadbeef not in vals
  assert len(refs[0][key])==len(refs[1][key])==count
  chunks.append({'name':name,'words':count,'sha256':hashlib.sha256(raw).hexdigest(),'matches_EMUI9_source':vals==refs[0][key],'matches_HarmonyOS4_source':vals==refs[1][key]})
 assert off==len(data)
 assert all(c['matches_EMUI9_source'] for c in chunks)
 assert all(c['matches_HarmonyOS4_source']==(c['name'].startswith(('GMP','XCC'))) for c in chunks)
 inputs=[dtb,capture,BASE/'reference-identity.txt',BASE/'color-get',BASE/'build.json',ROOT/'scripts/ack_reference_color_get.c',ROOT/'scripts/build_ack_reference_color_get.py',Path(__file__),*PANELS]
 report={'status':'reference_configured_color_inputs_captured_not_active_hardware_LUTs','boot_id':identity[1],'kernel_build_id':'ca2af5b7bcf5abfad4c633551c2e56d20d0793f2','ioctl':{'request':hex(header[2]),'struct_bytes':header[3],'path':'/dev/graphics/fb2','operation':'HISIFB_EFFECT_INFO_GET only, O_RDONLY'},'chunks':chunks,'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}, 'findings':['All13 returned chunks exactly match the installed-generation EMUI9 BOE panel source.','Gamma/degamma (including the pre-table copies returned by GET) differ from HarmonyOS4; GMP and XCC match both. Preserve verified installed curves when porting newer sequencing.','Installed DT gamma-cal-support0 excludes the optional reserved-memory gamma replacement path; dynamic runtime hardware contents are still outside this GET evidence.'], 'limitations':['GET returns panel-info configured tables. It does not sample live hardware SRAM or dynamic runtime gamma, and does not establish ACK reconstruction.','Raw captured LUTs remain under ignored work/. No effect SET/MODULE_INIT, MMIO write or flash is performed by this helper.']}
 (ROOT/'reports/ack-boe-color-inputs-reference.json').write_text(json.dumps(report,indent=2)+'\n')
 for c in chunks:print(c['name'],c['words'],'EMUI9='+str(c['matches_EMUI9_source']),'HarmonyOS4='+str(c['matches_HarmonyOS4_source']))
if __name__=='__main__':main()
