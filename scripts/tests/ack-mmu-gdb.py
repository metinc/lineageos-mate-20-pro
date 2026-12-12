"""Executed inside GDB; run the linked phone Image, using only HW breakpoints."""
import json
from pathlib import Path
import runpy
import gdb

cfg = json.loads(Path(CONFIG_PATH).read_text())  # supplied by runner
out = Path(cfg['output'])
addresses = cfg['addresses']
inf = gdb.selected_inferior()
stages = {}
firmware_buffer_unchanged = None
case = cfg['case']
rejection_case = case == 'enable_rejected' or case.startswith('firmware_')
boot_map_check = None
boot_cache_calls = []


def reg(name):
    return int(gdb.parse_and_eval('$' + name)) & ((1 << 64) - 1)


def read64(addr):
    return int.from_bytes(inf.read_memory(addr, 8), 'little')


def write64(addr, value):
    inf.write_memory(addr, value.to_bytes(8, 'little'))


def until(addr):
    if reg('pc') == addr:
        return
    bp = gdb.Breakpoint('*' + hex(addr), type=gdb.BP_HARDWARE_BREAKPOINT, internal=True)
    gdb.execute('continue', to_string=True)
    assert reg('pc') == addr, (hex(reg('pc')), hex(addr))
    bp.delete()


def snapshot(name):
    stages[name] = {k: reg(k) for k in ['pc', 'cpsr', 'SCTLR_EL1', 'TCR_EL1',
                                      'TTBR0_EL1', 'TTBR1_EL1', 'MAIR_EL1',
                                      'VBAR_EL1', 'ESR_EL1', 'ELR_EL1', 'FAR_EL1',
                                      'ID_AA64MMFR0_EL1', 'CPACR_EL1', 'MDSCR_EL1']}


def remove_leaf(va):
    table = reg('TTBR0_EL1') & 0x0000fffffffff000
    for level in range(cfg['geometry']['identity_root_level'], 4):
        address = table + ((va >> (39 - 9 * level)) & 511) * 8
        entry = read64(address)
        assert entry & 1
        if level == 3 or (level == 2 and entry & 3 == 1):
            write64(address, 0)
            return {'descriptor_address': address, 'old_descriptor': entry,
                    'va': va, 'leaf_level': level}
        assert entry & 3 == 3
        table = entry & 0x0000fffffffff000
    raise AssertionError('No leaf')


