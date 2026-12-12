"""Linked capture metadata and independent LCD text oracle for ACK tests."""
from pathlib import Path
import re
from elftools.elf.elffile import ELFFile

SITES = {'entry': 0, 'post_el': 1, 'pre': 2, 'virtual': 3, 'initial_write': 5, 'rejected': 6}


def constants(path):
    return {name: int(value, 0) for name, value in re.findall(
        r'^#define\s+(LYA_BC\w+)\s+(0x[0-9a-fA-F]+|[0-9]+)\s*$', path.read_text(), re.M)}


def metadata(root, build, syms, raw):
    if 'lya_boot_capture_slots' not in syms:
        return None
    headers = root/'device/huawei/lya/boot-capture'
    layout = constants(headers/'lya-boot-capture-layout.h')
    tables = constants(headers/'lya-boot-capture-tables.h')
    required = ['_text', '_end', '__init_begin', '__init_end', '__primary_switched',
                '__enable_mmu', 'cpu_resume', 'idmap_pg_dir', 'swapper_pg_dir',
                'lya_boot_capture_slots', 'lya_boot_capture_slots_end',
                'lya_ack_sctlr_write', 'lya_ack_initial_sctlr_write',
                'lya_boot_capture_render_page', 'lya_boot_capture_page_ready',
                'lya_boot_capture_page_wait', 'lya_boot_capture_page_index',
                'lya_boot_capture_page_count', 'lya_boot_capture_pages',
                'lya_diag_mmu_registers', 'lya_diag_value', 'lya_diag_pair',
                'lya_entry_text', 'lya_entry_text_mapped', 'lya_entry_font',
                'lya_diag_firmware_events', '__pi_lya_diag_idmap_ready']
    required += ['lya_ack_'+site+suffix for site in SITES for suffix in ['_begin', '_end']]
    missing = [name for name in required if name not in syms]
    assert not missing, ('Capture build missing symbols', missing)
    physical = lambda name: syms[name]-syms['_text']+0x80000
    lo, hi = syms['lya_boot_capture_slots'], syms['lya_boot_capture_slots_end']
    assert hi-lo == layout['LYA_BC_SLOTS']*layout['LYA_BC_SLOT_BYTES'] and lo % 2048 == 0
    init_lo, init_hi = syms['__init_begin'], syms['__init_end']
    outside = lambda start, end: end <= init_lo or start >= init_hi
    assert outside(lo, hi), 'Capture storage would be freed with init'
    with (build/'vmlinux').open('rb') as stream:
        elf = ELFFile(stream)
        symbol_objects = {s.name: s for s in elf.get_section_by_name('.symtab').iter_symbols()}

        def exact(address, size):
            section = next(s for s in elf.iter_sections()
                           if s['sh_addr'] <= address and address+size <= s['sh_addr']+s['sh_size'])
            assert section['sh_type'] == 'SHT_PROGBITS'
            elf_bytes = section.data()[address-section['sh_addr']:][:size]
            image_bytes = raw[address-syms['_text']:][:size]
            assert elf_bytes == image_bytes, ('Image/ELF mismatch', hex(address), size)
            return image_bytes

        initial = exact(lo, hi-lo)
        for slot in range(layout['LYA_BC_SLOTS']):
            block = initial[slot*2048:(slot+1)*2048]
            assert int.from_bytes(block[:8], 'little') == layout['LYA_BC_GUARD_BEFORE']
            assert int.from_bytes(block[-8:], 'little') == layout['LYA_BC_GUARD_AFTER']
            assert block[8:-8] == bytes(2032)
        for site in SITES:
            begin, end = syms['lya_ack_'+site+'_begin'], syms['lya_ack_'+site+'_end']
            exact(begin, end-begin)
            if site in ['pre', 'initial_write']:
                assert outside(begin, end+4), ('Shared capture hook freed with init', site)
        permanent = ['__enable_mmu', 'cpu_resume', 'lya_boot_capture_render_page',
                     'lya_boot_capture_pages', 'lya_diag_mmu_registers', 'lya_diag_value',
                     'lya_diag_pair', 'lya_entry_text', 'lya_entry_text_mapped',
                     'lya_entry_font', 'lya_diag_firmware_events', 'lya_boot_capture_page_index',
                     '__pi_lya_diag_idmap_ready']
        for name in permanent:
            size = max(4, symbol_objects[name]['st_size'])
            assert outside(syms[name], syms[name]+size), ('Warm/terminal dependency freed with init', name)
        windows = {}
        for label in ['lya_ack_sctlr_write', 'lya_ack_initial_sctlr_write']:
            data = exact(syms[label]-8, 20)
            assert int.from_bytes(data[8:12], 'little') == 0xd5181000, (label, data.hex())
            windows[label] = [int.from_bytes(data[i:i+4], 'little') for i in range(0, 20, 4)]
        assert windows['lya_ack_initial_sctlr_write'][3] == 0xd5033fdf, 'Initial SCTLR write must be followed by ISB'
        resume = exact(syms['cpu_resume'], symbol_objects['cpu_resume']['st_size'])
        returns = []
        for offset in range(0, len(resume), 4):
            word = int.from_bytes(resume[offset:offset+4], 'little')
            if word >> 26 == 0x25:
                displacement = word & 0x3ffffff
                if displacement & 0x2000000:
                    displacement -= 0x4000000
                if syms['cpu_resume']+offset+4*displacement == syms['__enable_mmu']:
                    returns.append(physical('cpu_resume')+offset+4)
        assert len(returns) == 1
        renderer = exact(syms['lya_boot_capture_render_page'], symbol_objects['lya_boot_capture_render_page']['st_size'])
        renderer_returns = [physical('lya_boot_capture_render_page')+i
                            for i in range(0, len(renderer), 4)
                            if int.from_bytes(renderer[i:i+4], 'little') == 0xd65f03c0]
        assert len(renderer_returns) == 1
        disassembly_ranges = [[syms[name], syms[name]+symbol_objects[name]['st_size']]
                              for name in ['__primary_switch', '__enable_mmu']]
    return {'layout': layout, 'tables': tables, 'sites': SITES,
            'symbols': {name: syms[name] for name in required},
            'physical': {name: physical(name) for name in required},
            'initial_hex': initial.hex(), 'msr_words': windows,
            'cpu_resume_return': returns[0], 'renderer_return': renderer_returns[0],
            'disassembly_ranges': disassembly_ranges,
            'permanent_dependencies': permanent, 'lifetime_checked': True}


