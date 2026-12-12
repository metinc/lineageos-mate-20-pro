"""Independent GDB oracle: read CPU state, execute linked hooks, compare records."""
import json
from pathlib import Path
import runpy
import gdb

cfg = json.loads(Path(CONFIG_PATH).read_text())
out = Path(cfg['output'])
inf = gdb.selected_inferior()
layout = cfg['layout']
syms, pa = cfg['symbols'], cfg['physical']
stride, slots = layout['LYA_BC_SLOT_BYTES'], layout['LYA_BC_SLOTS']
storage = pa['lya_boot_capture_slots']
initial = bytes.fromhex(cfg['initial_capture_hex'])
checks = []
records = {}
immutable_ids = {}
table_oracle = runpy.run_path(str(Path(__file__).with_name('reference-boot-capture-tables.py')))['expected_extension']
preserved = ['x'+str(i) for i in range(31) if i not in [9, 10, 11]]+['sp', 'cpsr']
system_fields = {'SCTLR': 'SCTLR_EL1',
    'TCR': 'TCR_EL1', 'TTBR0': 'TTBR0_EL1', 'TTBR1': 'TTBR1_EL1', 'MAIR': 'MAIR_EL1',
    'VBAR': 'VBAR_EL1', 'CPACR': 'CPACR_EL1', 'MDSCR': 'MDSCR_EL1',
    'MMFR0': 'ID_AA64MMFR0_EL1', 'MMFR1': 'ID_AA64MMFR1_EL1',
    'SPSR': 'SPSR_EL1', 'ESR': 'ESR_EL1', 'ELR': 'ELR_EL1', 'FAR': 'FAR_EL1'}


def reg(name):
    return int(gdb.parse_and_eval('$'+name)) & ((1 << 64)-1)


def setreg(name, value):
    gdb.execute('set $'+name+' = '+hex(value), to_string=True)


def physical_read(address, length):
    response = gdb.execute('maintenance packet Qqemu.PhyMemMode:1', to_string=True)
    assert 'OK' in response, 'QEMU physical memory packet unavailable: '+response
    try:
        return bytes(inf.read_memory(address, length))
    finally:
        gdb.execute('maintenance packet Qqemu.PhyMemMode:0', to_string=True)


def physical_write(address, data):
    response = gdb.execute('maintenance packet Qqemu.PhyMemMode:1', to_string=True)
    assert 'OK' in response
    try:
        inf.write_memory(address, data)
    finally:
        gdb.execute('maintenance packet Qqemu.PhyMemMode:0', to_string=True)


def until(address):
    if reg('pc') == address:
        return
    bp = gdb.Breakpoint('*'+hex(address), type=gdb.BP_HARDWARE_BREAKPOINT, internal=True)
    try:
        print('Continuing from', hex(reg('pc')), 'to', hex(address), flush=True)
        gdb.execute('continue', to_string=True)
        assert reg('pc') == address, ('Unexpected stop', hex(reg('pc')), hex(address))
    finally:
        bp.delete()


def container():
    return physical_read(storage, stride*slots)


def value(data, slot, field):
    offset = slot*stride+layout['LYA_BC_VALUE_BASE']+8*layout['LYA_BC_I_'+field]
    return int.from_bytes(data[offset:offset+8], 'little')


def verify_guards(data):
    for slot in range(slots):
        block = data[slot*stride:(slot+1)*stride]
        assert int.from_bytes(block[:8], 'little') == layout['LYA_BC_GUARD_BEFORE']
        assert int.from_bytes(block[-8:], 'little') == layout['LYA_BC_GUARD_AFTER']


def cpu_record():
    cpsr = reg('cpsr')
    expected = {field: reg(name) for field, name in system_fields.items()}
    expected.update(immutable_ids)
    expected.update(CURRENTEL=((cpsr >> 2) & 3)*4, SPSEL=cpsr & 1,
                    DAIF=cpsr & 0x3c0, SP=reg('sp'), NZCV=cpsr & 0xf0000000)
    expected.update({'X'+str(i): reg('x'+str(i)) for i in [0, 1, 2, 3]+list(range(18, 31))})
    return expected