def check_boot_map():
    geometry = cfg['geometry']
    tcr = reg('TCR_EL1')
    assert tcr & 63 == 64-geometry['identity_va_bits'], 'Wrong T0SZ'
    assert (tcr >> 16) & 63 == 64-geometry['kernel_va_bits'], 'Wrong T1SZ'
    if not cfg['hw_afdbm_enabled']:
        assert reg('TCR_EL1') & ((1<<39) | (1<<40)) == 0, 'HA/HD enabled despite AFDBM-off config'
    root = addresses['boot_root']
    assert boot_cache_calls == [{'start':root,'end':root+16*4096,'mmu_and_dcache_off':True}]
    assert reg('TTBR1_EL1') == root
    data = bytes(inf.read_memory(root, 16*4096))
    assert bytes(inf.read_memory(addresses['reserved_root'],4096)) == bytes(4096)
    def walk_blob(blob, base, root_level, va):
        table = base
        for level in range(root_level, 4):
            assert base <= table <= base+len(blob)-4096
            shift = 39-9*level
            offset = table-base+((va>>shift)&511)*8
            pte = int.from_bytes(blob[offset:offset+8],'little')
            if not pte & 1:
                return None
            if level==3 or (level==2 and pte & 3==1):
                return ((pte & 0x0000fffffffff000) | (va & ((1<<shift)-1)),pte)
            assert pte & 3 == 3
            table = pte & 0x0000fffffffff000
        raise AssertionError('Invalid boot table walk')
    def walk(va):
        return walk_blob(data, root, geometry['kernel_root_level'], va)
    start = cfg['kernel_virtual_start']
    count = 0
    for lo,hi,executable in cfg['boot_segments']:
        for pa in range(lo,hi,4096):
            translated,pte = walk(start+pa-0x80000)
            assert translated == pa
            assert pte & (1<<10)  # access flag
            assert (pte >> 8) & 3 == 3  # inner shareable
            assert (pte >> 2) & 7 == 0  # MT_NORMAL, not device memory
            assert pte & (1<<54) and not pte & (1<<6)  # no EL0 execute/access
            assert bool(pte & (1<<7)) == executable  # code RO, data RW
            assert bool(pte & (1<<53)) != executable  # code X, data NX
            count += 1
    assert walk(start-4096) is None
    assert walk(start+cfg['boot_segments'][-1][1]-0x80000) is None
    idroot = addresses['idmap_root']
    assert reg('TTBR0_EL1') == idroot
    identity = bytes(inf.read_memory(idroot, addresses['idmap_end']-idroot))
    def idwalk(va):
        return walk_blob(identity, idroot, geometry['identity_root_level'], va)
    identity_count = 0
    mair = reg('MAIR_EL1')
    for lo,hi,kind in cfg['identity_segments']:
        for va in range(lo,hi,4096):
            translated,pte = idwalk(va)
            assert translated == va
            assert pte & (1<<10) and (pte>>8)&3 == 3
            assert pte & (1<<54) and not pte & (1<<6)
            assert bool(pte & (1<<7)) == (kind == 'code')
            assert bool(pte & (1<<53)) != (kind == 'code')
            attr = (mair >> (8*((pte>>2)&7))) & 255
            assert attr == (0 if kind == 'device' else 255)
            identity_count += 1
    holes = [(cfg['identity_segments'][0][0], cfg['identity_segments'][1][1])]
    holes += [(lo,hi) for lo,hi,kind in cfg['identity_segments'] if kind == 'device']
    for lo,hi in holes:
        assert idwalk(lo-4096) is None and idwalk(hi) is None
    (out/'initial-ttbr0.bin').write_bytes(identity)
    (out/'provisional-ttbr1.bin').write_bytes(data)
    return {'pages_checked':count,'root':root,'reserved_root_empty':True,
            'geometry_verified':geometry,'identity_pages_checked':identity_count,
            'identity_translations_permissions_and_holes_match':True,
            'hardware_access_dirty_update_disabled':reg('TCR_EL1') & ((1<<39)|(1<<40)) == 0,
            'all_translations_and_permissions_match':True,'cache_invalidation':boot_cache_calls}


class BootCacheBreakpoint(gdb.Breakpoint):
    def stop(self):
        if reg('x0') == addresses['boot_root']:
            boot_cache_calls.append({'start':reg('x0'),'end':reg('x1'),
                                     'mmu_and_dcache_off':reg('SCTLR_EL1') & 5 == 0})
        return False


cache_hook = BootCacheBreakpoint('*'+hex(addresses['cache_invalidate']),
                                 type=gdb.BP_HARDWARE_BREAKPOINT,internal=True)

capture = None
if cfg.get('capture'):
    capture_type = runpy.run_path(str(Path(__file__).with_name('ack-capture-gdb.py')))['CaptureChecks']
    capture = capture_type(cfg, reg, until, inf)
    capture.install()


