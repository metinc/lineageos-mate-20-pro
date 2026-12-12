#!/usr/bin/env python3
"""Generate checked color-init writes from firmware-verified BOE source inputs."""
from pathlib import Path
import hashlib,json,struct
from analyze_ack_boe_color_inputs import ROOT,PANELS,tables

def profile():
    report=json.loads((ROOT/'reports/ack-boe-color-inputs-reference.json').read_text())
    paths=[PANELS[0],PANELS[1],ROOT/'work/display-reliability/color-inputs/reference-color.bin',ROOT/'work/root-recovery-20261111/ufs-reference/live.dtb']
    inputs={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    for p,h in inputs.items():
        if report['inputs'][p]!=h:raise ValueError('Color input identity changed: '+p)
    old,new=map(tables,PANELS)
    raw=paths[2].read_bytes();assert struct.unpack('<8I',raw[:32])==(0x4c594143,1,0x46d04d62,1744,257,4913,12,13)
    expected=[old['gamma_lut_table_'+c] for c in 'RGB']*2+[old['igm_lut_table_'+c] for c in 'RGB']+[old['gmp_lut_table_low32bit'],old['gmp_lut_table_high4bit'],old['xcc_table'],old['xcc_table']]
    assert raw[32:]==b''.join(struct.pack('<'+'I'*len(v),*v) for v in expected)
    from collect_lya_usb_reference import fdt_nodes
    props=fdt_nodes(paths[3].read_bytes())['/huawei,lcd_config/lcd_kit_laya_tugl_boe_r66451_6p39_1440plus_cmd']
    for name,value in [('gamma-support',1),('gmp-support',1),('xcc-support',1),('gamma-cal-support',0),('color-temp-rectify-support',0),('comform-mode-support',0)]:assert int.from_bytes(props['lcd-kit,'+name],'big')==value
    for name in ('gamma-pre-support','xcc-pre-support'):assert int.from_bytes(props.get('lcd-kit,'+name,b'\0'*4),'big')==0
    for key in ('gmp_lut_table_low32bit','gmp_lut_table_high4bit','xcc_table'):assert old[key]==new[key]
    rows=[]
    def add(off,mask,value,flip=0):rows.append([off,mask,value,flip])
    def lut(base,key):
        for i in range(128):
            for c,delta in zip('RGB',[0,0x400,0x800]):
                v=old[key+c];assert len(v)==257 and all(0<=x<=4095 for x in v)
                add(base+delta+i*4,0xffffffff,v[i*2]|v[i*2+1]<<16)
        for c,delta in zip('RGB',[0x200,0x600,0xa00]):add(base+delta,0xffff,old[key+c][-1])
    add(0x70950,1,0);lut(0x78000,'igm_lut_table_');add(0x70958,1,0,1);add(0x70950,1,1)
    assert old['xcc_table']==[0,32768,0,0,0,0,32768,0,0,0,0,32768]
    for i,v in enumerate(old['xcc_table']):add(0x70900+i*4,0xffffffff,v)
    add(0x70934,1,1)
    for i,(lo,hi) in enumerate(zip(old['gmp_lut_table_low32bit'],old['gmp_lut_table_high4bit'])):
        assert hi<=15
        add(0xa0000+i*8,0xffffffff,lo);add(0xa0004+i*8,0xffffffff,hi)
    add(0x709a8,1,0,2);add(0x709a0,1,0)
    add(0x70600,3,0);lut(0x71000,'gamma_lut_table_');add(0x70608,1,0,3);add(0x70600,3,1)
    assert len(rows)==10621
    last={r[0]:i for i,r in enumerate(rows)}
    # Low2 bits index dynamic selector expectation; bit2 marks final field.
    # Bit3 batches GMP verification before selector commitment; bit4 marks SRAM.
    rows=[(off,mask,value,flip|(4 if last[off]==i else 0)|(8 if 0xa0000<=off<0xa9988 else 0)|(16 if (0x71000<=off<0x71c00 or 0x78000<=off<0x78c00 or off>=0xa0000) else 0)) for i,(off,mask,value,flip) in enumerate(rows)]
    inputs['scripts/analyze_ack_boe_color_inputs.py']=hashlib.sha256((ROOT/'scripts/analyze_ack_boe_color_inputs.py').read_bytes()).hexdigest()
    inputs['scripts/ack_boe_color_profile.py']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    return rows,inputs

def header():
    rows,inputs=profile()
    text='/* Generated from pinned firmware-verified BOE inputs; do not edit. */\n'
    text+='static const struct lya_color_field lya_boe_color_profile[] = {\n'
    text+=''.join('\t{0x%x,0x%x,0x%x,%d},\n'%r for r in rows)+'};\n'
    return text.encode(),inputs
if __name__=='__main__':
    out=ROOT/'work/display-reliability/color-lut';out.mkdir(parents=True,exist_ok=True)
    data,inputs=header();(out/'lya-boe-color-profile.h').write_bytes(data)
    (out/'profile-inputs.json').write_text(json.dumps(inputs,indent=2)+'\n')
    print('BOE_COLOR_PROFILE_GENERATED',len(profile()[0]),'writes')
