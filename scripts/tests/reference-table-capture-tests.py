#!/usr/bin/env python3
"""Execute the optional stackless table recorder against bounded RAM fixtures.

This tests instruction behavior, not Huawei firmware or physical table contents.
No phone/device access. All build products live in a temporary directory.
"""
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
CLANG = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin'
HEADER = ROOT / 'device/huawei/lya/boot-capture'

GDB_TEST = r'''
import gdb, json, struct
from pathlib import Path
cfg = json.loads(Path(CONFIG).read_text())
inf = gdb.selected_inferior()
MASK = (1 << 64) - 1
SLOT, LO, HI = 0x200000, 0x80000, 0x180000
pack = lambda v: struct.pack('<Q', v & MASK)
field = lambda i: 8 + i * 8
def put(buf, at, v): buf[at:at+8] = pack(v)
def get(buf, at): return struct.unpack_from('<Q', buf, at)[0]
def reg(n): return int(gdb.parse_and_eval('$'+n)) & MASK
def run(case):
    bits = case.get('bits',39)
    level0 = (48-bits)//9
    high = cfg['base'] + 0x10000 + (0x80000 if cfg['ack'] else case.get('x23',0))
    tcr = (64-bits) | ((64-bits)<<16) | (2<<30) | (2<<32)
    roots = [0x100000,0x104000]
    words = {}
    def map_page(root, va):
        table = root
        for level in range(level0,4):
            at = table + (((va >> (39-9*level)) & 511)*8)
            if level==3: words[at] = 0x80703
            else:
                words[at] = (table+4096) | 3
                table += 4096
    map_page(roots[0],0x80000)
    map_page(roots[1],high)
    va0 = 0x80000
    mutate = case['name']
    if mutate=='below_span': roots[0]=LO-4096
    if mutate=='at_end': roots[0]=HI
    if mutate=='last_page':
        roots[0]=HI-4096
        words[roots[0]]=0
    if mutate=='unaligned': roots[0]|=8
    if mutate=='asid_cnp': roots[0]|=(0x1234<<48)|1
    if mutate=='child_outside': words[0x100000]=HI|3
    if mutate=='child_reserved': words[0x100000]=(0x101000|3|4)
    if mutate=='child_52bit': words[0x100000]=(0x101000|3|(1<<48))
    if mutate=='invalid': words[0x100000]=0
    if mutate=='l1_block': words[0x100000]=0x701
    if mutate=='l0_block': words[0x100000]=0x701
    if mutate=='l3_bad_type':
        at=0x100000+(3-level0)*4096+((va0>>12)&511)*8
        words[at]=0x80701
    if mutate=='cycle':
        words[0x100000]=0x100003
        words[0x100000+((va0>>12)&511)*8]=0x100003
    if mutate=='noncanonical': va0=1<<bits
    if mutate=='epd': tcr|=1<<7
    if mutate=='ds': tcr|=1<<59
    if mutate=='ips52': tcr=(tcr&~(7<<32))|(6<<32)
    if mutate=='tg64': tcr|=1<<14
    if mutate=='tnsz': tcr=(tcr&~63)|24
    buf=bytearray(2048)
    put(buf,0,0x0123456789abcdef); put(buf,2040,0xfedcba9876543210)
    for index,value in {3:4,8:0,9:tcr,10:roots[0],11:roots[1],13:0x80000,
                        35:case.get('x23',0),44:va0}.items(): put(buf,field(index),value)
    if mutate=='mmu_on': put(buf,field(8),1)
    if mutate=='cache_on': put(buf,field(8),4)
    if mutate=='el2': put(buf,field(3),8)
    inf.write_memory(0x100000,bytes(0x80000))
    for at,value in words.items(): inf.write_memory(at,pack(value))
    inf.write_memory(SLOT,buf)
    seeds={f'x{i}':0x12345000+i*0x111 for i in range(31)}
    seeds['x9']=SLOT; seeds['sp']=0xdeadbeef
    for name,value in seeds.items():gdb.execute(f'set ${name} = {value}')
    gdb.execute('set $cpsr = 0xa00003c5')
    slot=case.get('slot',2)
    start=cfg['symbols'][f'probe{slot}']; end=cfg['symbols'][f'done{slot}']
    gdb.execute(f'set $pc = {start}')
    bp=gdb.Breakpoint('*'+hex(end),type=gdb.BP_HARDWARE_BREAKPOINT,internal=True)
    gdb.execute('continue',to_string=True); bp.delete()
    assert reg('pc')==end,(mutate,hex(reg('pc')))
    for name,value in seeds.items():
        if name not in ('x10','x11'):assert reg(name)==value,(mutate,name)
    assert reg('cpsr')&0xf0000000==0xa0000000,(mutate,'NZCV')
    actual=bytes(inf.read_memory(SLOT,2048))
    assert actual[:408]==buf[:408] and actual[736:]==buf[736:],(mutate,'storebounds')
    if slot not in (2,4):
        assert actual==buf,(mutate,'skippedslot'); return
    assert get(actual,408)==1 and get(actual,416)==LO and get(actual,424)==HI
    if mutate in ('mmu_on','cache_on','el2'):
        assert get(actual,440)==12
        assert actual[448:736]==bytes(288); return
    assert get(actual,440)==1
    expected = {'below_span':7,'at_end':7,'last_page':4,'unaligned':6,
                'child_outside':7,'child_reserved':11,'child_52bit':11,
                'invalid':4,'l1_block':2,'l0_block':5,'l3_bad_type':5,
                'noncanonical':9,'epd':10,'ds':8,'ips52':8,'tg64':8,'tnsz':8}
    status=get(actual,448+16)&255
    assert status==expected.get(mutate,3),(mutate,status)
    assert get(actual,544)==high,(mutate,'highentry',hex(get(actual,544)),hex(high))
    # Independently check every reported descriptor address/value. An invalid
    # pointer must not appear as a load; unused level pairs must remain zero.
    for base in (448,544,640):
        for level in range(4):
            at=get(actual,base+32+16*level); word=get(actual,base+40+16*level)
            if at:
                assert LO<=at<=HI-8 and at%8==0,(mutate,'readbounds',hex(at))
                assert word==words.get(at,0),(mutate,'descriptor',hex(at),hex(word))
            else:assert word==0
    if mutate not in ('ds','ips52'):
        assert get(actual,544+16)&255==3,(mutate,'highchain')
cases=[{'name':n} for n in ['valid','below_span','at_end','last_page','unaligned',
    'asid_cnp','child_outside','child_reserved','child_52bit','invalid','l1_block',
    'l3_bad_type','cycle','noncanonical','epd','ds','ips52','tg64','tnsz',
    'mmu_on','cache_on','el2']]
cases += [{'name':'valid48','bits':48},{'name':'l0_block','bits':48},
          {'name':'valid','slot':4,'x23':0x400000}]
cases += [{'name':'skip','slot':s} for s in (0,1,3,5,6)]
for case in cases:run(case)
Path(cfg['result']).write_text(json.dumps({'passed':len(cases),'ack':cfg['ack']}))
'''