if cfg.get('control_probe'):
    until(addresses['logger_call'])
    boot_map_check = check_boot_map()
    requested_sctlr = reg('x0')
    assert requested_sctlr == 0x34f5d91d, 'Legacy SCTLR trial value differs'
    assert reg('TCR_EL1') & ((1<<38) | (1<<52)) == 0, 'MTE-related TCR bits remain'
    snapshot('before_enable')
    requested_tcr = read64(addresses['tcr_requested'])
    probe_rows = []
    writes = []
    class PairBreakpoint(gdb.Breakpoint):
        def stop(self):
            assert reg('SCTLR_EL1') & 5 == 0
            label = bytes(inf.read_memory(reg('x21'), 32)).split(b'\0')[0].decode()
            probe_rows.append({'row': reg('x19'), 'label': label,
                               'requested': reg('x20'), 'readback': reg('x24')})
            return False
    class WriteBreakpoint(gdb.Breakpoint):
        def stop(self):
            assert reg('SCTLR_EL1') & 5 == 0
            instruction = next(x for x in addresses['probe_writes'] if x['address'] == reg('pc'))
            value = reg(instruction['operand'])
            if instruction['register'] == 'SCTLR_EL1':
                assert value & 5 == 0, 'Probe attempted to enable MMU or D-cache'
            writes.append(dict(instruction, value=value))
            return False
    hooks = [PairBreakpoint('*'+hex(addresses['pair']), type=gdb.BP_HARDWARE_BREAKPOINT, internal=True)]
    hooks += [WriteBreakpoint('*'+hex(x['address']), type=gdb.BP_HARDWARE_BREAKPOINT, internal=True)
              for x in addresses['probe_writes']]
    until(addresses['probe_halt'])
    snapshot('control_probe_done')
    assert reg('SCTLR_EL1') == stages['before_enable']['SCTLR_EL1']
    assert reg('TCR_EL1') == stages['before_enable']['TCR_EL1']
    assert [x['row'] for x in probe_rows] == list(range(32, 46))
    assert len(writes) == 14
    nomte = requested_tcr & ~((1<<38) | (1<<52))
    noha = nomte & ~((1<<39) | (1<<40))
    geommask = 63 | (63<<16)
    old_tcr = 0x30b5593519 | (requested_tcr & (7<<32))
    expected_requests = [requested_tcr, requested_tcr, nomte, noha,
                         (noha & ~geommask) | 25 | (25<<16), old_tcr,
                         (old_tcr & ~geommask) | 16 | (16<<16), requested_sctlr & ~5, requested_sctlr & ~5,
                         requested_sctlr & ~((1<<57)|5),
                         requested_sctlr & ~((1<<57)|(1<<37)|5), 0x34f5d918,
                         stages['before_enable']['TCR_EL1'], stages['before_enable']['SCTLR_EL1']]
    assert [x['requested'] for x in probe_rows] == expected_requests
    assert [x['value'] for x in writes] == expected_requests
    assert [x['register'] for x in writes] == ['TCR_EL1']*7 + ['SCTLR_EL1']*5 + ['TCR_EL1','SCTLR_EL1']
    assert [x['operand'] for x in writes] == ['x16'] + ['x10']*7 + ['x0'] + ['x10']*5
    preserved = []  # terminal mode does not return to boot caller
    injection = None
    for hook in hooks:
        hook.delete()