def page_rows(page, data, layout):
    """Expected presentation from the documented schema, not renderer tables."""
    titles = ['ENTRY>POST EL SYSTEM', 'ENTRY>POST EL GPR+CODE',
              'INITIAL MSR>POST EL SYSTEM', 'INITIAL MSR>POST EL GPR+CODE',
              'PRE>REJECTED SYSTEM', 'PRE>REJECTED GPR+CODE', 'PRE ENABLE TABLE WALKS']
    labels = ['magic', 'version', 'stage', 'CurrentEL', 'SPSel', 'DAIF', 'MIDR', 'MPIDR',
              'SCTLR', 'TCR', 'TTBR0', 'TTBR1', 'MAIR', 'VBAR', 'CPACR', 'MDSCR',
              'MMFR0', 'MMFR1', 'RSVD MMFR2', 'RSVD MMFR3', 'SPSR', 'ESR', 'ELR',
              'FAR', 'SP', 'NZCV']+['x'+str(n) for n in [0, 1, 2, 3]+list(range(18, 31))]+[
              'capture PC', 'MSR address', 'word m8', 'word m4', 'word 0', 'word p4', 'word p8']
    rows = {row: '' for row in range(47)}
    rows.update({0: f'ACK CAPTURE {page+1:02}/07 '+titles[page],
                 1: 'LEFT>RIGHT | STATUS: 0 EMPTY 1 VALID 2 INVALID',
                 45: 'RECORDS READ ONLY - LOOPING 3 SECONDS/PAGE'})

    def word(slot, offset):
        return int.from_bytes(data[slot*2048+offset:slot*2048+offset+8], 'little')

    def status(slot):
        if word(slot, 0) != layout['LYA_BC_GUARD_BEFORE'] or word(slot, 2040) != layout['LYA_BC_GUARD_AFTER']:
            return 2
        if not word(slot, 8):
            return 0
        return 1 if (word(slot, 8) == layout['LYA_BC_MAGIC'] and
                     word(slot, 16) == layout['LYA_BC_VERSION'] and word(slot, 24) == slot) else 2

    pair = lambda label, a, b: f'{label}{a:016x}>{b:016x}'
    single = lambda label, a: f'{label}{a:016x}'
    if page == 6:
        valid = status(2)
        rows[2] = single('PRE STATUS=', valid)
        if valid != 1:
            rows[3] = 'NO COMMITTED SNAPSHOTS FOR THIS PAGE'
            return rows
        rows[3] = 'PRE ENABLE SLOT2: PHYSICAL TABLE SNAPSHOT'
        rows[4] = pair('SCHEMA>COUNT=', word(2, 408), word(2, 432))
        rows[5] = pair('IMAGE LO>HI=', word(2, 416), word(2, 424))
        rows[6] = single('GLOBAL STATUS=', word(2, 440))
        for base, row, title in [(448, 7, 'MMU INSTRUCTION VIA TTBR0'),
                                 (544, 15, 'HIGH VIRTUAL ENTRY VIA TTBR1'),
                                 (640, 23, 'VBAR VIA SELECTED TTBR')]:
            rows[row] = 'CHAIN: '+title
            rows[row+1] = pair('VA>TTBR=', word(2, base), word(2, base+8))
            rows[row+2] = pair('STATUS>ROOT=', word(2, base+16), word(2, base+24))
            for level in range(4):
                rows[row+3+level] = pair(f'L{level} PA>DESC=', word(2, base+32+16*level), word(2, base+40+16*level))
        return rows
    left, right = [(0, 1), (5, 1), (2, 6)][page//2]
    ls, rs = status(left), status(right)
    rows[2] = pair('SNAP STATUS=', ls, rs)
    if ls != 1 and rs != 1:
        rows[3] = 'NO COMMITTED SNAPSHOTS FOR THIS PAGE'
        return rows
    rows[3] = ('VALUES: LEFT > RIGHT' if ls == rs == 1 else
               'VALUES: LEFT ONLY; RIGHT MISSING OR INVALID' if ls == 1 else
               'VALUES: RIGHT ONLY; LEFT MISSING OR INVALID')
    indices = range(0, 26) if page % 2 == 0 else range(26, 50)
    for row, index in enumerate(indices, 4):
        a, b = word(left, 8+8*index), word(right, 8+8*index)
        rows[row] = pair(labels[index]+'=', a, b) if ls == rs == 1 else single(labels[index]+'=', a if ls == 1 else b)
    return rows
