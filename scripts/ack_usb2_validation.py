"""Shared strict checks for active USB2 hardware trials.

The original pinned trial preparer remains historical evidence. New profiles
supply exact build identities and fragment paths to these active checks.
"""
from lya_local import REFERENCE_SERIAL
import hashlib
import json
import struct

from ack_geometry import target_work
from collect_lya_usb_reference import fdt_nodes
from prepare_ack_usb_observe_test import (REPORT_STATUSES, EXPECTED_CASES,
                                         GUARD_CASES, source_hashes_match)
from sync_ack_build import ROOT, WORK
from verify_ack_early import require, sha


def verify_host_reports(reports, symbols, lines, *, target, pins, verifier_pins):
    """Accept full or condensed reports; never needs records/expected_rows."""
    for name, status in REPORT_STATUSES.items():
        report = reports[name]
        require(report.get('target') == target and report.get('status') == status,
                'Wrong target/status: '+name)
        require(report.get('image_sha256') == pins['Image'],
                'Wrong Image in '+name)
    idmap, boot, placement, mmu = (reports[n] for n in REPORT_STATUSES)
    for report in [placement, mmu]:
        require(report.get('vmlinux_sha256') == pins['vmlinux'], 'Wrong tested ELF')
    source_hashes_match(boot['source_hashes'])
    source_hashes_match(mmu['source_hashes'])
    idmap_paths = {
        'map_range.c': WORK/'lya-kernel/arch/arm64/kernel/pi/map_range.c',
        'lya-idmap.h': WORK/'lya-kernel/arch/arm64/kernel/pi/lya-idmap.h',
        'ack-idmap-test.c': ROOT/'scripts/tests/ack-idmap-test.c',
        'ack_geometry.py': ROOT/'scripts/ack_geometry.py',
        'verify_ack_idmap.py': ROOT/'scripts/verify_ack_idmap.py',
    }
    require(set(idmap['source_hashes']) == set(idmap_paths), 'Incomplete idmap provenance')
    for name, path in idmap_paths.items():
        require(sha(path) == idmap['source_hashes'][name], 'Idmap source mismatch: '+name)
    require(sha(ROOT/'scripts/verify_ack_checkpoint_placement.py') == verifier_pins['scripts/verify_ack_checkpoint_placement.py'],
            'Placement verifier changed since this pinned trial')
    disassembly = target_work('checkpoint-placement', target)/'disassembly.txt'
    require(sha(disassembly) == placement['disassembly_sha256'], 'Placement disassembly changed')
    require([placement.get(n) for n in ['primary_mapped_checkpoints', 'mmu_internal_checkpoints',
            'mmu_rejection_checkpoint', 'secondary_extra_checkpoints']] == [2, 5, 1, 0],
            'Checkpoint coverage incomplete')
    require(mmu['geometry'] == boot['geometry'] == idmap['geometry'], 'Table geometries differ')
    require(mmu.get('case_filter') is None and not mmu.get('control_probe'), 'Partial/probe MMU suite')
    cases = mmu['cases']
    require(len(cases) == 22 and {(c['cpu'], c['case']) for c in cases} == EXPECTED_CASES,
            'Complete 22-case MMU matrix required')
    require(mmu.get('shared_capture_enabled'), 'Shared capture not tested')
    require(mmu.get('hw_afdbm_enabled') == ('CONFIG_ARM64_HW_AFDBM=y' in lines), 'AFDBM mismatch')
    require('CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE=y' in lines and
            mmu.get('legacy_cpu_state_enabled') and mmu.get('resume_debug_mask_before_mdscr_restore') and
            mmu.get('initial_sctlr_fallback_guard_bits') == [0, 2], 'Legacy CPU-state contract incomplete')
    permanent = ['lya_boot_capture_slots', 'lya_boot_capture_slots_end',
                 'lya_ack_initial_write_begin', 'lya_ack_initial_write_end',
                 'lya_ack_pre_begin', 'lya_ack_pre_end',
                 'lya_ack_rejected_begin', 'lya_ack_rejected_end',
                 'lya_boot_capture_render_page', 'lya_boot_capture_carousel',
                 'lya_boot_capture_clear_viewport', 'lya_entry_text', 'lya_entry_text_mapped',
                 'lya_entry_font', 'lya_diag_mmu_registers', 'lya_diag_firmware_events',
                 'lya_diag_tcr_requested', '__pi_lya_diag_idmap_ready']
    lifetime = mmu['capture_lifetime_metadata']
    require(lifetime.get('storage_outside_init') and lifetime.get('shared_helpers_outside_init'),
            'Missing lifetime verification')
    for name in set(permanent + lifetime['permanent_dependencies']):
        require(name in symbols and not symbols['__init_begin'] <= symbols[name] < symbols['__init_end'],
                'Freed or missing diagnostic dependency: '+name)
    for name in ['lya_boot_capture_slots', 'lya_diag_tcr_requested', '__pi_lya_diag_idmap_ready']:
        require(symbols['_data'] <= symbols[name] < symbols['__bss_start'], 'Nonpermanent data: '+name)
    require(symbols['lya_boot_capture_slots_end'] <= symbols['__bss_start'] and
            symbols['lya_boot_capture_slots_end']-symbols['lya_boot_capture_slots'] == 7*2048,
            'Capture storage bounds differ')
    require(symbols['__pi_init_idmap_pg_end']-symbols['__pi_init_idmap_pg_dir'] >= 9*4096,
            'Insufficient reserved identity tables')
    gprs = {f'x{i}' for i in range(31) if i not in [9, 10, 11]} | {'sp', 'cpsr'}
    paged_cases, capture_checks, warm_cases = 0, 0, 0
    probes, guards = [], []
    setup = {'CPACR': 0x300000, 'MDSCR': 0x1000, 'DAIF': 0x1c0,
             'MAIR': 0x40044ffff, 'TCR': 0x32b5593519}
    for case in cases:
        require(case['boot_el'] == 1 and case.get('pixel_match'), 'Framebuffer/EL check missing')
        mapping = case['boot_map_check']
        require(mapping.get('all_translations_and_permissions_match') and
                mapping.get('identity_translations_permissions_and_holes_match'), 'Mapping check failed')
        cap = case['capture']
        require(cap.get('permanent_lifetime_checked'), 'Case lacks lifetime check')
        cold_checks = [check for check in cap['checks'] if not check['committed_skip']]
        terminal = case['case'] == 'enable_rejected' or case['case'].startswith('firmware_')
        slots = {0, 1, 2, 5} | ({6} if terminal else set() if case['case'].endswith('_abort') else {3})
        require({c['slot'] for c in cold_checks} == slots and len(cold_checks) == len(slots),
                'Capture stage coverage differs: '+case['name'])
        for check in cap['checks']:
            require(check['exact_slot_bounds_and_canaries'] and set(check['preserved_registers']) == gprs,
                    'Capture bounds/register preservation failed')
            require(check['committed_skip'] or check['all_fields_match_cpu_and_loaded_code'],
                    'Capture data/code mismatch')
            if check['site'] == 'pre' and not check['committed_skip']:
                require(bool(check['independent_descriptor_reads']), 'No independent table oracle')
            capture_checks += 1
        contract = cap['cpu_state_contract']
        require(contract['legacy_mode'] and contract['setup_expected'] == setup and
                2 in contract['checked_slots'], 'CPU setup contract mismatch')
        probes += contract['initial_input_probes']
        if terminal:
            require([p['index'] for p in cap['pages']] == list(range(7)) and
                    all(p.get('pixel_match') for p in cap['pages']), 'Paged framebuffer check missing')
            require(len(cap['renderer_checks']) == 8 and
                    all(c['callee_state_preserved'] and c['capture_read_only'] for c in cap['renderer_checks']),
                    'Renderer preservation missing')
            paged_cases += 1
        else:
            require(not cap['pages'], 'Unexpected paged case')
        if cap.get('renderer_guard_probes'):
            guards.append(cap['renderer_guard_probes'])
        if case['case'] == 'warm_resume':
            warm = case['warm_resume']
            require(all(warm.get(n) for n in ['init_memory_zeroed', 'executed_real_cpu_resume',
                    'committed_capture_unchanged', 'resident_helpers_and_storage']) and
                    type(warm.get('stop_at_cpu_resume_return')) is int and
                    warm.get('fresh_stack_preserved', 0) > 0 and warm['sctlr_after_resume'] & 1,
                    'Post-init resume contract failed')
            require({c['site'] for c in cap['checks'] if c['committed_skip']} == {'initial_write', 'pre'},
                    'Warm committed-snapshot skips untested')
            warm_cases += 1
    require(paged_cases == 15 and warm_cases == 2, 'Paged/warm coverage incomplete')
    expected_probes = {'preserve_phone': (0x30d50838, 0x30d50838),
                       'clear_endianness': (0x33d50838, 0x30d50838),
                       'cache_on_fallback': (0x30d5083c, 0x30500800)}
    require(len(probes) == 3 and {p['name'] for p in probes} == set(expected_probes), 'Initial-state probes missing')
    for probe in probes:
        incoming, requested = expected_probes[probe['name']]
        require(probe['incoming_sctlr'] == incoming and probe['requested_sctlr'] == requested and
                probe['observed_sctlr'] == requested and probe['actual_initial_msr_and_isb_executed'] and
                probe['capture_untouched'], 'Initial SCTLR probe failed')
    require(len(guards) == 1, 'Renderer guard suite missing')
    guard = guards[0]
    require(guard.get('sentinel_complete_pixel_match') and guard['sentinel_byte'] == 0xa5 and
            guard['clear_viewport'] == [96, 96, 1247, 3087] and len(guard['cases']) == 13 and
            {c['name'] for c in guard['cases']} == GUARD_CASES and
            all(all(c.get(n) for n in ['framebuffer_unchanged', 'page_index_unchanged',
                    'capture_unchanged', 'callee_state_preserved']) for c in guard['cases']),
            'Renderer viewport/13 failure guards not validated')
    return {'mmu_cases': 22, 'paged_framebuffers': 105, 'warm_resume_cases': 2,
            'capture_checks': capture_checks, 'renderer_failure_guards': 13,
            'legacy_cpu_state_contract': True, 'permanent_lifetime_checked': True}