def hook(site, slot, virtual_delta=None, skip=False):
    address = lambda suffix: (pa[site+suffix] if virtual_delta is None
                              else syms[site+suffix]+virtual_delta)
    until(address('_begin'))
    before = {name: reg(name) for name in preserved}
    expected = cpu_record()
    saved = container()
    target = 'lya_ref_kaslr_sctlr_write' if site == 'lya_ref_kaslr' else 'lya_ref_sctlr_write'
    expected.update(MAGIC=layout['LYA_BC_MAGIC'], VERSION=layout['LYA_BC_VERSION'],
                    STAGE=slot, CAPTURE_PC=address('_begin'),
                    MSR_ADDRESS=pa[target] if virtual_delta is None else syms[target]+virtual_delta)
    # Compare with the actual bytes present at the loaded instruction window.
    words = physical_read(pa[target]-8, 20)
    assert [int.from_bytes(words[i:i+4], 'little') for i in range(0, 20, 4)] == cfg['msr_words'][target]
    for offset, field in enumerate(['WORD_M8', 'WORD_M4', 'WORD_0', 'WORD_P4', 'WORD_P8']):
        expected[field] = int.from_bytes(words[4*offset:4*offset+4], 'little')
    extension, descriptor_reads = None, []
    if cfg['tables_enabled'] and slot in [2, 4] and not skip:
        extension, descriptor_reads = table_oracle(saved[slot*stride:(slot+1)*stride], expected,
            cfg['table_layout'], pa['_text'], pa['_end'], syms['__primary_switched'], physical_read)
    until(address('_end'))
    after = {name: reg(name) for name in preserved}
    assert after == before, ('Capture changed live CPU state', site,
        {name: [before[name], after[name]] for name in preserved if before[name] != after[name]})
    control_after = cpu_record()
    assert control_after == {key: expected[key] for key in control_after}, 'Capture changed control registers'
    actual = container()
    verify_guards(actual)
    if skip:
        assert actual == saved, ('Committed record was modified', site)
    else:
        for field, wanted in expected.items():
            got = value(actual, slot, field)
            assert got == wanted, (site, slot, field, hex(got), hex(wanted))
        # Allow writes only to fields this record promises. Reserved words,
        # padding, neighboring slots and both guards must remain unchanged.
        bounded = bytearray(saved)
        for field in expected:
            offset = slot*stride+layout['LYA_BC_VALUE_BASE']+8*layout['LYA_BC_I_'+field]
            bounded[offset:offset+8] = actual[offset:offset+8]
        if extension is not None:
            lo, hi = cfg['table_layout']['LYA_BCT_SCHEMA'], cfg['table_layout']['LYA_BCT_PAYLOAD_END']
            bounded[slot*stride+lo:slot*stride+hi] = extension[lo:hi]
        assert bytes(bounded) == actual, ('Out-of-record write', site)
        assert value(actual, slot, 'MMFR2') == value(actual, slot, 'MMFR3') == 0
        records[str(slot)] = expected
    checks.append({'site': site, 'slot': slot, 'skipped_committed': skip,
                   'pc': address('_begin'), 'preserved_registers': preserved,
                   'all_fields_match_cpu_and_loaded_code': not skip,
                   'independently_verified_descriptor_reads': descriptor_reads,
                   'bounded_stores_and_canaries': True})


def assert_records_unchanged(saved, label):
    assert container() == saved, label+' destroyed captured data'
    verify_guards(saved)


def set_mmuoff_controls(sctlr, vbar):
    assert reg('SCTLR_EL1') & 1 == 0 and sctlr & 1 == 0
    prior = {name: reg(name) for name in ['pc', 'x9', 'x10']}
    setreg('x9', vbar)
    setreg('x10', sctlr)
    setreg('pc', 0x5000)
    until(0x5010)
    assert reg('SCTLR_EL1') == sctlr and reg('VBAR_EL1') == vbar
    for name, val in prior.items():
        setreg(name, val)