else:
    until(addresses['logger_call'])
    boot_map_check = check_boot_map()
    preserved = ['x' + str(n) for n in [0, 1, 2, 3] + list(range(18, 30))] + ['sp', 'cpsr']
    before = {k: reg(k) for k in preserved}
    requested_sctlr = reg('x0')
    assert requested_sctlr == 0x34f5d91d, 'Legacy SCTLR trial value differs'
    assert reg('TCR_EL1') & ((1<<38) | (1<<52)) == 0, 'MTE-related TCR bits remain'
    until(addresses['logger_call'] + 4)
    assert {k: reg(k) for k in preserved} == before, 'Register logger corrupted boot state'
    assert reg('x30') == addresses['logger_call'] + 4
    until(addresses['sctlr_write'])
    snapshot('before_enable')
    assert reg('SCTLR_EL1') & 5 == 0
    assert reg('VBAR_EL1') == addresses['vectors']
    assert read64(addresses['ready']) == 0x4c59414d
    injection = None
    if case == 'gate_rejected':
        write64(addresses['ready'], 0)
    elif case == 'data_abort':
        injection = remove_leaf(0xe865001c)
    elif case == 'instruction_abort':
        injection = remove_leaf(addresses['sctlr_write'])
    elif rejection_case:
        # Model a write with no effect by skipping it in the debugger. This
        # tests the kernel guard, not any specific Huawei firmware behavior.
        gdb.execute('set $pc = ' + hex(addresses['sctlr_write'] + 4))
        injection = {'type': 'debugger_skipped_sctlr_write'}

    if rejection_case:
        until(addresses['firmware_hvc'])
        assert reg('SCTLR_EL1') & 5 == 0
        assert reg('x0') == 0xc900000b
        assert all(reg('x'+str(n)) == 0 for n in range(1, 8))
        firmware = (out/'firmware-buffer.bin').read_bytes()
        inf.write_memory(0x114f1000, firmware)
        gdb.execute('set $x0 = '+hex(cfg['firmware_response']['address']))
        gdb.execute('set $x1 = '+hex(cfg['firmware_response']['size']))
        gdb.execute('set $pc = '+hex(addresses['firmware_hvc']+4))
        until(capture.p['lya_boot_capture_pages'] if capture else addresses['mmu_rejected_halt'])
        assert bytes(inf.read_memory(0x114f1000, len(firmware))) == firmware
        firmware_buffer_unchanged = True
        snapshot('capture_carousel_entry' if capture else 'mmu_rejected_halt')
        assert reg('SCTLR_EL1') == stages['before_enable']['SCTLR_EL1']
        assert reg('SCTLR_EL1') & 5 == 0
    elif case.endswith('_abort'):
        until(addresses['halt'])
        snapshot('fatal_halt')
        print('FAULT_REGISTERS', json.dumps(stages['fatal_halt']), flush=True)
        assert reg('SCTLR_EL1') & 5 == 0
        assert (reg('ESR_EL1') >> 26) == (0x21 if case == 'instruction_abort' else 0x25)
        # The larger BPF-enabled Image can place this instruction in a
        # level-2 block instead of a level-3 page. Require the exact fault
        # level of the descriptor we actually invalidated, not a fixed L3.
        assert reg('ESR_EL1') & 63 == 4 + injection['leaf_level'], (
            'Translation fault level differs from removed descriptor',
            hex(reg('ESR_EL1')), injection)
        if case == 'data_abort':
            assert reg('FAR_EL1') == 0xe865001c
        else:
            assert reg('FAR_EL1') == addresses['sctlr_write'] + 4
        # Original register snapshots survive the switch to uncached physical output.
        stages['saved_fault'] = dict(zip(['ESR_EL1', 'ELR_EL1', 'FAR_EL1', 'SCTLR_EL1',
                                        'TCR_EL1', 'TTBR0_EL1', 'TTBR1_EL1', 'MAIR_EL1',
                                        'VECTOR', 'VBAR_EL1'],
                                       [read64(reg('sp') + n * 8) for n in range(10)]))
        assert stages['saved_fault']['VECTOR'] == 4
        assert stages['saved_fault']['SCTLR_EL1'] & 5 == 5
    else:
        until(addresses['mmu_return'])
        snapshot('mmu_return')
        assert reg('SCTLR_EL1') & 5 == 5
        until(addresses['mapped_returns'][0])
        snapshot('first_renderer_return')
        until(addresses['mapped_returns'][1])
        snapshot('pi_and_second_renderer_return')
        until(addresses['virtual_branch'])
        target = reg('x8')
        assert target == addresses['virtual_entry']
        gdb.execute('stepi', to_string=True)
        assert reg('pc') == target
        snapshot('virtual_entry')
        if capture:
            until(capture.s['lya_ack_virtual_end']+0x80000)
        assert reg('TTBR1_EL1') == addresses['swapper_root']
        assert bytes(inf.read_memory(addresses['reserved_root'],4096)) == bytes(4096)
        assert bytes(inf.read_memory(addresses['boot_root'],16*4096)) == (out/'provisional-ttbr1.bin').read_bytes()
        boot_map_check['regular_table_takeover_verified'] = True


# Physical logo RAM is still mapped in the successful path and MMU-off on faults.
frame = bytes(inf.read_memory(0x36500000, 1440 * 3120 * 4))
(out / 'framebuffer.bin').write_bytes(frame)
warm_resume = None
if capture:
    if rejection_case and not cfg.get('control_probe'):
        capture.carousel()
        if cfg.get('renderer_guard_probes'):
            capture.renderer_guard_probes()
    if case == 'warm_resume':
        warm_resume = capture.warm_resume()
    capture_result = capture.finish()
else:
    capture_result = None
(out / 'result.json').write_text(json.dumps({'case': case, 'stages': stages,
                                           'capture': capture_result, 'warm_resume': warm_resume,
                                           'requested_sctlr': requested_sctlr,
                                           'injection': injection,
                                           'firmware_buffer_unchanged': firmware_buffer_unchanged,
                                           'boot_map_check': boot_map_check,
                                           'control_probe_rows': probe_rows if cfg.get('control_probe') else None,
                                           'logger_registers_preserved': preserved}, indent=2) + '\n')
print('MMU_CASE_EXECUTED', cfg['cpu'], cfg['boot_el'], case)
