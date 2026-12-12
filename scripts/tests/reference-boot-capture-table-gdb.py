"""GDB runner for table helper adversarial fixtures; all hardware is simulated."""
import json
from pathlib import Path
import runpy
import gdb

cfg = json.loads(Path(CONFIG_PATH).read_text())
out = Path(cfg['output'])
inf = gdb.selected_inferior()
layout, tables, syms = cfg['layout'], cfg['table_layout'], cfg['symbols']
oracle = runpy.run_path(str(Path(__file__).with_name('reference-boot-capture-tables.py')))['expected_extension']


def reg(name):
    return int(gdb.parse_and_eval('$'+name)) & ((1 << 64)-1)


def setreg(name, value):
    gdb.execute('set $'+name+' = '+hex(value), to_string=True)


def until(address):
    if reg('pc') == address:
        return
    bp = gdb.Breakpoint('*'+hex(address), type=gdb.BP_HARDWARE_BREAKPOINT, internal=True)
    try:
        gdb.execute('continue', to_string=True)
        assert reg('pc') == address, (hex(reg('pc')), hex(address))
    finally:
        bp.delete()


until(0x80000)
slot = 0x90000
preserved = ['x'+str(i) for i in range(31) if i not in [10, 11]]+['sp', 'cpsr']
results = []
for case in cfg['fixtures']:
    print('Fixture:', case['name'], flush=True)
    inf.write_memory(0xa0000, bytes(0x20000))
    for addr, value in case['memory'].items():
        inf.write_memory(int(addr), value.to_bytes(8, 'little'))
    initial = bytearray(2048)
    initial[:8] = layout['LYA_BC_GUARD_BEFORE'].to_bytes(8, 'little')
    initial[-8:] = layout['LYA_BC_GUARD_AFTER'].to_bytes(8, 'little')
    for field, value in case['captured'].items():
        offset = 8+layout['LYA_BC_I_'+field]*8
        initial[offset:offset+8] = value.to_bytes(8, 'little')
    initial[tables['LYA_BCT_PAYLOAD_END']:-8] = bytes([0xa5])*(2040-tables['LYA_BCT_PAYLOAD_END'])
    inf.write_memory(slot-16, bytes([0x5a])*16+initial+bytes([0x5a])*16)
    read_memory = lambda addr, length: bytes(inf.read_memory(addr, length))
    if case['unused']:
        expected, reads = bytes(initial), []
    else:
        expected, reads = oracle(initial, case['captured'], tables, syms['_text'], syms['_end'], cfg['virtual_entry'], read_memory)
    for i in range(31):
        setreg('x'+str(i), 0x1234000000000000 | ((i+1)*0x010101010101))
    setreg('x9', slot)
    setreg('sp', 0xfeed000000000000)
    setreg('cpsr', 0xa00003c5)
    setreg('pc', syms['unused_entry' if case['unused'] else 'table_entry'])
    before = {name: reg(name) for name in preserved}
    until(syms['unused_end' if case['unused'] else 'table_end'])
    after = {name: reg(name) for name in preserved}
    assert after == before, (case['name'], 'live-register corruption')
    actual = bytes(inf.read_memory(slot-16, 2048+32))
    wanted = bytes([0x5a])*16+expected+bytes([0x5a])*16
    assert actual == wanted, (case['name'], 'capture mismatch',
        [(i-16, actual[i], wanted[i]) for i in range(len(wanted)) if actual[i] != wanted[i]][:20])
    results.append({'name': case['name'], 'exact_bytes_match': True,
        'live_registers_preserved': preserved, 'canaries_and_padding_intact': True,
        'expected_descriptor_addresses': reads})
(out/'result.json').write_text(json.dumps({'status': 'passed', 'fixtures': results}, indent=2)+'\n')