def real_boot():
    for site, slot in [('lya_ref_entry', 0), ('lya_ref_post_el', 1), ('lya_ref_pre', 2)]:
        hook(site, slot)
    until(pa['lya_ref_sctlr_write'])
    requested = reg('x0')
    assert requested & 5 == 5 and reg('SCTLR_EL1') & 5 == 0
    assert reg('x1') == pa['idmap_pg_dir'] == reg('TTBR0_EL1')
    assert reg('x2') == pa['swapper_pg_dir'] == reg('TTBR1_EL1')
    hook('lya_ref_virtual', 3, virtual_delta=0)
    assert reg('SCTLR_EL1') & 5 == 5
    saved = container()
    until(syms['kaslr_early_init'])
    assert_records_unchanged(saved, 'First BSS clearing/relocation')
    delta = cfg['kaslr_delta']
    # This sole helper injection avoids depending on a DTB and entropy source.
    # Its caller and all ensuing instructions execute without modification.
    setreg('x0', delta)
    setreg('pc', reg('x30'))
    if delta:
        hook('lya_ref_kaslr', 4)
        until(pa['lya_ref_kaslr_sctlr_write'])
        assert reg('SCTLR_EL1') & 5 == 0 and reg('x19') == requested
        assert reg('x23') == delta
        hook('lya_ref_virtual', 5, virtual_delta=delta)
        assert reg('SCTLR_EL1') & 5 == 5
        saved = container()
    until(syms['start_kernel']+delta)
    assert_records_unchanged(saved, 'Final BSS clearing/relocation')
    for slot in ([4, 5, 6] if not delta else [6]):
        assert container()[slot*stride:(slot+1)*stride] == initial[slot*stride:(slot+1)*stride]
    return {'kaslr_delta_injected': delta, 'actual_mmu_transitions': 2 if delta else 1,
            'bss_and_relocation_survival': True, 'stop_before_start_kernel': reg('pc'),
            'requested_sctlr': requested}


def sentinel_replays():
    until(cfg['load_address'])
    assert reg('SCTLR_EL1') & 5 == 0
    base_cpsr = reg('cpsr') & ~0xf0000000
    old_sctlr = reg('SCTLR_EL1')
    count = 0
    for cache_on in [False, True]:
        set_mmuoff_controls(old_sctlr | (4 if cache_on else 0), reg('VBAR_EL1'))
        for site, slot in [('lya_ref_entry', 0), ('lya_ref_post_el', 1), ('lya_ref_pre', 2),
                           ('lya_ref_kaslr', 4), ('lya_ref_virtual', 3)]:
            fresh = bytearray(initial)
            # Distinct filler catches omitted fields even when expected is zero.
            for candidate in range(slots):
                for field in [n[9:] for n in layout if n.startswith('LYA_BC_I_')]:
                    if field in ['MAGIC', 'MMFR2', 'MMFR3']:
                        continue
                    offset = candidate*stride+8+8*layout['LYA_BC_I_'+field]
                    fresh[offset:offset+8] = bytes([0xa5])*8
            physical_write(storage, fresh)
            for i in range(31):
                setreg('x'+str(i), 0x1234000000000000 | ((i+1)*0x010101010101))
            setreg('sp', 0xfeed000000000000)
            setreg('cpsr', base_cpsr | (0x50000000 if cache_on else 0xa0000000))
            setreg('pc', pa[site+'_begin'])
            hook(site, slot)
            count += 1
            setreg('pc', pa[site+'_begin'])
            if site == 'lya_ref_virtual':
                hook(site, 5)
                count += 1
                setreg('pc', pa[site+'_begin'])
            hook(site, slot, skip=True)
            count += 1
    set_mmuoff_controls(old_sctlr, reg('VBAR_EL1'))
    return {'replays': count, 'cache_bit_variants': [0, 1],
            'nonzero_distinct_gpr_sentinels': True, 'unmapped_stack': '0xfeed000000000000',
            'nzcv_variants': ['0xa', '0x5'], 'committed_records_not_overwritten': True}


