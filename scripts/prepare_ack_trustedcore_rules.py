#!/usr/bin/env python3
"""Migrate the pinned CFC generator and prove its complete DFA is unchanged.

Produces a relocatable rules object only. Missing real client marker symbols
remain unresolved; no synthetic labels are linked into the phone kernel.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'work/kernel-ack-6.18'
OUT = BASE/'tee-port/rules'
VENDOR = ROOT/'work/kernel/source-restored/drivers/hisi/tzdriver'
PINS = {
 'cfc_graph.py':'c5cf1199d521843206c8e1e05b8d6c6288280ea881ccddda5e02462e63b2a3ee',
 'cfc_graphgen.py':'17e7ceef158493a2cdef51ae69fc17856674cfaf122daafbb7fe6f60f1d5c8c8',
 'cfc_rule_parser.py':'856e150122053e65587669a348548909a2836a6c813d7358b6dd283d113adde2',
 'cfc_codegen.py':'58949114719e88ef493434e27be2f838c40a9820c83a568c3c936fa2e62e8f22',
 'template':'10886b546606952c2b25dd42a849224e7601ea9e7372b7de804109e0ec92b65d',
 'rule.in':'7362dea3fa52e831cd01d333d1729e34d41f16f42f8087e13703f3fcc64fcf3c',
 'cfc.h':'d5151a40663cedd6c5e947c57efda13341d53e5290ca995ec4dbc6609827a98f',
}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def decode(raw, names):
    seq,events,states = struct.unpack_from('<III',raw)
    assert seq == 0 and events == 13 and states == 11 and len(raw) == 784
    event_names = [names[i] for i in range(events)]
    assert len(set(event_names)) == events
    flags = [struct.unpack_from('<I',raw,12+12*i)[0] for i in range(events)]
    table = [struct.unpack_from('<14I',raw,168+56*i) for i in range(states)]
    assert all(x < states for row in table for x in row[1:])
    return dict(event_names=event_names,event_flags=dict(zip(event_names,flags)),states=table)


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    generated = OUT/'python3'
    generated.mkdir(exist_ok=True)
    transformations = {}
    for name,digest in PINS.items():
        path = VENDOR/name
        assert sha(path) == digest,name
        if not name.endswith('.py') and name != 'template':
            continue
        text = path.read_text(encoding='latin1')
        text,count = re.subn(r'(\b[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\.has_key\(([^()]*)\)',r'(\2 in \1)',text)
        transformations[name] = dict(has_key_replacements=count)
        if name == 'cfc_rule_parser.py':
            assert text.count('tokens = filter(bool, s.split())') == 1
            text = text.replace('tokens = filter(bool, s.split())','tokens = list(filter(bool, s.split()))')
        if name == 'cfc_graph.py':
            # States are assigned a stable index before entering the work set.
            assert text.count('class DFAState(object):') == 1
            text = text.replace('class DFAState(object):','class DFAState(object):\n\tdef __hash__(self):\n\t\treturn hash(self.idx)\n')
            assert text.count('curDFAState = processingDFAStates.pop()') == 1
            text = text.replace('curDFAState = processingDFAStates.pop()',
                                'curDFAState = min(processingDFAStates, key=lambda s: s.idx)\n\t\t\tprocessingDFAStates.remove(curDFAState)')
        if name == 'cfc_graphgen.py':
            assert text.count('key = lambda x: x[1].attribute') == 1
            text = text.replace('key = lambda x: x[1].attribute','key = lambda x: (x[1].attribute, x[0])')
        (generated/name).write_text(text)
    tools = BASE/'prebuilts/clang/host/linux-x86/clang-r584948c/bin'
    rule = OUT/'rule.out'
    preprocessed = subprocess.check_output([str(tools/'clang'),'--target=aarch64-linux-gnu','-E','-P','-x','c',str(VENDOR/'rule.in')])
    rule.write_bytes(preprocessed)
    outputs = []
    for seed in ('0','1','9187'):
        env = dict(os.environ,PYTHONHASHSEED=seed,PYTHONDONTWRITEBYTECODE='1')
        outputs.append(subprocess.check_output([sys.executable,'-B',str(generated/'cfc_codegen.py'),str(rule)],env=env))
    assert outputs[0] == outputs[1] == outputs[2]
    cfile = OUT/'lya-trustedcore-rules.c'
    cfile.write_bytes(outputs[0])
    source = BASE/'tee-kernel'
    config = BASE/'bazel-bin/devices/huawei/lya/tee/lya_tc_cfc_compile_config/out_dir'
    includes = [config/'include',source/'include',source/'arch/arm64/include',config/'arch/arm64/include/generated',
                source/'include/uapi',config/'include/generated/uapi',source/'arch/arm64/include/uapi',
                config/'arch/arm64/include/generated/uapi']
    obj = OUT/'lya-trustedcore-rules.o'
    subprocess.run([str(tools/'clang'),'--target=aarch64-linux-gnu','-fno-pic','-D__KERNEL__','-include','linux/kconfig.h',
                    *['-I'+str(p) for p in includes],'-c',str(cfile),'-o',str(obj)],check=True)
    with obj.open('rb') as stream:
        elf = ELFFile(stream)
        section = elf.get_section_by_name('.cfc.auditrules')
        assert section['sh_size'] == 784 and not section['sh_flags'] & 5
        relocs = list(elf.get_section_by_name('.rela.cfc.auditrules').iter_relocations())
        assert len(relocs) == 13
        symbols = elf.get_section_by_name('.symtab')
        names = {}
        for relocation in relocs:
            offset = relocation['r_offset']
            assert relocation['r_info_type'] == 257 and relocation['r_addend'] == 0
            assert offset >= 16 and (offset-16)%12 == 0
            symbol = symbols.get_symbol(relocation['r_info_sym'])
            assert symbol['st_shndx'] == 'SHN_UNDEF'
            names[(offset-16)//12] = symbol.name
        new = decode(section.data(),names)
    reference = ROOT/'work/kernel-reference-capture/out/vmlinux'
    with reference.open('rb') as stream:
        elf = ELFFile(stream)
        symbols = {s.name:s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()}
        start,end = symbols['__cfc_rules_start'],symbols['__cfc_rules_stop']
        assert end-start == 784
        sections = [s for s in elf.iter_sections() if s['sh_addr'] <= start and end <= s['sh_addr']+s['sh_size'] and s['sh_type'] != 'SHT_NOBITS']
        assert len(sections) == 1
        section = sections[0]
        data = section.data()[start-section['sh_addr']:end-section['sh_addr']]
        by_address = {value:name for name,value in symbols.items() if name.startswith(('__cfc_enter_','__cfc_ret_','__cfc_send_'))}
        # The relocatable reference leaves event pointers zero in the file.
        # Resolve its actual RELATIVE addends rather than inventing labels.
        relocated = {}
        for rel_section in elf.iter_sections():
            if rel_section['sh_type'] != 'SHT_RELA':
                continue
            for relocation in rel_section.iter_relocations():
                if start <= relocation['r_offset'] < end:
                    assert relocation['r_info_type'] == 1027
                    relocated[relocation['r_offset']] = relocation['r_addend'] & ((1<<64)-1)
        assert len(relocated) == 13
        names = {i:by_address[relocated[start+16+12*i]] for i in range(13)}
        old = decode(data,names)
    assert old['event_flags'] == new['event_flags']
    pairs = [(0,0),(1,1)]; mapping = {}; transitions = 0
    while pairs:
        left,right = pairs.pop()
        if left in mapping:
            assert mapping[left] == right
            continue
        assert right not in mapping.values()
        mapping[left] = right
        assert old['states'][left][0] == new['states'][right][0]
        for name in old['event_names']:
            i,j = old['event_names'].index(name),new['event_names'].index(name)
            pairs.append((old['states'][left][i+1],new['states'][right][j+1])); transitions += 1
    assert len(mapping) == 11 and transitions == 143
    inputs = [Path(__file__),*[VENDOR/n for n in PINS],rule,cfile,obj,reference,tools/'clang']
    report = dict(status='python3_cfc_generator_complete_dfa_matches_compiled_reference',
                  events=13,states=11,wire_bytes=784,compared_transitions=transitions,
                  state_bijection=mapping,hash_seeds_tested=[0,1,9187],transformations=transformations,
                  generated_source=str(cfile.relative_to(ROOT)),relocatable_object=str(obj.relative_to(ROOT)),
                  unresolved_actual_client_markers=new['event_names'],
                  inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                  hardware_tested=False,linked_into_phone_kernel=False,
                  limits=['Isomorphism proves the complete compiled transition table and event/state flags, not firmware execution.',
                          'Real TrustedCore client functions must supply all thirteen markers before this object can link.',
                          'The phone kernel contains no dummy marker definitions or rules from this standalone object.'])
    (ROOT/'reports/kernel-ack-trustedcore-rules.json').write_text(json.dumps(report,indent=2)+'\n')
    print('CFC_RULES_DFA_EQUIVALENT events=13 states=11 transitions=143 wire_bytes=784')


if __name__ == '__main__':
    main()