def check_board(raw, symbols, lines, *, fragment):
    require(raw[56:60] == b'ARM\x64', 'Not an ARM64 Image')
    offset, size, flags = struct.unpack_from('<3Q', raw, 8)
    require(offset == 0x80000 and flags & 7 == 2 and len(raw) <= size and offset+size < 0x10000000,
            'Image exceeds LYA early load bounds')
    for line in fragment.read_text().splitlines():
        if line.startswith('CONFIG_') or (line.startswith('# CONFIG_') and line.endswith(' is not set')):
            require(line in lines, 'USB2 fragment differs: '+line)
    for line in ['CONFIG_CFI=y', 'CONFIG_SHADOW_CALL_STACK=y', '# CONFIG_MODULES is not set',
                 'CONFIG_REGMAP_SPMI=y', 'CONFIG_USB_F_FS=y']:
        require(line in lines, 'Dependency/protection mismatch: '+line)
    for key in ['CONFIG_USB_DWC3_HOST', 'CONFIG_USB_DWC3_DUAL_ROLE']:
        require(key+'=y' not in lines and key+'=m' not in lines, 'Host/dual-role path enabled: '+key)
    for name in ['lya_hwlocks_probe', 'lya_voltage_probe', 'lya_ldo23_adopt_probe',
                 'lya_usb2_glue_probe', 'lya_usb2_probe', 'lya_clocks_probe', 'lya_usb_clocks_health',
                 'lya_spmi_probe', 'dwc3_core_probe', 'lya_restart_probe', 'lya_screen_console_init']:
        require(name in symbols, 'Missing linked provider: '+name)
    position = symbols['__dtb_start']-symbols['_text']
    magic, length = struct.unpack_from('>II', raw, position)
    require(magic == 0xd00dfeed and 0 < length < 0x10000, 'Invalid embedded board DT')
    dt = raw[position:position+length]
    nodes = fdt_nodes(dt)
    baseline = fdt_nodes((ROOT/'artifacts/kernel-ack-screen-75bf78a85959/embedded.dtb').read_bytes())
    for path, props in baseline.items():
        require(nodes.get(path) == props, 'Known-good RAM/CPU/display/interrupt board changed: '+path)
    cells = lambda *values: struct.pack('>'+str(len(values))+'I', *values)
    def prop(path, key, expected):
        require(nodes[path].get(key) == expected, 'DT property differs: '+path+':'+key)
    prop('/spmi', 'compatible', b'hisilicon,kirin980-spmi-secure\0')
    require('hisilicon,allow-writes' not in nodes['/spmi'], 'Secure SPMI must stay read-only')
    pmic = '/spmi/pmic@9'
    prop(pmic, 'compatible', b'hisilicon,hi6421v700-usb-ldo23-adopt\0')
    prop(pmic, 'reg', cells(9, 0))
    prop(pmic, 'hisilicon,adopt-enabled-ldo23', b'')
    ldo = pmic+'/regulators/ldo23'
    prop(ldo, 'regulator-min-microvolt', cells(3200000))
    prop(ldo, 'regulator-max-microvolt', cells(3200000))
    prop(ldo, 'regulator-always-on', b'')
    prop('/usb-abb-clock', 'status', b'disabled\0')
    require('/syscon@ff200000' not in nodes and 'hisilicon,usb-misc-syscon' not in nodes['/usb-state-audit'],
            'Passive observer must not compete with active USB-misc mapping')
    for path, address, compatible in [('/syscon@fff35000',0xfff35000,b'syscon\0'),
            ('/syscon@fff0a000',0xfff0a000,b'syscon\0'),
            ('/syscon@e8a09000',0xe8a09000,b'hisilicon,kirin980-hwspinlock\0')]:
        prop(path, 'reg', cells(0,address,0,0x1000)); prop(path,'compatible',compatible)
    voltage = '/usb-voltage@fff31000'
    prop(voltage,'compatible',b'hisilicon,kirin980-usb-voltage\0')
    prop(voltage,'reg',cells(0,0xfff31000,0,0x1000,0,0xe896b000,0,0x1000))
    prop(voltage,'reg-names',b'pmctrl\0ipc\0')
    prop(voltage,'hwlocks',nodes['/syscon@e8a09000']['phandle']+cells(19))
    clock = '/usb-clocks'; phy = '/phy@ff200000'; glue = '/usb2-dwc3'; dwc = glue+'/dwc3@ff100000'
    prop(clock,'compatible',b'hisilicon,kirin980-usb-clocks\0')
    prop(clock,'#clock-cells',cells(1))
    prop(clock,'hisilicon,usb-voltage',nodes[voltage]['phandle'])
    prop(clock,'clocks',nodes['/usb-oscillator']['phandle'])
    prop('/usb-oscillator','clock-frequency',cells(38400000))
    prop(phy,'compatible',b'hisilicon,kirin980-usb2-phy\0')
    prop(phy,'reg',cells(0,0xff200000,0,0x1000))
    prop(phy,'#phy-cells',cells(0))
    prop(phy,'usb-phy-supply',nodes[ldo]['phandle'])
    prop(phy,'clocks',b''.join(nodes[clock]['phandle']+cells(i) for i in [0,2,3,4]))
    prop(phy,'clock-names',b'hclk_usb3otg\0aclk_usb3otg\0clk_usb3phy_ref\0clk_usb2phy_ref\0')
    prop(phy,'hisilicon,eye-diagram-param',cells(0x00fdfee4))
    prop(phy,'hisilicon,experimental-cold-usb2',b'')
    for owner in [clock,phy,'/usb-state-audit']:
        for name,provider in [('pericrg','/syscon@fff35000'),('sctrl','/syscon@fff0a000')]:
            prop(owner,'hisilicon,'+name+'-syscon',nodes[provider]['phandle'])
    for owner in [clock,'/usb-state-audit']:
        prop(owner,'hisilicon,pctrl-syscon',nodes['/syscon@e8a09000']['phandle'])
    prop(glue,'compatible',b'hisilicon,kirin980-usb2-dwc3\0')
    prop(glue,'phys',nodes[phy]['phandle']); prop(glue,'phy-names',b'usb2-phy\0')
    prop(glue,'hisilicon,experimental-cold-usb2',b'')
    prop(dwc,'compatible',b'snps,dwc3\0'); prop(dwc,'reg',cells(0,0xff100000,0,0x100000))
    prop(dwc,'interrupts',cells(0,159,4)); prop(dwc,'interrupt-names',b'peripheral\0')
    for name, value in [('dr_mode','peripheral'),('maximum-speed','high-speed'),
                        ('phy_type','utmi_wide'),('snps,hsphy_interface','utmi'),('phy-names','usb2-phy')]:
        prop(dwc,name,value.encode()+b'\0')
    prop(dwc,'phys',nodes[phy]['phandle']); prop(dwc,'clocks',nodes[clock]['phandle']+cells(3))
    prop(dwc,'clock-names',b'ref\0')
    for quirk in ['snps,dis_u2_susphy_quirk','snps,dis_u3_susphy_quirk']: prop(dwc,quirk,b'')
    require([path for path,p in nodes.items() if b'snps,dwc3' in p.get('compatible',b'').split(b'\0')] == [dwc],
            'Expected exactly one USB2 peripheral controller')
    for path, p in nodes.items():
        require(not any(k in p for k in ['usb-role-switch','extcon','vbus-supply']),
                'Unexpected role/host/VBUS source provider: '+path)
    return dt