def post_init_resume():
    cold = real_boot()
    saved = container()
    lo, hi = pa['__init_begin'], pa['__init_end']
    assert lo < hi and value(saved, 2, 'MAGIC') == layout['LYA_BC_MAGIC']
    assert storage+len(saved) <= lo or storage >= hi
    # GDB's system-register writes are ignored by QEMU. Execute the existing
    # identity-mapped kernel MSR/ISB to leave the cold boot's virtual context.
    setreg('x20', records['2']['SCTLR'])
    setreg('pc', cfg['disable_mmu_pc'])
    until(cfg['disable_mmu_pc']+8)
    assert reg('SCTLR_EL1') == records['2']['SCTLR'] and reg('SCTLR_EL1') & 5 == 0
    physical_write(lo, bytes(hi-lo))
    assert physical_read(lo, hi-lo) == bytes(hi-lo), 'Init range was not zeroed'
    assert_records_unchanged(saved, 'Simulated free_initmem')

    # Model the architectural MMU-off resume entry, then execute the actual
    # permanent cpu_resume -> el2_setup -> __cpu_setup -> __enable_mmu calls.
    # A dedicated RAM vector catches the old helper's zeroed opcode at once.
    set_mmuoff_controls(records['2']['SCTLR'], 0x60000)
    fresh_sp = 0xfeed000000008000
    setreg('sp', fresh_sp)
    setreg('pc', pa['cpu_resume'])
    traps = [gdb.Breakpoint('*'+hex(0x60000+offset),
             type=gdb.BP_HARDWARE_BREAKPOINT, internal=True) for offset in [0, 0x200, 0x400, 0x600]]
    try:
        until(pa['__enable_mmu'])
        assert reg('x0') == cold['requested_sctlr']
        assert reg('sp') == fresh_sp and reg('SCTLR_EL1') & 5 == 0
        if cfg['expected_freed_init_fault']:
            assert lo <= pa['lya_ref_pre_begin'] < hi
            # Run from the real helper call until the zeroed init instruction
            # produces the architectural EL1 synchronous exception.
            gdb.execute('continue', to_string=True)
            assert reg('pc') == 0x60200, ('Expected EL1h synchronous fault', hex(reg('pc')))
            assert reg('ELR_EL1') == pa['lya_ref_pre_begin']
            assert reg('ESR_EL1') >> 26 == 0, 'Expected undefined zero instruction'
            assert_records_unchanged(saved, 'Faulting old resume path')
            return {'expected_freed_init_fault_observed': True,
                    'init_memory_zeroed': True, 'executed_real_cpu_resume': True,
                    'fault_pc': reg('pc'), 'fault_elr': reg('ELR_EL1'),
                    'fault_esr': reg('ESR_EL1'), 'init_physical_range': [lo, hi],
                    'committed_capture_unchanged': True}
        assert cfg['resident_helpers_and_storage']
        hook('lya_ref_pre', 2, skip=True)
        until(pa['lya_ref_sctlr_write'])
        assert reg('x0') == cold['requested_sctlr'] and reg('SCTLR_EL1') & 5 == 0
        assert reg('x30') == cfg['cpu_resume_return'] and reg('sp') == fresh_sp
        until(cfg['cpu_resume_return'])
        assert reg('SCTLR_EL1') & 5 == 5 and reg('sp') == fresh_sp
        assert_records_unchanged(saved, 'Post-init cpu_resume')
        assert physical_read(lo, hi-lo) == bytes(hi-lo), 'Resume wrote freed init memory'
        return {'init_memory_zeroed': True, 'init_physical_range': [lo, hi],
                'executed_real_cpu_resume': True, 'committed_capture_unchanged': True,
                'resident_helpers_and_storage': True, 'fresh_sp_preserved': fresh_sp,
                'stop_at_cpu_resume_return': reg('pc'), 'sctlr_after_resume': reg('SCTLR_EL1')}
    finally:
        for bp in traps:
            bp.delete()


try:
    assert container() == initial
    until(cfg['load_address'])
    prior = {name: reg(name) for name in ['pc', 'x9', 'x10']}
    setreg('pc', 0x4000)
    until(0x4008)
    immutable_ids.update(MIDR=reg('x9'), MPIDR=reg('x10'))
    for name, val in prior.items():
        setreg(name, val)
    details = {'real_boot': real_boot, 'sentinel_replays': sentinel_replays,
               'post_init_resume': post_init_resume}[cfg['case']]()
    (out/'capture.bin').write_bytes(container())
    result = {'status': 'passed', 'case': cfg['case'], 'cpu': cfg['cpu'],
              'checks': checks, 'records': records, 'details': details}
    (out/'result.json').write_text(json.dumps(result, indent=2)+'\n')
except Exception as exc:
    (out/'failure.json').write_text(json.dumps({'error': repr(exc), 'pc': reg('pc'),
        'cpsr': reg('cpsr'), 'sctlr': reg('SCTLR_EL1'), 'checks_completed': checks}, indent=2)+'\n')
    raise
