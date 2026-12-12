#!/usr/bin/env python3
"""Verify the built CFC component, active hardening and unactivated board DT."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess

from elftools.elf.elffile import ELFFile
from collect_lya_usb_reference import fdt_nodes
from prepare_ack_ufs_native_test import canonical

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
BUILD = BASE / 'bazel-bin/devices/huawei/lya/tee/lya_tc_cfc_compile'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    global BUILD
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--bootstrap', action='store_true', help='Verify the isolated bootstrap/sequence compile profile')
    group.add_argument('--board', action='store_true', help='Verify the explicit CFC resource/clock board target')
    args = parser.parse_args()
    board,bootstrap = args.board,args.bootstrap
    target_name = 'lya_tc_bootstrap_compile' if bootstrap else ('lya_tc_cfc_board' if board else 'lya_tc_cfc_compile')
    stem = 'bootstrap' if bootstrap else ('cfc-board' if board else 'cfc')
    BUILD = BASE / ('bazel-bin/devices/huawei/lya/tee/' + target_name)
    source = BASE / 'tee-kernel'
    manifest_path = BASE / 'tee-port/kernel-inputs.json'
    manifest = json.loads(manifest_path.read_text())
    assert manifest['ack_commit'] == json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
    assert subprocess.check_output(['git','-C',str(source),'rev-parse','HEAD'],text=True).strip() == manifest['ack_commit']
    for group,prefix in [('prepared_files',source),('parent_inputs',ROOT)]:
        for name,digest in manifest[group].items():
            assert sha(prefix / name) == digest, name
    baseline = manifest['baseline_manifest']
    assert sha(ROOT / baseline['path']) == baseline['sha256']
    raw = (BUILD / 'Image').read_bytes()
    assert gzip.decompress((BUILD / 'Image.gz').read_bytes()) == raw
    config = gzip.decompress(raw[raw.index(b'IKCFG_ST')+8:raw.index(b'IKCFG_ED')])
    config_path = BUILD.parent / (target_name + '_config/out_dir/.config')
    assert config == config_path.read_bytes()
    settings = config.decode().splitlines()
    for setting in ['CONFIG_HUAWEI_LYA_TC_CFC=y','CONFIG_CFI=y','CONFIG_SHADOW_CALL_STACK=y','CONFIG_PSI=y']:
        assert setting in settings, setting
    symbols = {p[2]:int(p[0],16) for line in (BUILD / 'System.map').read_text().splitlines() if len(p:=line.split()) == 3}
    assert {'lya_tc_cfc_begin','lya_tc_cfc_end','lya_tc_cfc_probe',
            'lya_cfc_voltage_enable','lya_cfc_voltage_disable','lya_cfc_voltage_health',
            'devm_lya_cfc_voltage_get','lya_cfc_clocks_health'} <= symbols.keys()
    if bootstrap:
        assert 'CONFIG_HUAWEI_LYA_TC_BOOTSTRAP=y' in settings
        assert {'lya_tc_bootstrap_prepare','lya_tc_bootstrap_publish','lya_tc_bootstrap_consume',
                'lya_tc_bootstrap_page_releasable','lya_tc_cfc_sequence_run','lya_tc_ring_init',
                'lya_tc_ring_enqueue','lya_tc_ring_reuse','lya_tc_ring_copy_out','lya_tc_ring_copy_shadow_agent',
                'lya_tc_smc_native_init','lya_tc_smc_config_call','lya_tc_smc_send','lya_tc_smc_shadow_start',
                'lya_tc_secs_native_io','lya_tc_secs_init','lya_tc_secs_get','lya_tc_secs_put',
                'lya_tc_startup_run','lya_tc_startup_native_init','lya_tc_startup_native_run',
                'lya_tc_cfc_ready','lya_tc_cfc_startup_ready','lya_tc_cfc_bind_bootstrap',
                'lya_tc_crypto_session','lya_tc_crypto_pad','lya_tc_crypto_native_init',
                'lya_tc_session_get_request','lya_tc_session_get_response','lya_tc_session_open_params','lya_tc_session_clear',
                'lya_tc_mailbox_prepare','lya_tc_mailbox_publish','lya_tc_mailbox_finish','lya_tc_mailbox_alloc',
                'lya_tc_mailbox_address','lya_tc_mailbox_submit','lya_tc_mailbox_complete','lya_tc_mailbox_free',
                'lya_tc_mailbox_native_init','lya_tc_mailbox_native_prepare','lya_tc_mailbox_native_discard',
                'lya_tc_dispatch_init','lya_tc_dispatch_start','lya_tc_dispatch_resume','lya_tc_ring_release_terminal',
                'lya_tc_notify_prepare','lya_tc_notify_publish','lya_tc_notify_activate','lya_tc_notify_take',
                'lya_tc_notify_take_missed','lya_tc_notify_handled','lya_tc_notify_handled_missed',
                'lya_tc_wait_init','lya_tc_wait_attach','lya_tc_wait_detach','lya_tc_wait',
                'lya_tc_wait_wake','lya_tc_wait_broadcast','lya_tc_wait_poison',
                'lya_tc_notify_worker_init','lya_tc_notify_drain','lya_tc_notify_irq_init','lya_tc_notify_irq_arm',
                'lya_tc_shadow_init','lya_tc_shadow_step','lya_tc_shadow_service_init',
                'lya_tc_shadow_queue','lya_tc_shadow_run_fiq','lya_tc_shadow_exit',
                'lya_tc_agents_init','lya_tc_agents_poison','lya_tc_agent_register','lya_tc_agent_process',
                'lya_tc_agent_wait','lya_tc_agent_respond','lya_tc_agent_unregister',
                'lya_tc_auth_timestamp','lya_tc_auth_checksum','lya_tc_auth_verify','lya_tc_auth_sync',
                'lya_tc_token_init','lya_tc_token_prepare','lya_tc_token_publish','lya_tc_token_abort',
                'lya_tc_token_receive','lya_tc_token_resume'} <= symbols.keys()
        assert not any(n.startswith(('__initcall_lya_tc_bootstrap','__initcall_lya_tc_ring','__initcall_lya_tc_smc','__initcall_lya_tc_secs','__initcall_lya_tc_startup','__initcall_lya_tc_mailbox','__initcall_lya_tc_dispatch','__initcall_lya_tc_notify','__initcall_lya_tc_wait','__initcall_lya_tc_shadow','__initcall_lya_tc_agent','__initcall_lya_tc_auth','__initcall_lya_tc_token')) for n in symbols)
    region_names = ['__cfc_area_start','__cfc_audit_start','__cfc_audit_stop',
                    '__cfc_code_end','__cfc_area_stop','__cfc_rules_start','__cfc_rules_stop']
    regions = {name:symbols[name] for name in region_names}
    assert regions['__cfc_area_start'] % 0x80000 == 0
    assert regions['__cfc_area_stop'] - regions['__cfc_area_start'] == 0x80000
    assert symbols['_stext'] <= regions['__cfc_area_start'] < regions['__cfc_code_end']
    assert regions['__cfc_code_end'] <= regions['__cfc_area_stop'] <= symbols['_etext'] <= symbols['__init_begin']
    assert regions['__cfc_audit_start'] == regions['__cfc_audit_stop']
    assert regions['__cfc_rules_start'] == regions['__cfc_rules_stop']
    assert regions['__cfc_rules_start'] % 4096 == 0
    assert symbols['__start_rodata'] <= regions['__cfc_rules_start'] <= symbols['__init_begin']
    with (BUILD/'vmlinux').open('rb') as stream:
        elf = ELFFile(stream)
        section = elf.get_section_by_name('.cfc.text')
        assert section and section['sh_flags'] & 4 and not section['sh_flags'] & 1
        protected_functions = []
        for symbol in elf.get_section_by_name('.symtab').iter_symbols():
            if symbol['st_info']['type'] != 'STT_FUNC' or not symbol.name.startswith(('lya_tc_cfc_','cfc_','lya_tc_ring_','lya_tc_smc_','lya_tc_secs_','lya_tc_startup_','lya_tc_crypto_','lya_tc_session_','lya_tc_mailbox_','lya_tc_dispatch_','lya_tc_notify_','lya_tc_shadow_','lya_tc_wait','lya_tc_agent','lya_tc_auth_','lya_tc_token_','mb_overlap','mb_handle')):
                continue
            if symbol.name == 'lya_tc_cfc_driver_init':
                continue  # The ordinary initcall wrapper is freed with init text.
            assert regions['__cfc_area_start'] <= symbol['st_value']
            assert symbol['st_value']+symbol['st_size'] <= regions['__cfc_code_end'], symbol.name
            protected_functions.append(symbol.name)
        assert {'lya_tc_cfc_begin','lya_tc_cfc_end','cfc_read32'} <= set(protected_functions)
    offset = symbols['__dtb_start'] - symbols['_text']
    magic,size = struct.unpack_from('>II',raw,offset)
    assert magic == 0xd00dfeed
    dt = raw[offset:offset+size]
    nodes = fdt_nodes(dt)
    cfc_nodes = [name for name,props in nodes.items() if b'huawei,lya-trustedcore-cfc-cpu0' in props.get('compatible',b'')]
    assert cfc_nodes == (['/trustedcore-cfc@ed840000'] if board else [])
    prep = json.loads((ROOT / 'reports/kernel-ack-android-init-preparation.json').read_text())
    prior_dt = ROOT / prep['artifacts']['embedded.dtb']['path']
    if board:
        assert 'CONFIG_HUAWEI_LYA_TC_CFC_BOARD=y' in settings
        assert 'CONFIG_BUILTIN_DTB_NAME="hisilicon/kirin980-lya-cfc"' in settings
        before, after = canonical(fdt_nodes(prior_dt.read_bytes())), canonical(nodes)
        assert set(after) - set(before) == set(cfc_nodes)
        assert not set(before) - set(after)
        assert after.pop(cfc_nodes[0]) == {
            'compatible': b'huawei,lya-trustedcore-cfc-cpu0\0',
            'reg': struct.pack('>16I',0,0xed840000,0,0x1000,0,0xed001000,0,0x1000,
                               0,0xed002000,0,0x1000,0,0xec031000,0,0x1000),
            'reg-names': b'cpu0-etm\0cluster-funnel\0cluster-etf\0top-funnel\0',
            'clocks': [('/usb-clocks',(6,)),('/usb-clocks',(8,))],
            'clock-names': b'apb\0at\0',
            'hisilicon,tee-terminal-tmc': struct.pack('>I',0xec036000),
            'status': b'okay\0',
        }
        assert after['/usb-clocks'].pop('hisilicon,enable-cfc-clock') == b''
        assert after == before, 'Unexpected USB/UFS/display/other board change'
        base_config = (BUILD.parent / 'lya_tc_cfc_compile_config/out_dir/.config').read_text().splitlines()
        def config_values(lines):
            return {line.split('=',1)[0]:line for line in lines if line.startswith('CONFIG_')}
        a,b = config_values(base_config),config_values(settings)
        assert {k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)} == {
            'CONFIG_HUAWEI_LYA_TC_CFC_BOARD','CONFIG_BUILTIN_DTB_NAME'}
    else:
        assert dt == prior_dt.read_bytes()
    compiler = BASE / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/llvm-objdump'
    assembly = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
                                        '--disassemble-symbols=lya_tc_cfc_begin',str(BUILD / 'vmlinux')],text=True)
    begin_asm = BASE / ('tee-port/'+stem+'-begin.asm')
    begin_asm.write_text(assembly)
    assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',assembly)
    assert re.search(r'ldr\s+x30,\s*\[x18,\s*#-0x8\]!',assembly)
    # The compiler can outline the inline start helper after added guards;
    # verify indirect-call checks across the actual protected section.
    protected_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
        '--section=.cfc.text',str(BUILD / 'vmlinux')],text=True)
    asm_path = BASE / ('tee-port/'+stem+'-code.asm')
    asm_path.write_text(protected_asm)
    assert re.search(r'brk\s+#0x82[0-9a-f]{2}',protected_asm) and re.search(r'blr\s+x',protected_asm)
    log = BASE / ('tee-port/bootstrap-kernel-build.log' if bootstrap else ('tee-port/cfc-board-build.log' if board else 'tee-port/cfc-kernel-build.log'))
    assert 'Build completed successfully' in log.read_text()
    warnings = [line for line in log.read_text().splitlines() if line.startswith('WARNING:')]
    old_warnings = [line for line in (BASE / 'ufs-port/android-init-build.log').read_text().splitlines() if line.startswith('WARNING:')]
    assert warnings == old_warnings, ('New kernel warning',warnings)
    tests = ROOT / 'reports/kernel-ack-trustedcore-cfc-tests.json'
    tested = json.loads(tests.read_text())
    assert tested['host_returncode'] == 0 and tested['reference_trace_cases'] == 24
    for name,digest in tested['inputs'].items():
        assert sha(ROOT / name) == digest, name
    power_tests = ROOT / 'reports/kernel-ack-trustedcore-power-tests.json'
    power = json.loads(power_tests.read_text())
    assert power['result'] == 'pass' and not power['hardware_validated']
    for name,digest in power['inputs_sha256'].items():
        assert sha(ROOT / name) == digest, name
    bundle = {**{n:BUILD/n for n in ('Image','Image.gz','vmlinux','System.map')},
              'kernel.config':config_path,'kernel-inputs.json':manifest_path,
              'build.log':log,'cfc-tests.json':tests,'cfc-power-tests.json':power_tests,
              'cfc-begin.asm':begin_asm,'cfc-code.asm':asm_path}
    protocol_inputs = []
    if bootstrap:
        protocol_tests = ROOT/'reports/kernel-ack-trustedcore-bootstrap-tests.json'
        tested_protocol = json.loads(protocol_tests.read_text())
        assert tested_protocol['status'] == 'bootstrap_wire_and_cfc_sequence_passed_original_comparison_and_sanitizers'
        for name,digest in tested_protocol['inputs'].items():
            assert sha(ROOT/name)==digest,name
        seq_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols=lya_tc_cfc_sequence_run,lya_tc_bootstrap_consume,lya_tc_bootstrap_publish,lya_tc_bootstrap_prepare,lya_tc_ring_init,lya_tc_ring_enqueue,lya_tc_ring_reuse,lya_tc_ring_copy_out,lya_tc_ring_copy_shadow_agent,lya_tc_ring_wire_lock,lya_tc_ring_wire_unlock',
            str(BUILD/'vmlinux')],text=True)
        protocol_asm = BASE/'tee-port/bootstrap-protocol.asm'
        protocol_asm.write_text(seq_asm)
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',seq_asm) and re.search(r'blr\s+x',seq_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',seq_asm)
        assert re.search(r'ldr\s+x30,\s*\[x18,\s*#-0x8\]!',seq_asm)
        assert not re.search(r'\bsmc\s+#',seq_asm)
        bundle.update({'protocol-tests.json':protocol_tests,'protocol.asm':protocol_asm})
        ring_tests = ROOT/'reports/kernel-ack-trustedcore-ring-tests.json'
        ring = json.loads(ring_tests.read_text())
        assert ring['status'] == 'trustedcore_ring_matches_original_and_faults_fail_closed_host'
        assert ring['concurrent_roundtrips'] == 1024 and ring['concurrent_callers'] == 8
        for name,digest in ring['inputs'].items():
            assert sha(ROOT/name)==digest,name
        bundle['ring-tests.json'] = ring_tests
        smc_tests = ROOT/'reports/kernel-ack-trustedcore-smc-tests.json'
        smc = json.loads(smc_tests.read_text())
        assert smc['status'] == 'trustedcore_smc_frames_and_resume_match_original_host'
        assert smc['original_request_cases'] == 3840 and smc['original_config_cases'] == 36
        for name,digest in smc['inputs'].items():
            assert sha(ROOT/name)==digest,name
        smc_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols=lya_tc_smc_arch_enter,lya_tc_smc_cpu0,lya_tc_smc_worker,lya_tc_smc_config_call,lya_tc_smc_send,lya_tc_smc_shadow_start,lya_tc_smc_exchange,__arm_smccc_smc',
            str(BUILD/'vmlinux')],text=True)
        smc_path = BASE/'tee-port/smc-native.asm'
        smc_path.write_text(smc_asm)
        assert re.search(r'bl\s+[^\n]*<__arm_smccc_smc>',smc_asm)
        assert re.search(r'\bsmc\s+#(?:0x)?0\b',smc_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',smc_asm)
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',smc_asm)
        bundle.update({'smc-tests.json':smc_tests,'smc-native.asm':smc_path})
        secs_tests = ROOT/'reports/kernel-ack-trustedcore-secs-tests.json'
        secs = json.loads(secs_tests.read_text())
        assert secs['status'] == 'secs_firmware_profile_and_serialized_power_owner_verified_host'
        assert secs['concurrent_cycles'] == 1024 and secs['concurrent_callers'] == 8
        for name,digest in secs['inputs'].items():
            assert sha(ROOT/name)==digest,name
        secs_symbols = ['lya_tc_secs_firmware','lya_tc_secs_firmware_cpu','lya_tc_secs_get','lya_tc_secs_put']
        if 'lya_tc_secs_call' in symbols:
            secs_symbols.append('lya_tc_secs_call')
        secs_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(secs_symbols),
            str(BUILD/'vmlinux')],text=True)
        secs_path = BASE/'tee-port/secs-native.asm'
        secs_path.write_text(secs_asm)
        assert re.search(r'bl\s+[^\n]*<__arm_smccc_smc>',secs_asm)
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',secs_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',secs_asm)
        bundle.update({'secs-tests.json':secs_tests,'secs-native.asm':secs_path})
        startup_tests = ROOT/'reports/kernel-ack-trustedcore-startup-tests.json'
        startup = json.loads(startup_tests.read_text())
        assert startup['status'] == 'composed_startup_cache_order_binding_and_page_lifetime_passed_host'
        assert startup['retained_and_unpublished_failures'] == 18
        for name,digest in startup['inputs'].items():
            assert sha(ROOT/name)==digest,name
        startup_names = ['lya_tc_startup_run','lya_tc_startup_describe','lya_tc_startup_alloc',
            'lya_tc_startup_free','lya_tc_startup_clean','lya_tc_startup_invalidate','lya_tc_startup_complete',
            'lya_tc_startup_native_run','lya_tc_startup_worker','lya_tc_cfc_bind_bootstrap']
        startup_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(n for n in startup_names if n in symbols),str(BUILD/'vmlinux')],text=True)
        startup_path = BASE/'tee-port/startup-native.asm'
        startup_path.write_text(startup_asm)
        assert '<dcache_clean_poc>' in startup_asm and '<dcache_inval_poc>' in startup_asm
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',startup_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',startup_asm)
        native_source = ROOT/'device/huawei/lya/ack/tee/lya-trustedcore-startup-native.c'
        assert '__pa_symbol(__cfc_area_start)' in native_source.read_text()
        assert '__pa_symbol(__cfc_rules_start)' in native_source.read_text()
        assert 'virt_to_phys(page)' in native_source.read_text()
        bundle.update({'startup-tests.json':startup_tests,'startup-native.asm':startup_path})
        crypto_tests = ROOT/'reports/kernel-ack-trustedcore-crypto-tests.json'
        crypto = json.loads(crypto_tests.read_text())
        assert crypto['status'] == 'session_crypto_wire_and_padding_match_original_host'
        assert crypto['original_cases'] == 2048 and crypto['nist_cases'] == 2
        for name,digest in crypto['inputs'].items():
            assert sha(ROOT/name)==digest,name
        for setting in ['CONFIG_CRYPTO_AES=y','CONFIG_CRYPTO_CBC=y','CONFIG_CRYPTO_SKCIPHER=y']:
            assert setting in settings,setting
        crypto_names = ['lya_tc_crypto_session','lya_tc_crypto_pad','lya_tc_crypto_cbc',
                        'lya_tc_crypto_random','lya_tc_crypto_native_init']
        assert set(crypto_names) <= symbols.keys()
        crypto_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(crypto_names),str(BUILD/'vmlinux')],text=True)
        crypto_path = BASE/'tee-port/crypto-native.asm'
        crypto_path.write_text(crypto_asm)
        assert '<crypto_alloc_sync_skcipher>' in crypto_asm
        assert '<wait_for_random_bytes>' in crypto_asm
        assert '<crypto_skcipher_encrypt>' in crypto_asm and '<crypto_skcipher_decrypt>' in crypto_asm
        assert '<kfree_sensitive>' in crypto_asm
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',crypto_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',crypto_asm)
        bundle.update({'crypto-tests.json':crypto_tests,'crypto-native.asm':crypto_path})
        session_tests = ROOT/'reports/kernel-ack-trustedcore-session-tests.json'
        session = json.loads(session_tests.read_text())
        assert session['status'] == 'session_params_match_original_open_and_response_validation_host'
        assert session['original_open_cases'] == 64 and session['response_bit_cases'] == 672
        for name,digest in session['inputs'].items():
            assert sha(ROOT/name)==digest,name
        session_names = ['lya_tc_session_get_request','lya_tc_session_get_response',
                         'lya_tc_session_open_params','lya_tc_session_clear']
        session_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(session_names),str(BUILD/'vmlinux')],text=True)
        session_path = BASE/'tee-port/session-native.asm'
        session_path.write_text(session_asm)
        assert '<lya_tc_crypto_session>' in session_asm
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',session_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',session_asm)
        bundle.update({'session-tests.json':session_tests,'session-native.asm':session_path})
        mailbox_tests = ROOT/'reports/kernel-ack-trustedcore-mailbox-tests.json'
        mailbox = json.loads(mailbox_tests.read_text())
        assert mailbox['status'] == 'mailbox_registration_matches_original_and_lifetime_properties_passed_host'
        assert mailbox['original_registrations'] == 16 and mailbox['mixed_operations'] == 4096
        assert mailbox['exhaustion_pages'] == 1024
        for name,digest in mailbox['inputs'].items():
            assert sha(ROOT/name)==digest,name
        mailbox_names = ['lya_tc_mailbox_prepare','lya_tc_mailbox_alloc','lya_tc_mailbox_free',
                         'lya_tc_mailbox_native_prepare','lya_tc_mailbox_native_discard']
        mailbox_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(mailbox_names),str(BUILD/'vmlinux')],text=True)
        mailbox_path = BASE/'tee-port/mailbox-native.asm'
        mailbox_path.write_text(mailbox_asm)
        assert '<get_free_pages_noprof>' in mailbox_asm and '<free_pages>' in mailbox_asm
        assert '<get_zeroed_page_noprof>' in mailbox_asm
        assert re.search(r'mov\s+w1, #0xa[^\n]*\n[^\n]*bl[^\n]*<get_free_pages_noprof>',mailbox_asm)
        assert '<lya_tc_mailbox_releasable>' in mailbox_asm
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',mailbox_asm)
        bundle.update({'mailbox-tests.json':mailbox_tests,'mailbox-native.asm':mailbox_path})
        dispatch_tests = ROOT/'reports/kernel-ack-trustedcore-dispatch-tests.json'
        dispatch = json.loads(dispatch_tests.read_text())
        assert dispatch['status'] == 'composed_ring_smc_secs_dispatch_paths_passed_host'
        assert dispatch['complete_paths'] == 12 and dispatch['fault_paths'] == 18
        for name,digest in dispatch['inputs'].items():
            assert sha(ROOT/name)==digest,name
        dispatch_names = ['lya_tc_dispatch_init','lya_tc_dispatch_start','lya_tc_dispatch_resume',
                          'lya_tc_dispatch_run','lya_tc_dispatch_enqueue','lya_tc_dispatch_read',
                          'lya_tc_dispatch_poison','lya_tc_ring_release_terminal']
        dispatch_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(n for n in dispatch_names if n in symbols),str(BUILD/'vmlinux')],text=True)
        dispatch_path = BASE/'tee-port/dispatch-native.asm'
        dispatch_path.write_text(dispatch_asm)
        for callee in ['lya_tc_secs_get','lya_tc_secs_put','lya_tc_smc_send',
                       'lya_tc_ring_enqueue','lya_tc_ring_reuse','lya_tc_ring_copy_out','lya_tc_ring_release_terminal']:
            assert '<'+callee+'>' in dispatch_asm,callee
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',dispatch_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',dispatch_asm)
        bundle.update({'dispatch-tests.json':dispatch_tests,'dispatch-native.asm':dispatch_path})
        notify_tests = ROOT/'reports/kernel-ack-trustedcore-notify-tests.json'
        notify = json.loads(notify_tests.read_text())
        assert notify['status'] == 'notification_registration_and_entry_ownership_match_original_host'
        assert notify['original_events'] == 280 and notify['original_registrations'] == 16
        assert notify['reference_irq']['intid'] == 376 and notify['reference_irq']['flags'] == 4
        for name,digest in notify['inputs'].items():
            assert sha(ROOT/name)==digest,name
        notify_names = ['lya_tc_notify_prepare','lya_tc_notify_take','lya_tc_notify_take_missed',
                        'lya_tc_notify_handled','lya_tc_notify_handled_missed']
        notify_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(notify_names),str(BUILD/'vmlinux')],text=True)
        notify_path = BASE/'tee-port/notify-native.asm'
        notify_path.write_text(notify_asm)
        assert 'dmb' in notify_asm
        assert 'ldxr' in notify_asm or 'ldaxr' in notify_asm
        assert 'stxr' in notify_asm or 'stlxr' in notify_asm
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',notify_asm)
        bundle.update({'notify-tests.json':notify_tests,'notify-native.asm':notify_path})
        wait_tests = ROOT/'reports/kernel-ack-trustedcore-wait-tests.json'
        wait = json.loads(wait_tests.read_text())
        assert wait['status'] == 'native_wait_registry_wakes_and_lifetimes_passed_host'
        assert wait['original_wake_cases'] == 59 and wait['concurrent_roundtrips'] == 512
        assert wait['poison_sleepers'] == 8
        for name,digest in wait['inputs'].items():
            assert sha(ROOT/name)==digest,name
        wait_names = ['lya_tc_wait_init','lya_tc_wait_attach','lya_tc_wait_detach','lya_tc_wait',
                      'lya_tc_wait_wake','lya_tc_wait_broadcast','lya_tc_wait_poison']
        wait_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(wait_names),str(BUILD/'vmlinux')],text=True)
        wait_path = BASE/'tee-port/wait-native.asm'
        wait_path.write_text(wait_asm)
        for callee in ['prepare_to_wait_event','finish_wait','schedule_timeout','__wake_up']:
            assert '<'+callee+'>' in wait_asm,callee
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',wait_asm)
        bundle.update({'wait-tests.json':wait_tests,'wait-native.asm':wait_path})
        worker_tests = ROOT/'reports/kernel-ack-trustedcore-notify-worker-tests.json'
        worker = json.loads(worker_tests.read_text())
        assert worker['status'] == 'native_notification_irq_worker_and_routing_passed_host'
        assert worker['arm_guards'] == 8 and worker['fault_paths'] == 6
        assert worker['bounded_events'] == 141
        for name,digest in worker['inputs'].items():
            assert sha(ROOT/name)==digest,name
        worker_names = ['lya_tc_notify_worker_init','lya_tc_notify_drain','lya_tc_notify_process',
                        'lya_tc_notify_route','lya_tc_notify_worker_fault','lya_tc_notify_irq_init',
                        'lya_tc_notify_irq_arm','lya_tc_notify_irq_work','lya_tc_notify_irq_handler']
        worker_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(n for n in worker_names if n in symbols),str(BUILD/'vmlinux')],text=True)
        worker_path = BASE/'tee-port/notify-worker-native.asm'
        worker_path.write_text(worker_asm)
        for callee in ['kthread_create_worker_on_cpu','kthread_queue_work','request_threaded_irq',
                       'enable_irq','disable_irq_nosync','lya_tc_wait_wake','lya_tc_wait_broadcast',
                       'lya_tc_wait_poison','lya_tc_notify_take','lya_tc_notify_handled']:
            assert '<'+callee+'>' in worker_asm,callee
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',worker_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',worker_asm)
        bundle.update({'notify-worker-tests.json':worker_tests,'notify-worker-native.asm':worker_path})
        shadow_tests = ROOT/'reports/kernel-ack-trustedcore-shadow-start-tests.json'
        shadow = json.loads(shadow_tests.read_text())
        assert shadow['status'] == 'raw_shadow_start_and_preemption_frames_match_vendor_fragments_host'
        assert shadow['original_cases'] == 96 and shadow['fault_paths'] == 4
        for name,digest in shadow['inputs'].items():
            assert sha(ROOT/name)==digest,name
        assert '<lya_tc_smc_shadow_start>' in smc_asm
        bundle['shadow-start-tests.json'] = shadow_tests
        lifecycle_tests = ROOT/'reports/kernel-ack-trustedcore-shadow-tests.json'
        lifecycle = json.loads(lifecycle_tests.read_text())
        assert lifecycle['status'] == 'shadow_lifecycle_power_idle_agents_and_native_jobs_passed_host'
        assert lifecycle['lifecycle_paths'] == 7 and lifecycle['fault_paths'] == 9
        assert lifecycle['native_jobs'] == 3 and lifecycle['fiq_calls'] == 3 and lifecycle['queue_guards'] == 5
        for name,digest in lifecycle['inputs'].items():
            assert sha(ROOT/name)==digest,name
        lifecycle_names = ['lya_tc_shadow_init','lya_tc_shadow_step','lya_tc_shadow_put',
                           'lya_tc_shadow_finish','lya_tc_shadow_poison','lya_tc_shadow_service_init',
                           'lya_tc_shadow_queue','lya_tc_shadow_run_fiq','lya_tc_shadow_exit','lya_tc_shadow_thread']
        lifecycle_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(n for n in lifecycle_names if n in symbols),str(BUILD/'vmlinux')],text=True)
        lifecycle_path = BASE/'tee-port/shadow-native.asm'
        lifecycle_path.write_text(lifecycle_asm)
        for callee in ['lya_tc_smc_shadow_start','lya_tc_smc_send','lya_tc_secs_get','lya_tc_secs_put',
                       'lya_tc_wait','lya_tc_wait_attach','lya_tc_wait_detach','lya_tc_ring_copy_shadow_agent',
                       'lya_tc_ring_enqueue','kthread_create_on_node','kthread_bind','kthread_stop','wake_up_process']:
            assert '<'+callee+'>' in lifecycle_asm,callee
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',lifecycle_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',lifecycle_asm)
        bundle.update({'shadow-tests.json':lifecycle_tests,'shadow-native.asm':lifecycle_path})
        agent_tests = ROOT/'reports/kernel-ack-trustedcore-agent-tests.json'
        agent = json.loads(agent_tests.read_text())
        assert agent['status'] == 'agent_registration_wire_and_native_request_response_lifetimes_passed_host'
        assert agent['wire_cases'] == 32 and agent['sequential_requests'] == 64
        assert agent['concurrent_requests'] == 64 and agent['callers'] == 8
        assert agent['rollback_cases'] == 2 and agent['fault_cases'] == 3
        for name,digest in agent['inputs'].items():
            assert sha(ROOT/name)==digest,name
        agent_names = ['lya_tc_agents_init','lya_tc_agents_poison','lya_tc_agent_register',
                       'lya_tc_agent_process','lya_tc_agent_process_one','lya_tc_agent_wait',
                       'lya_tc_agent_respond','lya_tc_agent_unregister','lya_tc_agent_submit',
                       'lya_tc_agent_descriptor']
        agent_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(n for n in agent_names if n in symbols),str(BUILD/'vmlinux')],text=True)
        agent_path = BASE/'tee-port/agent-native.asm'
        agent_path.write_text(agent_asm)
        for callee in ['lya_tc_mailbox_alloc','lya_tc_mailbox_submit','lya_tc_mailbox_complete',
                       'lya_tc_mailbox_free','prepare_to_wait_event','schedule_timeout','__wake_up']:
            assert '<'+callee+'>' in agent_asm,callee
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',agent_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',agent_asm)
        bundle.update({'agent-tests.json':agent_tests,'agent-native.asm':agent_path})
        auth_tests = ROOT/'reports/kernel-ack-trustedcore-command-auth-tests.json'
        auth = json.loads(auth_tests.read_text())
        assert auth['status'] == 'session_token_counters_and_command_checksums_match_vendor_helpers_host'
        assert auth['wire_cases'] == 1024 and auth['counter_cases'] == 3814
        assert auth['corruptions'] == 12936 and auth['guards'] == 9
        assert auth['ring_cases'] == 38 and auth['pending_resumes'] == 38
        for name,digest in auth['inputs'].items():
            assert sha(ROOT/name)==digest,name
        auth_names = ['lya_tc_auth_timestamp','lya_tc_auth_checksum','lya_tc_auth_verify',
                      'lya_tc_auth_sync','lya_tc_auth_match','lya_tc_auth_counter']
        auth_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(n for n in auth_names if n in symbols),str(BUILD/'vmlinux')],text=True)
        auth_path = BASE/'tee-port/auth-native.asm'
        auth_path.write_text(auth_asm)
        assert '<crc32_le>' in auth_asm
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',auth_asm)
        bundle.update({'auth-tests.json':auth_tests,'auth-native.asm':auth_path})
        token_tests = ROOT/'reports/kernel-ack-trustedcore-token-tests.json'
        token = json.loads(token_tests.read_text())
        assert token['status'] == 'owned_session_token_transfers_match_vendor_and_pending_lifetime_host'
        assert token['transfers'] == 288 and token['pending_resumes'] == 96
        assert token['guards'] == 13 and token['faults'] == 4
        for name,digest in token['inputs'].items():
            assert sha(ROOT/name)==digest,name
        token_names = ['lya_tc_token_init','lya_tc_token_prepare','lya_tc_token_publish',
                       'lya_tc_token_abort','lya_tc_token_receive','lya_tc_token_resume','lya_tc_token_view']
        token_asm = subprocess.check_output([str(compiler),'-d','--no-show-raw-insn',
            '--disassemble-symbols='+','.join(n for n in token_names if n in symbols),str(BUILD/'vmlinux')],text=True)
        token_path = BASE/'tee-port/token-native.asm'
        token_path.write_text(token_asm)
        for callee in ['lya_tc_auth_verify','lya_tc_auth_sync','mutex_lock','mutex_unlock']:
            assert '<'+callee+'>' in token_asm,callee
        assert re.search(r'brk\s+#0x82[0-9a-f]{2}',token_asm)
        assert re.search(r'str\s+x30,\s*\[x18\],\s*#0x8',token_asm)
        bundle.update({'token-tests.json':token_tests,'token-native.asm':token_path})
        protocol_inputs = [token_tests,token_path,auth_tests,auth_path,source/'include/linux/crc32.h',agent_tests,agent_path,source/'include/linux/mutex.h',lifecycle_tests,lifecycle_path,shadow_tests,protocol_tests,protocol_asm,ring_tests,smc_tests,smc_path,secs_tests,secs_path,
                           worker_tests,worker_path,source/'include/linux/kthread.h',source/'include/linux/interrupt.h',
                           wait_tests,wait_path,source/'include/linux/wait.h',notify_tests,notify_path,dispatch_tests,dispatch_path,mailbox_tests,mailbox_path,source/'include/linux/gfp.h',session_tests,session_path,crypto_tests,crypto_path,source/'include/crypto/skcipher.h',
                           startup_tests,startup_path,native_source,source/'arch/arm64/include/asm/cacheflush.h',
                           source/'include/linux/arm-smccc.h',source/'arch/arm64/kernel/smccc-call.S']
    fingerprint = hashlib.sha256(json.dumps({n:sha(p) for n,p in bundle.items()},sort_keys=True).encode()).hexdigest()
    archive = ROOT / 'artifacts' / (('kernel-ack-bootstrap-compile-' if bootstrap else ('kernel-ack-cfc-board-' if board else 'kernel-ack-cfc-compile-'))+sha(BUILD / 'Image')[:12]+'-'+fingerprint[:12])
    archive.mkdir(parents=True, exist_ok=True)
    archived = {}
    for name,path in bundle.items():
        target = archive / name
        if not target.exists():
            shutil.copyfile(path,target)
        assert sha(target) == sha(path), 'Existing archive differs: '+name
        archived[name] = dict(path=str(target.relative_to(ROOT)),sha256=sha(target))
    inputs = [Path(__file__),manifest_path,log,tests,power_tests,config_path,prior_dt,
              ROOT/'scripts/prepare_ack_ufs_native_test.py',ROOT/'scripts/ack_geometry.py',asm_path,begin_asm,*protocol_inputs]
    report = dict(status=('trustedcore_bootstrap_and_sequence_linked_not_device_activated' if bootstrap else ('cfc_board_clock_resources_built_not_device_tested' if board else 'cfc_driver_linked_in_ack_hardened_compile_profile_not_device_activated')),
                  target='//devices/huawei/lya/tee:'+target_name, ack_commit=manifest['ack_commit'],
                  compiled_configuration_verified=True, callback_cfi_traps_present=True,
                  cfc_voltage_api_linked=True,cfc_power_host_regressions_verified=True,
                  bootstrap_protocol_linked=bootstrap,ring_protocol_linked=bootstrap,smc_backend_linked=bootstrap,secs_power_owner_linked=bootstrap,startup_coordinator_linked=bootstrap,session_crypto_linked=bootstrap,session_params_linked=bootstrap,mailbox_owner_linked=bootstrap,command_dispatch_linked=bootstrap,notification_wire_linked=bootstrap,notification_waiters_linked=bootstrap,notification_irq_worker_linked=bootstrap,raw_shadow_start_linked=bootstrap,shadow_lifecycle_linked=bootstrap,agent_service_linked=bootstrap,token_command_auth_linked=bootstrap,session_token_owner_linked=bootstrap,bootstrap_firmware_calls_made=False,
                  shadow_call_stack_prologue_and_epilogue_present=True,
                  device_tree_matches_prior_android_candidate=not board,cfc_device_tree_node_present=board,
                  prior_board_preserved_except_explicit_cfc_additions=True,
                  cfc_linker_regions={k:hex(v) for k,v in regions.items()},
                  protected_functions=sorted(protected_functions),
                  protected_code_bytes=regions['__cfc_area_stop']-regions['__cfc_area_start'],
                  actual_function_span_bytes=regions['__cfc_code_end']-regions['__cfc_area_start'],
                  elf_cfc_text_executable_not_writable=True,
                  markers_and_rules_linked=False, physical_firmware_registration_verified=False,
                  artifacts=archived,
                  inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                  existing_diagnostic_section_warnings=warnings,
                  hardware_tested=False, flash_image_produced=False,
                  limits=[('This board profile prepares clock resources but does not start trace or register with firmware.' if board else 'The provider is linked but cannot probe because this profile deliberately adds no CFC board node.'),
                          'Clock provider/voltage votes and hardware timeout budgets are not verified on ACK.',
                          'Provider uses boot-lifetime clock holds; hot removal, multicore and runtime PM are unimplemented.',
                          'Protected linker regions exist, but the marker/rules intervals are empty and the provider rejects empty or caller-selected audit intervals.',
                          'Actual client markers/graph, registered rules-page seqlock binding, physical firmware registration and full TrustedCore sessions remain missing.',
                          'No new phone boot, TEE interoperability, Keymaster, Android UI or goal-completion proof.'])
    (ROOT / ('reports/kernel-ack-trustedcore-bootstrap-build.json' if bootstrap else ('reports/kernel-ack-trustedcore-cfc-board-build.json' if board else 'reports/kernel-ack-trustedcore-cfc-kernel-build.json'))).write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_CFC_KERNEL_LINK_AND_HARDENING_PASS', 'BOOTSTRAP_COMPILE_ONLY_NO_FIRMWARE_CALL' if bootstrap else ('EXPLICIT_BOARD_NOT_DEVICE_TESTED' if board else 'DT_UNCHANGED_NOT_ACTIVATED'))


if __name__ == '__main__':
    main()