def check_driver_tests():
    paths = [WORK/'usb-active/usb2-host-tests.json', WORK/'usb-gates/host-tests.json',
             ROOT/'reports/kernel-ack-usb2-driver-tests.json', WORK/'usb-power/host-tests.json']
    values = [json.loads(p.read_text()) for p in paths]
    phy, gates, consolidated, voltage = values
    require(consolidated['status']=='passed_current_sources_verified' and not consolidated['device_execution'],
            'Current driver evidence missing')
    adopt=consolidated['suites']['adoption']['result']
    require(consolidated['suites']['adoption']['rerun_for_current_source'] and
            consolidated['suites']['clocks']['evidence_report_sha256']==sha(paths[1]) and
            consolidated['suites']['phy']['evidence_report_sha256']==sha(paths[0]),
            'Consolidated driver evidence differs')
    require(phy['status']=='passed' and phy['cases']==255 and
            phy['actual_adapter_mmio_functions']['cases']==25925 and
            phy['actual_adapter_ccf_retention']['cases']==10, 'PHY transaction/guard tests incomplete')
    require(gates['result']=='pass' and gates['cases']==67 and
            gates['provider_adapter_health']['result']=='pass', 'Clock gate/retention tests incomplete')
    require(adopt['status']=='passed_full_driver_adoption_mocks' and adopt['cases']==22 and
            adopt['register_write_callbacks']==0, 'LDO read-only adoption tests incomplete')
    require(voltage['status']=='passed' and voltage['transaction_cases']==32, 'Voltage tests incomplete')
    source = ROOT/'device/huawei/lya/ack/usb'
    for report, key in [(phy,'source_sha256'),(gates,'files_sha256'),(voltage,'files_sha256')]:
        for name,digest in report[key].items(): require(sha(source/name)==digest,'Driver test source changed: '+name)
    require(sha(source/'hi6421v700-usb-adopt.c')==adopt['driver_sha256'] and
            sha(source/'test-usb-adopt.py')==adopt['test_sha256'], 'Adoption source changed')
    return {str(p.relative_to(ROOT)): sha(p) for p in paths}


