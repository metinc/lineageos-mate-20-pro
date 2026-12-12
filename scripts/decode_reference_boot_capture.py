#!/usr/bin/env python3
"""Decode saved LYA_BC printk records. No device access or register writes."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import re

STAGES = ('entry', 'post_el', 'pre_enable', 'first_virtual',
          'pre_kaslr', 'final_virtual', 'rejected')
FIELDS = ('CurrentEL SPSel DAIF MIDR MPIDR SCTLR TCR TTBR0 TTBR1 MAIR VBAR '
          'CPACR MDSCR MMFR0 MMFR1 MMFR2_reserved MMFR3_reserved SPSR ESR ELR '
          'FAR SP NZCV x0 x1 x2 x3 x18 x19 x20 x21 x22 x23 x24 x25 x26 x27 '
          'x28 x29 x30 capture_PC MSR_address word_m8 word_m4 word_0 word_p4 '
          'word_p8').split()
TABLE_STATUS = {0: 'not_run', 1: 'ready', 2: 'block', 3: 'page', 4: 'invalid',
                5: 'bad_type', 6: 'bad_alignment', 7: 'out_of_span',
                8: 'unsupported_tcr', 9: 'noncanonical', 10: 'walk_disabled',
                11: 'unsupported_descriptor', 12: 'bad_context',
                13: 'bad_image_span'}


def decode(text):
    slots = {}
    layouts = []
    for line in text.splitlines():
        if 'LYA_BC ' not in line:
            continue
        payload = line.split('LYA_BC ', 1)[1].strip()
        if payload.startswith('layout='):
            layouts.append(payload)
            continue
        m = re.fullmatch(r's=([0-6]) (.+)', payload)
        if not m:
            raise ValueError(f'malformed capture line: {payload!r}')
        slot = slots.setdefault(int(m[1]), {'values': {}})
        rest = m[2]
        if rest in ('COMMITTED', 'NOT_VISITED', 'INVALID_GUARDS', 'INVALID_HEADER'):
            if 'status' in slot:
                raise ValueError('duplicate slot header; provide one boot log')
            slot['status'] = rest
            continue
        for token in rest.split():
            field, value = token.split('=', 1)
            if not re.fullmatch('[0-9a-f]{16}', value):
                raise ValueError(f'invalid field {token!r}')
            if field in slot['values']:
                raise ValueError(f'duplicate field {field}')
            slot['values'][field] = value
    if layouts != ['layout=1 slots=7 stride=2048']:
        raise ValueError(f'expected one complete version1 capture, got {layouts}')
    if set(slots) != set(range(7)):
        raise ValueError('missing slots')
    for index, slot in slots.items():
        slot['name'] = STAGES[index]
        if slot.get('status') not in ('COMMITTED', 'NOT_VISITED'):
            raise ValueError(f'invalid slot {index}: {slot.get("status")}')
        required = set(FIELDS) if slot['status'] == 'COMMITTED' else set()
        if required and index in (2, 4):
            required.update(f'table_{offset}' for offset in range(408, 736, 8))
        if not required.issubset(slot['values']):
            raise ValueError(f'incomplete slot {index}: {required-set(slot["values"])}')
        if not required and slot['values']:
            raise ValueError(f'uncommitted slot {index} contains values')
    return slots


def decode_tables(values):
    def word(offset):
        return int(values[f'table_{offset}'], 16)
    if word(408) != 1 or word(432) != 3:
        raise ValueError('unexpected table capture schema/count')
    result = {'schema': word(408), 'image_span': [hex(word(416)), hex(word(424))],
              'status': TABLE_STATUS.get(word(440), 'unknown'), 'chains': []}
    for target, base in [('sctlr_instruction', 448), ('high_entry', 544), ('vbar', 640)]:
        status, va = word(base + 16), word(base)
        code, level = status & 255, (status >> 8) & 15
        chain = {'target': target, 'va': f'{va:016x}', 'ttbr': f'{word(base+8):016x}',
                 'status': TABLE_STATUS.get(code, 'unknown'),
                 'start_level': (status >> 16) & 15, 'terminal_level': level,
                 'root_pa': hex(word(base + 24)), 'descriptors': []}
        for i in range(4):
            address, descriptor = word(base+32+i*16), word(base+40+i*16)
            if address:
                chain['descriptors'].append({'level': i, 'address': hex(address),
                                             'word': f'{descriptor:016x}'})
        if code in (2, 3) and level in (1, 2, 3):
            descriptor = word(base + 40 + level*16)
            shift = 39 - level*9
            index = (descriptor >> 2) & 7
            chain['leaf'] = {
                'translated_pa': hex((descriptor & 0x0000fffffffff000 &
                                      ~((1 << shift)-1)) | (va & ((1 << shift)-1))),
                'attr_index': index, 'mair_byte': f'{(int(values["MAIR"],16) >> (index*8)) & 255:02x}',
                'ap': (descriptor >> 6) & 3, 'shareability': (descriptor >> 8) & 3,
                'access_flag': bool(descriptor & (1 << 10)),
                'pxn': bool(descriptor & (1 << 53)), 'uxn': bool(descriptor & (1 << 54)),
            }
        result['chains'].append(chain)
    return result


def observations(slots):
    def value(slot, name):
        return int(slots[slot]['values'][name], 16)
    committed = [s for s in slots if slots[s]['status'] == 'COMMITTED']
    transitions = []
    for before, after in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 5)):
        if before not in committed or after not in committed:
            continue
        changes = {}
        for name in FIELDS[:26]:
            if value(before, name) != value(after, name):
                changes[name] = [slots[before]['values'][name],
                                 slots[after]['values'][name]]
        transitions.append({'before': STAGES[before], 'after': STAGES[after],
                            'register_changes': changes})
    enables = []
    for pre, post, operand, opcode in ((2, 3, 'x0', 0xd5181000),
                                      (4, 5, 'x19', 0xd5181013)):
        if pre not in committed or post not in committed:
            continue
        enables.append({
            'pre': STAGES[pre], 'post': STAGES[post], 'operand': operand,
            'requested_sctlr': slots[pre]['values'][operand],
            'sctlr_before': slots[pre]['values']['SCTLR'],
            'sctlr_after': slots[post]['values']['SCTLR'],
            'mmu_enabled_after': bool(value(post, 'SCTLR') & 1),
            'readback_equals_requested': value(pre, operand) == value(post, 'SCTLR'),
            'captured_msr_opcode_matches_operand': value(pre, 'word_0') == opcode,
        })
    return {'committed_stages': [STAGES[s] for s in committed],
            'transitions': transitions, 'mmu_enable_observations': enables,
            'table_captures': {STAGES[s]: decode_tables(slots[s]['values'])
                               for s in (2, 4) if s in committed}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--dmesg', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    raw = a.dmesg.read_bytes()
    slots = decode(raw.decode('utf-8', errors='replace'))
    report = {'status': 'complete_capture_decoded',
              'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'log': str(a.dmesg), 'log_sha256': hashlib.sha256(raw).hexdigest(),
              'slots': slots, **observations(slots),
              'limitations': ['A register read and an instruction data read do not '
                              'establish whether EL2 trapped an earlier write.',
                              'Only observed stages are reported; no boot success '
                              'or ACK compatibility is inferred from this log.']}
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: report[k] for k in ('status', 'committed_stages',
                                            'mmu_enable_observations')}, indent=2))


if __name__ == '__main__':
    main()
