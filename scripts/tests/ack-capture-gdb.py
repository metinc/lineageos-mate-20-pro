"""Independent privileged capture/LCD/lifetime checks, loaded inside GDB."""
import gzip
import json
from pathlib import Path
import runpy
import gdb


class CaptureChecks:
    def __init__(self, cfg, reg, until, inf):
        self.cfg, self.c, self.reg, self.until, self.inf = cfg, cfg['capture'], reg, until, inf
        self.out = Path(cfg['output'])
        self.p, self.s = self.c['physical'], self.c['symbols']
        self.layout = self.c['layout']
        self.initial = bytes.fromhex(self.c['initial_hex'])
        self.base = self.p['lya_boot_capture_slots']
        self.pending, self.records, self.checks, self.hooks = {}, {}, [], []
        self.failure = None
        self.pages, self.render_checks = [], []
        self.initial_state_checks = []
        self.renderer_probe_active = False
        self.guard_probe_result = None
        self.oracle = runpy.run_path(str(Path(__file__).with_name('reference-boot-capture-tables.py')))['expected_extension']
        self.keep = ['x'+str(n) for n in range(31) if n not in [9, 10, 11]]+['sp', 'cpsr']
        self.system = {'SCTLR': 'SCTLR_EL1', 'TCR': 'TCR_EL1', 'TTBR0': 'TTBR0_EL1',
            'TTBR1': 'TTBR1_EL1', 'MAIR': 'MAIR_EL1', 'VBAR': 'VBAR_EL1',
            'CPACR': 'CPACR_EL1', 'MDSCR': 'MDSCR_EL1', 'MMFR0': 'ID_AA64MMFR0_EL1',
            'MMFR1': 'ID_AA64MMFR1_EL1', 'SPSR': 'SPSR_EL1', 'ESR': 'ESR_EL1',
            'ELR': 'ELR_EL1', 'FAR': 'FAR_EL1'}

    def read(self, address, length):
        reply = gdb.execute('maintenance packet Qqemu.PhyMemMode:1', to_string=True)
        assert 'OK' in reply
        try:
            return bytes(self.inf.read_memory(address, length))
        finally:
            gdb.execute('maintenance packet Qqemu.PhyMemMode:0', to_string=True)

    def write(self, address, data):
        reply = gdb.execute('maintenance packet Qqemu.PhyMemMode:1', to_string=True)
        assert 'OK' in reply
        try:
            self.inf.write_memory(address, data)
        finally:
            gdb.execute('maintenance packet Qqemu.PhyMemMode:0', to_string=True)

    def setreg(self, name, value):
        gdb.execute('set $'+name+' = '+hex(value), to_string=True)

    def data(self):
        return self.read(self.base, len(self.initial))

    def cpu(self):
        cpsr = self.reg('cpsr')
        values = {field: self.reg(name) for field, name in self.system.items()}
        values.update(self.ids)
        values.update(CURRENTEL=((cpsr >> 2) & 3)*4, SPSEL=cpsr & 1,
                      DAIF=cpsr & 0x3c0, NZCV=cpsr & 0xf0000000, SP=self.reg('sp'))
        values.update({'X'+str(n): self.reg('x'+str(n)) for n in [0, 1, 2, 3]+list(range(18, 31))})
        return values

    def breakpoint(self, address, callback):
        owner = self

        class CheckBreakpoint(gdb.Breakpoint):
            def stop(self):
                try:
                    callback()
                    return False
                except Exception as exc:
                    owner.failure = repr(exc)
                    (owner.out/'capture-failure.json').write_text(json.dumps({
                        'error': repr(exc), 'pc': owner.reg('pc'), 'checks': owner.checks}, indent=2)+'\n')
                    return True

        hook = CheckBreakpoint('*'+hex(address), type=gdb.BP_HARDWARE_BREAKPOINT, internal=True)
        self.hooks.append(hook)

    def install(self):
        assert self.data() == self.initial
        self.until(0x80000)
        saved = {name: self.reg(name) for name in ['pc', 'x9', 'x10']}
        self.setreg('pc', 0x4000)
        self.until(0x4008)
        self.ids = {'MIDR': self.reg('x9'), 'MPIDR': self.reg('x10')}
        for name, value in saved.items():
            self.setreg(name, value)
        if self.cfg.get('initial_state_probes'):
            self.probe_initial_sctlr()
        if self.cfg.get('incoming_sctlr') is not None:
            self.write_sctlr(self.cfg['incoming_sctlr'])
        for site, slot in self.c['sites'].items():
            prefix = 'lya_ack_'+site
            begin = self.s[prefix+'_begin']+0x80000 if site == 'virtual' else self.p[prefix+'_begin']
            end = self.s[prefix+'_end']+0x80000 if site == 'virtual' else self.p[prefix+'_end']
            self.breakpoint(begin, lambda name=site, number=slot: self.begin(name, number))
            self.breakpoint(end, lambda name=site, number=slot: self.end(name, number))
        self.breakpoint(self.p['lya_boot_capture_render_page'], self.render_begin)
        self.breakpoint(self.c['renderer_return'], self.render_end)

    def write_sctlr(self, value):
        """Execute actual MSR/ISB; QEMU silently ignores GDB system writes."""
        saved = {name: self.reg(name) for name in ['pc', 'x9']}
        self.setreg('x9', value)
        self.setreg('pc', 0x4010)
        self.until(0x4018)
        assert self.reg('SCTLR_EL1') == value, ('SCTLR fixture write failed', hex(value), hex(self.reg('SCTLR_EL1')))
        for name, previous in saved.items():
            self.setreg(name, previous)

    def probe_initial_sctlr(self):
        saved = {name: self.reg(name) for name in ['x'+str(n) for n in range(31)]+['sp', 'cpsr', 'pc']}
        initial_sctlr = self.reg('SCTLR_EL1')
        original = self.data()
        cases = [('preserve_phone', 0x30d50838), ('clear_endianness', 0x33d50838),
                 ('cache_on_fallback', 0x30d5083c)]
        for name, incoming in cases:
            self.write_sctlr(incoming)
            self.setreg('pc', self.cfg['addresses']['init_kernel_el'])
            self.until(self.p['lya_ack_initial_sctlr_write'])
            expected = ((incoming & ~(3 << 24)) if self.cfg['legacy_cpu_state_enabled'] and not incoming & 5
                        else 0x30500800)
            assert self.reg('x0') == expected, ('Initial SCTLR input guard', name, hex(self.reg('x0')), hex(expected))
            self.until(self.p['lya_ack_initial_sctlr_write']+8)
            assert self.reg('SCTLR_EL1') == expected
            assert self.data() == original, 'Initial probe reached capture detour unexpectedly'
            self.initial_state_checks.append({'name': name, 'incoming_sctlr': incoming,
                'requested_sctlr': expected, 'observed_sctlr': self.reg('SCTLR_EL1'),
                'actual_initial_msr_and_isb_executed': True, 'capture_untouched': True})
            self.write_sctlr(initial_sctlr)
            for register, value in saved.items():
                self.setreg(register, value)

    def check_cpu_state_contract(self):
        legacy = self.cfg['legacy_cpu_state_enabled']
        entry = self.records['0']
        initial_expected = entry['SCTLR'] & ~(3 << 24) if legacy and not entry['SCTLR'] & 5 else 0x30500800
        if self.cfg.get('incoming_sctlr') is not None:
            assert entry['SCTLR'] == self.cfg['incoming_sctlr'], 'Phone-state seed did not reach actual entry capture'
        for slot in ['5', '1', '2']:
            if slot in self.records:
                assert self.records[slot]['SCTLR'] == initial_expected, ('Initial CPU-state preservation', slot)
        expected = {'CPACR': 0x300000 if legacy else 0, 'MDSCR': 0x1000,
                    'DAIF': 0x1c0 if legacy else 0x3c0, 'MAIR': 0x40044ffff}
        tcr = 0x30b5593500 | (64-self.cfg['geometry']['identity_va_bits'])
        tcr = (tcr & ~(63 << 16)) | ((64-self.cfg['geometry']['kernel_va_bits']) << 16)
        tcr |= min(entry['MMFR0'] & 15, 5) << 32
        if not self.cfg['hw_afdbm_enabled']:
            expected['TCR'] = tcr
        for slot in ['2', '3', '6']:
            if slot not in self.records:
                continue
            record = self.records[slot]
            assert {field: record[field] for field in expected} == expected, (
                'CPU setup contract differs', slot, {field: hex(record[field]) for field in expected},
                {field: hex(value) for field, value in expected.items()})
            if slot == '3':
                assert record['SCTLR'] == 0x34f5d91d
        return {'legacy_mode': legacy, 'initial_sctlr': initial_expected,
                'setup_expected': expected, 'checked_slots': [int(n) for n in ['2', '3', '6'] if n in self.records],
                'actual_entry_seed': self.cfg.get('incoming_sctlr'), 'initial_input_probes': self.initial_state_checks}

    def begin(self, site, slot):
        before = self.data()
        expected = self.cpu()
        control_before = expected.copy()
        target = 'lya_ack_initial_sctlr_write' if site == 'initial_write' else 'lya_ack_sctlr_write'
        expected.update(MAGIC=self.layout['LYA_BC_MAGIC'], VERSION=self.layout['LYA_BC_VERSION'],
                        STAGE=slot, CAPTURE_PC=self.reg('pc'),
                        MSR_ADDRESS=self.s[target]+0x80000 if site == 'virtual' else self.p[target])
        words = self.read(self.p[target]-8, 20)
        assert [int.from_bytes(words[n:n+4], 'little') for n in range(0, 20, 4)] == self.c['msr_words'][target]
        for n, field in enumerate(['WORD_M8', 'WORD_M4', 'WORD_0', 'WORD_P4', 'WORD_P8']):
            expected[field] = int.from_bytes(words[4*n:4*n+4], 'little')
        skip = int.from_bytes(before[slot*2048+8:slot*2048+16], 'little') != 0
        wanted = bytearray(before)
        descriptor_reads = []
        if not skip:
            for field, value in expected.items():
                at = slot*2048+8+8*self.layout['LYA_BC_I_'+field]
                wanted[at:at+8] = value.to_bytes(8, 'little')
            if slot == 2:
                # ACK uses its physical load modulo2MiB, not Huawei x23.
                table_input = dict(expected, X23=self.p['_text'] & 0x1fffff)
                extended, descriptor_reads = self.oracle(wanted[slot*2048:(slot+1)*2048], table_input,
                    self.c['tables'], self.p['_text'], self.p['_end'], self.s['__primary_switched'], self.read)
                wanted[slot*2048:(slot+1)*2048] = extended
        self.pending[site] = {'expected': expected, 'before': before, 'wanted': bytes(wanted),
            'control': control_before, 'skip': skip, 'reads': descriptor_reads,
            'preserved': {name: self.reg(name) for name in self.keep}}

    def end(self, site, slot):
        before = self.pending.pop(site)
        after = {name: self.reg(name) for name in self.keep}
        assert after == before['preserved'], ('Live capture state corruption', site,
            {name: [before['preserved'][name], after[name]] for name in self.keep if before['preserved'][name] != after[name]})
        assert self.cpu() == before['control'], ('Capture changed control register', site)
        actual = self.data()
        assert actual == before['wanted'], ('Captured data/bounds mismatch', site,
            [(n, actual[n], before['wanted'][n]) for n in range(len(actual)) if actual[n] != before['wanted'][n]][:24])
        if not before['skip']:
            self.records[str(slot)] = before['expected']
        self.checks.append({'site': site, 'slot': slot, 'committed_skip': before['skip'],
            'all_fields_match_cpu_and_loaded_code': not before['skip'],
            'preserved_registers': self.keep, 'exact_slot_bounds_and_canaries': True,
            'independent_descriptor_reads': before['reads']})

    def render_begin(self):
        self.render_before = {name: self.reg(name) for name in ['x'+str(n) for n in range(18, 31)]+['sp', 'cpsr']}
        self.render_data = self.data()

    def render_end(self):
        after = {name: self.reg(name) for name in self.render_before}
        assert after == self.render_before, 'Page renderer corrupted callee state/NZCV'
        assert self.data() == self.render_data, 'Page renderer mutated captured records'
        if not self.renderer_probe_active:
            self.render_checks.append({'return_value': self.reg('x0'), 'callee_state_preserved': True,
                                       'capture_read_only': True})

    def carousel(self):
        saved = self.data()
        assert int.from_bytes(self.read(self.p['lya_boot_capture_page_count'], 8), 'little') == 7
        for page in list(range(7))+[0]:
            self.until(self.p['lya_boot_capture_page_ready'])
            assert self.reg('x0') == page
            assert int.from_bytes(self.read(self.p['lya_boot_capture_page_index'], 8), 'little') == page
            assert self.data() == saved
            pixels = self.read(0x36500000, 1440*3120*4)
            if len(self.pages) < 7:
                filename = f'capture-page-{page}.bin.gz'
                (self.out/filename).write_bytes(gzip.compress(pixels, compresslevel=1))
                self.pages.append({'index': page, 'frame_file': filename})
            else:
                assert pixels == gzip.decompress((self.out/self.pages[0]['frame_file']).read_bytes()), 'Carousel wrap changed page0'
            self.until(self.p['lya_boot_capture_page_wait'])
            if page == 0 and len(self.render_checks) == 8:
                break
            # Skip only the already-rendered page's three-second dwell.
            # This leaves the actual renderer, epilogue and carousel branches.
            self.setreg('x20', 0)
        assert len(self.render_checks) == 8 and self.data() == saved

    def renderer_guard_probes(self):
        """Call the real page API against sentinel RAM and invalid inputs."""
        saved_cpu = {name: self.reg(name) for name in ['x'+str(n) for n in range(31)]+['sp', 'cpsr', 'pc']}
        frame_base, frame_bytes = 0x36500000, 1440*3120*4
        saved_frame = self.read(frame_base, frame_bytes)
        saved_index = self.read(self.p['lya_boot_capture_page_index'], 8)
        saved_capture = self.data()
        saved_sctlr = self.reg('SCTLR_EL1')
        assert saved_sctlr & 5 == 0
        sentinel = bytes([0xa5])*frame_bytes
        self.write(frame_base, sentinel)
        self.write(self.p['lya_boot_capture_page_index'], bytes.fromhex('8899aabbccddeeff'))
        index_guard = self.read(self.p['lya_boot_capture_page_index'], 8)
        cases = [('format', 0x1c, 0), ('stride', 0x64, 361),
                 ('window_x', 0, 1), ('window_y', 4, 1), ('width', 8, 358),
                 ('height', 0xc, 3118), ('control', 0xd4, 0), ('reserved', 0xd8, 1),
                 ('base_unaligned', 0x60, frame_base+4), ('base_too_low', 0x60, frame_base-16),
                 ('base_end_outside', 0x60, 0x3a400000-frame_bytes+16),
                 ('cache_enabled', None, saved_sctlr | 4), ('invalid_page', None, 7)]
        results = []
        self.renderer_probe_active = True

        def call(page, expected):
            self.setreg('x0', page)
            self.setreg('x30', 0x4008)
            self.setreg('pc', self.p['lya_boot_capture_render_page'])
            self.until(0x4008)
            assert self.reg('x0') == expected & ((1 << 64)-1), ('Page API return value', page, hex(self.reg('x0')))
            assert self.data() == saved_capture

        for name, offset, value in cases:
            old = self.read(0xe8650000+offset, 4) if offset is not None else None
            if old is not None:
                self.write(0xe8650000+offset, value.to_bytes(4, 'little'))
            elif name == 'cache_enabled':
                self.write_sctlr(value)
            call(value if name == 'invalid_page' else 0, -22 if name == 'invalid_page' else -1)
            assert self.read(frame_base, frame_bytes) == sentinel, ('Rejected renderer wrote framebuffer', name)
            assert self.read(self.p['lya_boot_capture_page_index'], 8) == index_guard
            if old is not None:
                self.write(0xe8650000+offset, old)
            elif name == 'cache_enabled':
                self.write_sctlr(saved_sctlr)
            results.append({'name': name, 'framebuffer_unchanged': True, 'page_index_unchanged': True,
                            'capture_unchanged': True, 'callee_state_preserved': True})
        call(0, 0)
        assert int.from_bytes(self.read(self.p['lya_boot_capture_page_index'], 8), 'little') == 0
        filename = 'capture-viewport-sentinel.bin.gz'
        (self.out/filename).write_bytes(gzip.compress(self.read(frame_base, frame_bytes), compresslevel=1))
        self.write(frame_base, saved_frame)
        self.write(self.p['lya_boot_capture_page_index'], saved_index)
        for name, value in saved_cpu.items():
            self.setreg(name, value)
        self.renderer_probe_active = False
        self.guard_probe_result = {'cases': results, 'sentinel_frame_file': filename,
                                  'sentinel_byte': 0xa5, 'clear_viewport': [96, 96, 1247, 3087],
                                  'limitations': ['Invalid CurrentEL and MMU-on renderer input are not injected.']}

    def warm_resume(self):
        saved = self.data()
        init_lo, init_hi = self.p['__init_begin'], self.p['__init_end']
        source_lo, source_hi = self.cfg['addresses']['idmap_root'], self.cfg['addresses']['idmap_end']
        next_page = 0x10000000
        copied = {}

        def clone(table, level, destination=None):
            nonlocal next_page
            key = (table, level)
            if key in copied:
                return copied[key]
            assert source_lo <= table and table+4096 <= source_hi
            if destination is None:
                destination, next_page = next_page, next_page+4096
            copied[key] = destination
            payload = bytearray(self.read(table, 4096))
            if level < 3:
                for offset in range(0, 4096, 8):
                    desc = int.from_bytes(payload[offset:offset+8], 'little')
                    if desc & 3 == 3:
                        child = clone(desc & 0x0000fffffffff000, level+1)
                        desc = (desc & ~0x0000fffffffff000) | child
                        payload[offset:offset+8] = desc.to_bytes(8, 'little')
            self.write(destination, payload)
            return destination

        clone(source_lo, self.cfg['geometry']['identity_root_level'], self.p['idmap_pg_dir'])
        # Execute the real identity-mapped initial SCTLR MSR/ISB. Direct GDB
        # writes to QEMU system registers are silently ignored.
        self.setreg('x0', self.records['2']['SCTLR'])
        self.setreg('pc', self.p['lya_ack_initial_sctlr_write'])
        self.until(self.p['lya_ack_initial_sctlr_write']+8)
        assert self.reg('SCTLR_EL1') & 5 == 0
        self.write(init_lo, bytes(init_hi-init_lo))
        assert self.read(init_lo, init_hi-init_lo) == bytes(init_hi-init_lo)
        assert self.data() == saved
        fresh_sp = 0x11010000
        self.setreg('sp', fresh_sp)
        self.setreg('pc', self.p['cpu_resume'])
        self.until(self.c['cpu_resume_return'])
        assert self.reg('SCTLR_EL1') & 5 == 5 and self.reg('sp') == fresh_sp
        assert self.data() == saved
        assert self.read(init_lo, init_hi-init_lo) == bytes(init_hi-init_lo)
        return {'init_memory_zeroed': True, 'init_physical_range': [init_lo, init_hi],
                'executed_real_cpu_resume': True, 'committed_capture_unchanged': True,
                'resident_helpers_and_storage': True, 'fresh_stack_preserved': fresh_sp,
                'stop_at_cpu_resume_return': self.reg('pc'), 'sctlr_after_resume': self.reg('SCTLR_EL1'),
                'fixture_identity_table_pages': len(copied),
                'identity_tables_fixture_reason': 'Normal C initialization has not run; clone cold mappings into a retained warm root.'}

    def finish(self):
        assert not self.failure, self.failure
        assert not self.pending, ('Unfinished capture macro', self.pending.keys())
        data = self.data()
        assert data[4*2048:5*2048] == self.initial[4*2048:5*2048], 'ACK reserved slot4 was touched'
        (self.out/'capture.bin').write_bytes(data)
        return {'checks': self.checks, 'records': self.records, 'pages': self.pages,
                'renderer_checks': self.render_checks,
                'renderer_guard_probes': self.guard_probe_result,
                'cpu_state_contract': self.check_cpu_state_contract(),
                'carousel_dwell_skipped_by_debugger': bool(self.pages),
                'permanent_lifetime_checked': self.c['lifetime_checked']}