def main():
    results=[]
    with tempfile.TemporaryDirectory(prefix='lya-table-test-') as tmp:
        temp=Path(tmp)
        for ack in (False,True):
            base=0xffffffc080000000 if ack else 0xffffff8008080000
            source=['#define __ASSEMBLY__ 1',f'#define LYA_BC_TABLES_LINKED_IMAGE_BASE {base}']
            if ack:source.append('#define LYA_BC_TABLES_ACK 1')
            source += ['#include "lya-boot-capture-tables.h"','.text']
            for slot in range(7):
                source += [f'.global probe{slot}',f'probe{slot}:',
                           f' lya_bc_extra_capture {slot},{slot}',
                           f'.global done{slot}',f'done{slot}:',' nop']
            source.append('.ltorg')
            (temp/'test.S').write_text('\n'.join(source)+'\n')
            (temp/'test.ld').write_text('SECTIONS { . = 0x80000; _text = .; .text : { *(.text) } __primary_switched = 0x90000; _end = 0x180000; }')
            subprocess.run([str(CLANG/'clang'),'--target=aarch64-linux-gnu','-nostdlib','-fuse-ld=lld',
                            '-Wl,-T,'+str(temp/'test.ld'),'-I'+str(HEADER),str(temp/'test.S'),
                            '-o',str(temp/'test.elf')],check=True,capture_output=True)
            subprocess.run([str(CLANG/'llvm-objcopy'),'-O','binary',str(temp/'test.elf'),str(temp/'test.bin')],check=True)
            output=subprocess.check_output([str(CLANG/'llvm-nm'),str(temp/'test.elf')],text=True)
            symbols={p[2]:int(p[0],16) for l in output.splitlines() if len(p:=l.split())==3}
            dis=subprocess.check_output([str(CLANG/'llvm-objdump'),'-d','--no-show-raw-insn',str(temp/'test.elf')],text=True)
            assert not re.search(r'\t(?:bl|blr|ret|msr|mrs|adds|subs|ands|cmp|cmn|tst)\s',dis)
            socket=temp/'gdb.sock'
            if socket.exists():socket.unlink()
            cfg={'ack':ack,'base':base,'symbols':symbols,'result':str(temp/'result.json')}
            (temp/'config.json').write_text(json.dumps(cfg))
            (temp/'run.py').write_text(GDB_TEST)
            (temp/'run.gdb').write_text('set pagination off\nset confirm off\nset architecture aarch64\n'
                f'target remote {socket}\npython CONFIG={str(temp/"config.json")!r}\n'
                f'source {temp/"run.py"}\ndetach\nquit\n')
            with (temp/'qemu.log').open('w') as log:
                proc=subprocess.Popen(['qemu-system-aarch64','-M','none','-cpu','cortex-a55','-m','64M',
                    '-display','none','-serial','none','-monitor','none','-S','-gdb',f'unix:{socket},server=on,wait=off',
                    '-device',f'loader,file={temp/"test.bin"},addr=0x80000,force-raw=on'],stdout=log,stderr=log)
                try:
                    for _ in range(100):
                        if socket.exists():break
                        if proc.poll() is not None:raise RuntimeError((temp/'qemu.log').read_text())
                        time.sleep(.02)
                    run=subprocess.run(['gdb','-nx','-batch','-x',str(temp/'run.gdb')],capture_output=True,text=True,timeout=45)
                    if run.returncode or not (temp/'result.json').exists():
                        raise RuntimeError(run.stdout+run.stderr)
                    results.append(json.loads((temp/'result.json').read_text()))
                    (temp/'result.json').unlink()
                finally:
                    proc.terminate();proc.wait(timeout=5)
    print(json.dumps({'result':'PASS','cases':results,'scope':'standalone recorder; no Huawei firmware'},indent=2))


if __name__=='__main__':main()
