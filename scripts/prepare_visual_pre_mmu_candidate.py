#!/usr/bin/env python3
"""Local-only second checkpoint on the rebuilt image; requires stock control."""
from pathlib import Path
import sys,json,gzip,struct,datetime,hashlib,re
r=Path(__file__).resolve().parents[1]
from prepare_visual_pre_mmu_control import branch
from prepare_visual_kernel_control import run,sha,TOOL
w=r/'work/kernel-visual-diag/pre-mmu';out=r/'artifacts/kernel-visual-pre-mmu-candidate-20261108'
c=json.loads((r/'reports/kernel-visual-pre-mmu-control.json').read_text());e=json.loads((r/'reports/kernel-visual-pre-mmu-stock-device-test.json').read_text())
assert e['status']=='stock_pre_mmu_control_passed_both_markers_observed'
assert e['user_observation']['green_bar_seen'] and e['user_observation']['white_bar_seen'] and e['android_boot_completed']
assert e['candidate_sha256']==c['files']['kernel.img']['sha256']
obj=w/'pre-mmu.o';assert sha(obj.read_bytes())==c['stage2_object_sha256']
stock_stub=(w/'pre-mmu.bin').read_bytes();assert sha(stock_stub)==c['stage2_sha256']
parent=r/'artifacts/kernel-visual-candidate-20261108/kernel.img';original=parent.read_bytes();assert sha(original)=='60507ff6a120de273f5ba35130d28585d46d860d8e2b9500ca9821c673e79a74'
size=struct.unpack_from('<I',original,8)[0];raw=gzip.decompress(original[2048:2048+size]);hook=0x1e1001c;resume=0x138f2c0;stage=0x800;assert struct.unpack_from('<I',raw,hook)[0]==branch(hook,resume)==0x17d5fca9;assert raw[stage:4096]==bytes(4096-stage)
linked=w/'candidate-pre-mmu.elf';blob_path=w/'candidate-pre-mmu.bin';run(str(TOOL)+'ld','-Ttext='+hex(stage),'--defsym=lya_stage2_resume='+hex(resume),'-e','lya_stage2','-o',linked,obj);run(str(TOOL)+'objcopy','-O','binary','-j','.text',linked,blob_path);blob=blob_path.read_bytes();reloc=int(c['stage2_resume_relocation'],16)
assert len(blob)==len(stock_stub) and stage+len(blob)<=4096
assert blob[:reloc]==stock_stub[:reloc] and blob[reloc+4:]==stock_stub[reloc+4:]
assert struct.unpack_from('<I',blob,reloc)[0]==branch(stage+reloc,resume)
(w/'candidate-pre-mmu-disassembly.txt').write_text(run(str(TOOL)+'objdump','-d',linked))
changed=bytearray(raw);changed[stage:stage+len(blob)]=blob;struct.pack_into('<I',changed,hook,branch(hook,stage));assert changed[:stage]==raw[:stage] and changed[stage+len(blob):hook]==raw[stage+len(blob):hook] and changed[hook+4:]==raw[hook+4:];assert len(changed)==len(raw)
gz=gzip.compress(changed,compresslevel=9,mtime=0);metadata=0xf27000;assert original[metadata:metadata+4]==b'AVB0' and 2048+len(gz)<metadata
image=bytearray(original);image[2048:metadata]=gz+bytes(metadata-2048-len(gz));struct.pack_into('<I',image,8,len(gz));image[576:608]=hashlib.sha1(gz+struct.pack('<I',len(gz))+bytes(12)).digest()+bytes(12);assert image[metadata:]==original[metadata:]
header=bytearray(image[:2048]);header[8:12]=original[8:12];header[576:608]=original[576:608];assert header==original[:2048];assert gzip.decompress(image[2048:2048+len(gz)])==changed
out.mkdir(exist_ok=True);(out/'kernel.img').write_bytes(image);(out/'Image.gz').write_bytes(gz);(out/'pre-mmu.S').write_bytes((w/'pre-mmu.S').read_bytes())
d={'status':'prepared_with_stock_validated_second_checkpoint','built_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'parent_sha256':sha(original),'stock_control_report':'reports/kernel-visual-pre-mmu-stock-device-test.json','hook_offset':hex(hook),'hook_original_instruction':'0x17d5fca9','resume_offset':hex(resume),'stage2_offset':hex(stage),'stage2_size':len(blob),'stage2_sha256':sha(blob),'same_stage2_except_resume_branch':True,'original_green_entry_marker_unchanged':True,'additional_raw_changed_ranges':[[stage,stage+len(blob)],[hook,hook+4]],'kernel_release':'4.9.148-lya-diag-20261108+','module_set_unchanged':True,'required_ramdisk_sha256':'b3751029679dfcb4a09a5131eeaf269c67cc80408e25c6dd7e5c870425d29183','files':{'kernel.img':{'bytes':len(image),'sha256':sha(image)},'Image.gz':{'bytes':len(gz),'sha256':sha(gz)}},'limitations':['Checkpoint before MMU enable only; not a boot fix']}
s=json.dumps(d,indent=2)+'\n';(out/'manifest.json').write_text(s);(r/'reports/kernel-visual-pre-mmu-candidate-preparation.json').write_text(s);print('PREPARED_PRE_MMU_CANDIDATE',sha(image))
