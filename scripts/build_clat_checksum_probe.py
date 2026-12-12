#!/usr/bin/env python3
"""Compile descriptor-owning CLAT probes from exact Android BPF ELF sections."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'work/clat-checksum-fix'
KERNEL = ROOT/'work/kernel-screen-log/kernel/source'
CLANG = ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r596125/bin/clang'
UAPI = ROOT/'work/android/bionic/libc/kernel/uapi'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--object', type=Path, required=True)
    parser.add_argument('--tag', choices=['vanilla','gapps'], required=True)
    parser.add_argument('--work-dir', type=Path, default=WORK)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--module-report', type=Path,
                        default=ROOT/'reports/clat-checksum-module.json')
    args = parser.parse_args()
    obj = args.object.resolve()
    work = args.work_dir.resolve()
    out = args.output_dir or ROOT/('artifacts/clat-checksum-probe-'+args.tag)
    report_path = args.report or ROOT/('reports/clat-checksum-probe-'+args.tag+'.json')
    assert ROOT/'work' in work.parents
    assert any(base in out.resolve().parents for base in [ROOT/'work', ROOT/'artifacts'])
    generated = work/('probe-generated-'+args.tag)
    include = work/'probe-include/linux'
    out.mkdir(parents=True,exist_ok=True);generated.mkdir(parents=True,exist_ok=True);include.mkdir(parents=True,exist_ok=True)
    (include/'bpf.h').write_bytes((KERNEL/'include/uapi/linux/bpf.h').read_bytes())
    original = ROOT/'tests/kernel/bpf_test_run_probe.c'
    library = original.read_text();entry='__attribute__((noreturn)) void _start(void)'
    assert library.count(entry)==1
    (generated/'bpf_test_run_library.c').write_text(library.replace(entry,'__attribute__((noreturn)) void previous_test_run_start(void)'))
    chunks=['struct clat_vector { const char *section; struct bpf_insn *code; unsigned count,relocation; };\n']
    programs=[]
    with obj.open('rb') as stream:
        elf=ELFFile(stream)
        assert elf['e_machine']=='EM_BPF' and elf.little_endian
        license_bytes=elf.get_section_by_name('license').data();assert license_bytes==b'Apache 2.0\0'
        chunks.append('static const char clat_license[]={' + ','.join(str(b) for b in license_bytes) + '};\n')
        for version in ['4_9','4_14']:
            for layout in ['rawip','ether']:
                name=f'schedcls/ingress6_clat_{layout}${version}'
                sec=elf.get_section_by_name(name);data=sec.data();assert len(data)%8==0
                relocsec=elf.get_section_by_name('.rel'+name);relocs=list(relocsec.iter_relocations())
                assert len(relocs)==1 and relocs[0]['r_info_type']==1
                rel=relocs[0];symbol=elf.get_section_by_name('.symtab').get_symbol(rel['r_info_sym'])
                assert symbol.name=='clat_ingress6_map' and rel['r_offset']%8==0
                pos=rel['r_offset']//8;code=list(struct.iter_unpack('<BBhi',data))
                assert code[pos][0]==0x18 and code[pos][1]>>4==0 and code[pos][3]==0 and code[pos+1]==(0,0,0,0)
                calls=[imm for op,regs,off,imm in code if op==0x85]
                assert set(calls)<={1,23,31,39,40,50} and 31 in calls and 40 in calls
                assert (50 in calls)==(version=='4_14')
                index=len(programs)
                chunks.append(f'static struct bpf_insn clat_code_{index}[]={{\n')
                chunks.extend('INS(%d,%d,%d,%d,%d),\n'%(op,regs&15,regs>>4,off,imm) for op,regs,off,imm in code)
                chunks.append('};\n')
                # Independent serialization checks every byte prior to relocation.
                assert b''.join(struct.pack('<BBhi',op,regs,off,imm) for op,regs,off,imm in code)==data
                programs.append({'section':name,'instructions':len(code),'code_sha256':hashlib.sha256(data).hexdigest(),
                                 'relocation_instruction':pos,'map_symbol':symbol.name,'helper_calls':calls})
    chunks.append('static struct clat_vector clat_vectors[]={\n')
    for index,p in enumerate(programs):
        chunks.append('{'+json.dumps(p['section'])+f",clat_code_{index},{p['instructions']},{p['relocation_instruction']}"+'},\n')
    chunks.append('};\n');(generated/'clat_checksum_vectors.c').write_text(''.join(chunks))
    module=json.loads(args.module_report.read_text())
    assert module['status']=='signed_module_checks_passed'
    variants={};source=ROOT/'tests/kernel/bpf_clat_checksum_probe.c'
    for kind,mode,frags in [('helpers',0,1),('program_4_9',1,0),('program_4_14',1,1)]:
        count=module['expected_cases'][kind]
        binary=out/('clat-checksum-'+kind+'-arm64')
        argv=[str(CLANG),'--target=aarch64-linux-android','-fuse-ld=lld','-std=gnu11','-Oz','-Wall','-Wextra','-Werror',
              '-static','-nostdlib','-nostdinc','-ffreestanding','-fno-builtin','-fno-stack-protector','-fno-pie',
              '-Wl,-no-pie,-e,_start,--build-id=none','-I'+str(include.parent),'-I'+str(UAPI/'asm-arm64'),'-I'+str(UAPI),
              '-I'+str(ROOT/'tests/kernel'),'-I'+str(generated),'-DEXPECT_JIT=0',f'-DPROGRAM_MODE={mode}',
              f'-DALLOW_FRAGMENTS={frags}',f'-DEXPECTED_CASES={count}',str(source),'-o',str(binary)]
        subprocess.run(argv,check=True);binary.chmod(0o755)
        data=binary.read_bytes()
        assert data[:6]==b'\x7fELF\x02\x01' and struct.unpack_from('<HH',data,16)==(2,183)
        offset=struct.unpack_from('<Q',data,32)[0];stride,count_ph=struct.unpack_from('<HH',data,54)
        assert not {2,3}&{struct.unpack_from('<I',data,offset+i*stride)[0] for i in range(count_ph)}
        symbols=subprocess.check_output([str(CLANG.with_name('llvm-readelf')),'--symbols',str(binary)],text=True)
        assert not any('UND' in line and line.split()[-1]!='UND' for line in symbols.splitlines())
        variants[kind]={'path':str(binary.relative_to(ROOT)),'binary_sha256':sha(binary),'expected_cases':count,
                        'bytes':len(data),'argv':argv,'program_mode':mode,'allow_fragments':frags}
    report={'status':'cross_compiled_not_executed','object':str(obj.relative_to(ROOT)),'object_sha256':sha(obj),
            'module_report':str(args.module_report.resolve().relative_to(ROOT)),
            'source':str(source.relative_to(ROOT)),'source_sha256':sha(source),'programs':programs,
            'generated_vectors_sha256':sha(generated/'clat_checksum_vectors.c'),'license':license_bytes[:-1].decode(),
            'kernel_uapi_sha256':sha(include/'bpf.h'),'compiler_sha256':sha(CLANG),'common_source_sha256':sha(ROOT/'tests/kernel/bpf_runtime_probe.c'),
            'test_run_source_sha256':sha(original),'module_sha256':module['module_sha256'],'variants':variants,
            'map':{'type':1,'key_size':36,'value_size':24,'max_entries':16,'flags':0,'iif':4242,'oif':0},
            'instruction_changes':'Only standard map-FD relocations; original compiled section bytes otherwise unchanged.',
            'phone_operations':0}
    report_path.parent.mkdir(parents=True,exist_ok=True)
    report_path.write_text(json.dumps(report,indent=2)+'\n')
    print('CLAT_CHECKSUM_PROBES_BUILT',args.tag,{k:v['expected_cases'] for k,v in variants.items()})


if __name__=='__main__':
    main()
