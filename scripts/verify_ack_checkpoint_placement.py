#!/usr/bin/env python3
"""Check checkpoint placement/order in linked ARM64 code, not just strings."""
import argparse
import hashlib
import json
import re
import subprocess
from elftools.elf.elffile import ELFFile
from sync_ack_build import ROOT, WORK
from ack_geometry import add_target_argument, target_build, target_report, target_work


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_target_argument(parser)
    args = parser.parse_args()
    out = target_build(args.target)
    objdump = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/llvm-objdump'
    names = ['__primary_switch', '__enable_mmu', 'secondary_startup']
    bodies = {}
    chunks = []
    with (out/'vmlinux').open('rb') as stream:
        elf = ELFFile(stream)
        symbols = {s.name: (s['st_value'], s['st_size'])
                   for s in elf.get_section_by_name('.symtab').iter_symbols()}
        for name in names:
            start, size = symbols[name]
            assert size, 'Missing function extent: '+name
            # Global capture labels inside a function make --disassemble-symbols
            # stop early. Use the linked function extent, including those labels.
            body = subprocess.check_output([
                str(objdump), '-d', '--no-show-raw-insn',
                '--start-address='+hex(start), '--stop-address='+hex(start+size),
                str(out/'vmlinux')], text=True)
            chunks.append(body)
            bodies[name] = body.lower()
    text = '\n'.join(chunks)
    primary = bodies['__primary_switch']
    mmu = bodies['__enable_mmu']
    secondary = bodies['secondary_startup']
    # A previous diagnostic accidentally patched the first textual enable_mmu
    # call, in secondary_startup. This must fail even if all strings are linked.
    assert 'lya_entry_' not in secondary, 'Unexpected secondary-only diagnostic'
    assert primary.count('<lya_entry_text_mapped>') == 2
    def ordered(body, patterns):
        pos = 0
        for pattern in patterns:
            match = re.search(pattern,body[pos:])
            if not match:
                raise RuntimeError('Missing/out-of-order linked checkpoint: '+pattern)
            pos += match.end()
    ordered(primary,[r'msr\s+vbar_el1,\s*x4',r'isb',r'bl\s+[^\n]*<__enable_mmu>',r'b\s+[^\n]*<lya_entry_text_mapped>',
                     r'bl\s+[^\n]*<__pi_early_map_kernel>',r'b\s+[^\n]*<lya_entry_text_mapped>',r'br\s+x8'])
    assert mmu.count('<lya_entry_text>') == 6
    ordered(mmu,[r'b\s+[^\n]*<lya_entry_text>',r'mrs\s+x3,\s*id_aa64mmfr0_el1',
                 r'b\s+[^\n]*<lya_entry_text>',r'b\.gt\s+[^\n]*<__no_granule_support>',
                 r'b\s+[^\n]*<lya_entry_text>',r'msr\s+ttbr0_el1,\s*x2',
                 r'b\s+[^\n]*<lya_entry_text>',r'msr\s+ttbr1_el1,\s*x1',r'isb',
                 r'b\s+[^\n]*<lya_entry_text>',r'stp\s+x29,\s*x30',
                 r'bl\s+[^\n]*<lya_diag_mmu_registers>',r'ldp\s+x29,\s*x30',
                 r'msr\s+sctlr_el1,\s*x0',r'mrs\s+x4,\s*sctlr_el1',
                 r'tbnz\s+w4,\s*#0x0',r'bl\s+[^\n]*<lya_diag_mmu_registers>',
                 r'b\s+[^\n]*<lya_entry_text>',r'bl\s+[^\n]*<lya_diag_firmware_events>'])
    work = target_work('checkpoint-placement', args.target)
    work.mkdir(parents=True, exist_ok=True)
    (work/'disassembly.txt').write_text(text)
    report = {'status':'passed_linked_code_order_checks','functions':names,
              'target':args.target,
              'image_sha256':hashlib.sha256((out/'Image').read_bytes()).hexdigest(),
              'vmlinux_sha256':hashlib.sha256((out/'vmlinux').read_bytes()).hexdigest(),
              'disassembly_sha256':hashlib.sha256(text.encode()).hexdigest(),
              'primary_mapped_checkpoints':2,'mmu_internal_checkpoints':5,'mmu_rejection_checkpoint':1,
              'secondary_extra_checkpoints':0,
              'limitations':['Static instruction order does not prove hardware execution.']}
    target_report('checkpoint-placement', args.target).write_text(json.dumps(report,indent=2)+'\n')
    print('LINKED_CHECKPOINT_PLACEMENT_PASS: 2 primary mapped, 5 MMU-internal, 0 secondary-only')


if __name__ == '__main__':
    main()