def check_reference(directory, *, expected_boot_id):
    path = directory/'manifest.json'; record = json.loads(path.read_text())
    require(record['status']=='complete' and not record['errors'] and not record['device_mutations_requested'],
            'Incomplete normal-cable reference')
    identity = record['identity_before']
    require(identity == record['identity_after'] and identity['serial']==REFERENCE_SERIAL and
            identity['boot_completed']=='1' and identity['uid']=='0' and identity['boot_id']==expected_boot_id and
            identity['kernel_partition'].split()[0]=='8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689',
            'Reference device identity changed')
    for name, info in record['files'].items():
        require(sha(directory/name)==info['sha256'] and (directory/name).stat().st_size==info['bytes'] and
                info.get('exit_code',0)==0, 'Reference evidence changed: '+name)
    role=(directory/'typec-role.txt').read_text(); udc=(directory/'udc.txt').read_text()
    for attribute,value in [('mode','ufp'),('data_role','device'),('power_role','sink')]:
        require('ATTR '+attribute+'\n'+value+'\n' in role,'Reference is not fixed sink/device')
    require('ATTR state\nconfigured\n' in udc and 'ATTR current_speed\nhigh-speed\n' in udc and
            '/sys/class/udc/ff100000.dwc3' in udc, 'Normal USB2 data path not established on reference')
    power=(directory/'power-supply.txt').read_text().split('PATH /sys/class/power_supply/USB\n',1)[1].split('\nPATH ',1)[0]
    require('ATTR online\n1\n' in power, 'No reference USB supply')
    return {'manifest':str(path.relative_to(ROOT)),'sha256':sha(path),'boot_id':identity['boot_id'],
            'serial':identity['serial'],'role':'ufp/device/sink','reference_usb':'configured/high-speed',
            'scope':'Recorded preflash stock/reference state; the ACK driver must validate its own cold handoff.'}
