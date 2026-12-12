#!/usr/bin/env python3
"""Package the exact verified syscall-first USB2 trial; never contacts a device."""
from lya_local import NATIVE_SERIAL
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import sys

# WORK review copies resolve imports from the repository scripts directory.
if Path(__file__).resolve().parent.name != "scripts":
    sys.path.insert(0, str(next(p for p in Path(__file__).resolve().parents
                              if (p/"scripts/ack_geometry.py").exists())/"scripts"))

from elftools.elf.elffile import ELFFile

from ack_geometry import target_build, target_report, target_work
from ack_usb2_validation import (verify_host_reports, check_board,
                                 check_driver_tests, check_reference)
from prepare_ack_usb_observe_test import REPORT_STATUSES, package_stock, source_hashes_match
from sync_ack_build import ROOT, WORK, git
from verify_ack_early import require, sha

TARGET = 'lya_usb2_startup'
DEFAULT_INPUTS = WORK/'usb2-startup-boot/verification-inputs.json'
FAULT_TARGET = 'lya_usb2_fault'
MM_TARGET = 'lya_usb2_mm_trace'
MM_ORDER_TARGET = 'lya_usb2_mm_order'
NO_CNP_TARGET = 'lya_usb2_no_cnp'
NO_LSE_TARGET = 'lya_usb2_no_lse'
REBIND_TARGET = 'lya_usb2_rebind'
REBIND_SOURCE_BLOCKS = (
    '#include "rebind.h"\n\n',
    '                RebindState rebind;\n',
    '                    int binding = supervise_binding(child, udc, &rebind);\n'
    '                    if (binding == -2) idle("unknown UDC ownership; leaving controller untouched");\n'
    '                    if (binding < 0) break;\n',
)
TARGETS = (TARGET, FAULT_TARGET, MM_TARGET, MM_ORDER_TARGET, NO_CNP_TARGET, NO_LSE_TARGET, REBIND_TARGET)
LSE_OPTIONS = ('CONFIG_ARM64_USE_LSE_ATOMICS','CONFIG_ARM64_LSE_ATOMICS')
FAULT_SOURCE = 'arch/arm64/mm/fault.c'
FAULT_PATCH = 'patches/kernel-ack/0018-lya-fatal-el0-fault-diagnostics.patch'
FAULT_CMDLINE_SUFFIX = ' sysctl.debug.exception-trace=1'
MM_PATCH = 'patches/kernel-ack/0019-lya-bounded-first-fork-mm-isolation-trace.patch'
MM_FILES = {
    'include/linux/lya-mm-isolation.h',
    'arch/arm64/mm/lya-mm-isolation.c',
    'arch/arm64/mm/Makefile',
    'arch/arm64/mm/context.c',
    'arch/arm64/mm/fault.c',
    'kernel/fork.c', 'mm/mmap.c', 'mm/memory.c',
}
MM_CORE = 'arch/arm64/mm/lya-mm-isolation.c'
MM_HEADER = 'include/linux/lya-mm-isolation.h'
MM_CONTEXT = 'arch/arm64/mm/context.c'
MM_ORDER_PATCH = 'patches/kernel-ack/0020-lya-legacy-mm-switch-order.patch'
HISTORICAL_CONTEXT_SHA256 = '79450eb933f434c4fe851195a527c2ff973ce7566ab1e88dc60a5294773f817a'
MM_ORDER_BLOCK = (
    '\t/* LYA_MM_ORDER_BARRIER_BEGIN: match the measured working switch order. */\n'
    '\tif (IS_ENABLED(CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE))\n'
    '\t\tisb();\n'
    '\t/* LYA_MM_ORDER_BARRIER_END */\n'
)
MM_ORDER_ENABLED = ['TTBR0','ISB','TTBR1','ISB','TTBR0','ISB']
MM_ORDER_DISABLED = ['TTBR0','TTBR1','TTBR0','ISB']
MM_FAULT_ADDITIONS = (
    '#include <linux/lya-mm-isolation.h>\n',
    '\t/* No mmap/PTL lock is retained; the bounded trace prints only once. */\n'
    '\tlya_mm_iso_dump();\n\n',
)
MM_SYSTEM_CHECKS = [
    'real_pid1_clone_observed','target_stack_page_traced','fork_parent_write_protected',
    'fork_child_write_protected','fork_flush_recorded','both_context_switch_roles_recorded',
    'cow_fault_and_install_recorded','private_stack_pfns_distinct','private_stack_words_isolated',
    'dump_once_and_bounds_verified','high_physical_address_observed',
    'parent_reuse_observed_after_child_copy','child_copy_stages_ordered',
    'actual_ttbr_readbacks_match_expected','fixture_canary_check_completed',
    'fixture_no_error','expected_fatal_helper','expected_pid1_sigsegv_panic',
    'no_recursive_kernel_fault','nx_permission_fault_exact','legacy_cpu_state_exact',
    'parent_child_ttbr1_asids_distinct','context_roots_match_live_mms',
    'live_ptes_match_recorded_install','clean_qemu_completion',
    'context_id_matches_ttbr1_asid',
]
HISTORICAL_FAULT_SHA256 = 'a3229fc52f0ad7f38edca604676d4b19143004246bf7c51cf3770edf045a124b'



def check_series_delta(series, inputs, *, target):
    if target == REBIND_TARGET:
        return check_rebind_series_delta(series, inputs)
    if target == NO_LSE_TARGET:
        return check_no_lse_series_delta(series, inputs)
    if target == NO_CNP_TARGET:
        return check_no_cnp_series_delta(series, inputs)
    if target == MM_ORDER_TARGET:
        return check_mm_order_series_delta(series, inputs)
    if target == MM_TARGET:
        return check_mm_series_delta(series, inputs)
    previous_inputs = json.loads((WORK/'usb2-boot/verification-inputs.json').read_text())
    previous_files = previous_inputs['expected_files']
    require(len(previous_files) == 65, 'USB2 baseline coverage differs')
    require(series['expected_files'] == inputs['expected_files'],
            'Reviewed kernel source series differs')
    if target == TARGET:
        require(len(series['patches']) == 17 and len(series['expected_files']) == 65 and
                series['expected_files'] == previous_files,
                'Previously tested hardware kernel sources changed')
        return None
    require(target == FAULT_TARGET and len(series['patches']) == 18 and
            len(series['expected_files']) == 66 and
            set(series['expected_files']) == set(previous_files)|{FAULT_SOURCE} and
            all(series['expected_files'][name] == digest for name,digest in previous_files.items()),
            'Fault profile must add only fault.c to all 65 unchanged sources')
    startup_inputs = json.loads(DEFAULT_INPUTS.read_text())
    baseline_path = WORK/'usb2-startup-boot/sources-at-test/patches/kernel-ack/series.json'
    require(sha(baseline_path) == startup_inputs['series_sha256'],
            'Historical startup series snapshot differs')
    baseline = json.loads(baseline_path.read_text())
    require(len(baseline['patches']) == 17 and baseline['expected_files'] == previous_files and
            series['patches'][:17] == baseline['patches'] and
            series['copies'] == baseline['copies'] and
            series['generated_files'] == baseline['generated_files'] and
            inputs['runtime'] == startup_inputs['runtime'],
            'Fault profile changes earlier patches, copied sources or runtime')
    patch = series['patches'][17]
    require(patch['path'] == FAULT_PATCH and sha(ROOT/FAULT_PATCH) == patch['sha256'],
            'Fault profile requires the explicit reviewed patch18')
    text = (ROOT/FAULT_PATCH).read_text()
    require(re.findall(r'^--- a/(\S+)$',text,re.M) == [FAULT_SOURCE] and
            re.findall(r'^\+\+\+ b/(\S+)$',text,re.M) == [FAULT_SOURCE] and
            re.findall(r'^diff --git a/(\S+) b/(\S+)$',text,re.M) in
            ([],[(FAULT_SOURCE,FAULT_SOURCE)]),
            'Patch18 changes files beyond the fatal-fault observer')
    require('LYA FATAL EL0 %s' in text and 'lya_diag_fatal_el0' in text,
            'Patch18 lacks the fatal PID1 observer')
    return {'patch':patch, 'source':FAULT_SOURCE,
            'source_sha256':series['expected_files'][FAULT_SOURCE],
            'baseline_series':str(baseline_path.relative_to(ROOT)),
            'baseline_series_sha256':sha(baseline_path),
            'previous_kernel_files_unchanged':65, 'runtime_unchanged':True}


def check_fault_proof(raw, inputs, diagnostics):
    identity = inputs['fault_diagnostics']
    path = WORK/'usb2-fault/host-tests/report.json'
    require(identity['report'] == str(path.relative_to(ROOT)) and
            sha(path) == identity['report_sha256'], 'Fault-observer proof differs from frozen inputs')
    proof = json.loads(path.read_text())
    require(proof['status'] == 'passed_actual_helper_mock_and_terminal_hook_validation' and
            proof['source'] == 'work/kernel-ack-6.18/lya-kernel/'+FAULT_SOURCE and
            proof['patch'] == FAULT_PATCH and
            proof['source_sha256'] == diagnostics['source_sha256'] and
            proof['patch_sha256'] == diagnostics['patch']['sha256'] and
            proof['base_source_sha256'] == sha(WORK/'common'/FAULT_SOURCE),
            'Fault-observer proof does not cover the exact compiled source/patch')
    test_script = (ROOT/proof['test_script']).resolve()
    require(test_script.is_relative_to(ROOT) and sha(test_script) == proof['test_script_sha256'],
            'Fault-observer test implementation differs')
    baseline = json.loads((ROOT/diagnostics['baseline_series']).read_text())
    require(proof['cases'] == 22 and proof['guard_cases'] == 14 and
            proof['mock_assertions'] >= 625 and proof['mock_sanitizers'] == ['address','undefined'] and
            proof['prior17_patches'] == baseline['patches'] and
            proof['fuzz_free_patch_application_matches_source'] and
            proof['checkpatch_errors'] == 0 and proof['checkpatch_warnings'] == 0,
            'Fatal observer coverage/scope validation incomplete')
    runs = proof['runs']
    require(len(runs) == 2 and [run['config_enabled'] for run in runs] == [False,True] and
            [run['cases'] for run in runs] == [11,11] and
            [run['guard_cases'] for run in runs] == [11,3],
            'Both disabled and enabled observer guards must be tested')
    for run in runs:
        require(sha(ROOT/run['log']) == run['log_sha256'], 'Fault-observer test output changed')
    for flag in ['vma_locking_checked','no_user_memory_reads','no_input_mutation',
                 'only_terminal_hooks','prior17_patch_scope_verified']:
        require(proof.get(flag) is True, 'Missing fatal-only observer proof: '+flag)
    for marker in [b'LYA FATAL EL0 %s',b'LYA FAR %016lx',b'LYA ESR %016lx',
                   b'LYA PC  %016llx',b'LYA LR  %016llx',b'LYA SP  %016llx',
                   b'LYA SCTLR %016llx',b'LYA TCR   %016llx',b'LYA TTBR0 %016llx',
                   b'LYA PTE FAR',b'LYA PTE PC']:
        require(marker in raw, 'Fatal observer absent from compiled Image: '+marker.decode())
    return {**diagnostics, 'host_proof':identity, 'host_cases':proof['cases'],
            'mock_assertions':proof['mock_assertions'], 'guard_cases':proof['guard_cases'],
            'compiled_markers_verified':True}


def pinned_identity(identity, label):
    path = (ROOT/identity['report']).resolve()
    require(path.is_relative_to(ROOT.resolve()) and
            sha(path) == identity['report_sha256'], label+' proof identity differs')
    return path, json.loads(path.read_text())


def strip_mm_fault_additions(text):
    for addition in MM_FAULT_ADDITIONS:
        require(text.count(addition) == 1, 'MM fault bridge is missing or duplicated')
        text = text.replace(addition, '')
    return text


def check_mm_patch_scope(text):
    new_names = re.findall(r'^\+\+\+ b/(\S+)$', text, re.M)
    old_names = re.findall(r'^--- a/(\S+)$', text, re.M)
    require(len(new_names) == 8 and set(new_names) == MM_FILES and
            len(old_names) == 6 and set(old_names) == MM_FILES-{MM_CORE,MM_HEADER} and
            len(re.findall(r'^--- /dev/null$', text, re.M)) == 2 and
            not re.search(r'^\+\+\+ /dev/null$', text, re.M),
            'Patch19 changes files outside the eight-file observer scope')
    diff_names = re.findall(r'^diff --git a/(\S+) b/(\S+)$', text, re.M)
    require(not diff_names or (len(diff_names) == 8 and
            set(diff_names) == {(name,name) for name in MM_FILES}),
            'Unexpected patch19 git file headers')


def check_mm_series_delta(series, inputs):
    mm_inputs = inputs['mm_isolation']
    previous_path, previous = pinned_identity(mm_inputs['baseline_inputs'], 'Fault baseline')
    require(previous_path == (WORK/'usb2-fault-boot/verification-inputs.json').resolve() and
            previous['target'] == FAULT_TARGET, 'Wrong historical fault baseline')
    baseline_path = WORK/'usb2-fault-boot/sources-at-test/patches/kernel-ack/series.json'
    require(sha(baseline_path) == previous['series_sha256'], 'Historical fault series changed')
    baseline = json.loads(baseline_path.read_text())
    # Validate the old observer against its old source, never the new augmented fault.c.
    inherited = check_series_delta(baseline, previous, target=FAULT_TARGET)
    require(len(baseline['expected_files']) == 66 and
            set(baseline['expected_files']) & MM_FILES == {FAULT_SOURCE} and
            baseline['expected_files'][FAULT_SOURCE] == HISTORICAL_FAULT_SHA256,
            'Historical fault baseline source set differs')
    require(len(series['patches']) == 19 and len(series['expected_files']) == 73 and
            series['expected_files'] == inputs['expected_files'] and
            set(series['expected_files']) == set(baseline['expected_files']) | MM_FILES,
            'MM trace requires exactly eight scoped files and73 covered sources')
    require(series['patches'][:18] == baseline['patches'] and
            series['copies'] == baseline['copies'] and
            series['generated_files'] == baseline['generated_files'],
            'MM trace changed earlier patches, copies or generated inputs')
    for name,digest in baseline['expected_files'].items():
        if name not in MM_FILES:
            require(series['expected_files'][name] == digest,
                    'Unrelated kernel source changed: '+name)
    require(inputs['runtime'] == previous['runtime'] and
            inputs['fault_diagnostics'] == previous['fault_diagnostics'],
            'MM trace changed frozen startup runtime or inherited fatal proof')
    patch = series['patches'][18]
    require(patch['path'] == MM_PATCH and sha(ROOT/MM_PATCH) == patch['sha256'],
            'MM trace requires the reviewed explicit patch19')
    text = (ROOT/MM_PATCH).read_text()
    check_mm_patch_scope(text)
    old_source = WORK/'usb2-fault-boot/sources-at-test/patched-kernel'/FAULT_SOURCE
    require(sha(old_source) == HISTORICAL_FAULT_SHA256 and
            hashlib.sha256(strip_mm_fault_additions(
                (WORK/'lya-kernel'/FAULT_SOURCE).read_text()).encode()).hexdigest() ==
            HISTORICAL_FAULT_SHA256,
            'Augmented fault observer differs beyond exact include/dump bridge')
    return {'patch':patch, 'sources':{name:series['expected_files'][name]
                                    for name in sorted(MM_FILES)},
            'baseline_inputs':mm_inputs['baseline_inputs'],
            'baseline_series':str(baseline_path.relative_to(ROOT)),
            'baseline_series_sha256':sha(baseline_path),
            'historical_fatal_observer':inherited,
            'new_fault_only_adds_dump_bridge':True,
            'previous_other_kernel_files_unchanged':65,
            'runtime_unchanged':True}


def check_mm_host_proof(identity, expected_sources):
    path, proof = pinned_identity(identity, 'MM host')
    require(proof.get('status') == 'passed_actual_core_mock' and
            proof.get('source') == MM_CORE and
            proof.get('source_sha256') == expected_sources[MM_CORE] and
            proof.get('header_sha256') == expected_sources[MM_HEADER],
            'MM host proof does not cover compiled core/header')
    require(proof.get('explicit_assertions',0) >= 89 and
            proof.get('sanitizers') == ['address','undefined'] and
            {'-O1','-Wall','-Wextra','-Werror'} <= set(proof.get('compiler_flags',[])),
            'MM sanitized host coverage incomplete')
    for flag in ['no_device_or_kernel_execution','source_forbidden_mutation_check',
                 'disabled_config_stubs_compile_and_run',
                 'fork_and_makefile_base_equivalence_after_removing_hooks',
                 'patch_application_matches_all8_sources',
                 'all_original_statements_preserved_by_insert_only_patch',
                 'prior18_patches_and_other_sources_unchanged']:
        require(proof.get(flag) is True, 'Missing MM host gate: '+flag)
    require(set(proof['integration_files']) == MM_FILES and
            all(expected_sources[name] == digest for name,digest in proof['integration_files'].items()),
            'MM host proof kernel hook hashes differ')
    require(set(proof['baseline_files']) == MM_FILES-{MM_CORE,MM_HEADER} and
            all((HISTORICAL_FAULT_SHA256 if name == FAULT_SOURCE else sha(WORK/'common'/name)) == digest
                for name,digest in proof['baseline_files'].items()),
            'MM host hook baseline differs')
    require(proof.get('patch') == MM_PATCH and
            proof.get('patch_sha256') == sha(ROOT/MM_PATCH),
            'MM host proof patch19 identity differs')
    require(proof.get('test_root') == identity['test_root'], 'MM host test root differs')
    test_root = (ROOT/identity['test_root']).resolve()
    require(test_root.is_relative_to(ROOT.resolve()) and len(proof['test_inputs']) >= 3,
            'Missing bounded host test sources')
    for name,digest in proof['test_inputs'].items():
        test = (test_root/name).resolve()
        require(test.is_relative_to(test_root) and sha(test) == digest,
                'MM host test source differs: '+name)
    return {'identity':identity, 'explicit_assertions':proof['explicit_assertions'],
            'exact_core_header_and_hooks':True}


def check_mm_system_proof(identity, expected_sources):
    path, proof = pinned_identity(identity, 'MM system')
    require(proof.get('status') == 'passed_mm_isolation_system_trace' and
            proof.get('scope') == 'isolated_virt_kernel_exact_eight_source_files' and
            proof.get('source_hashes') == expected_sources,
            'MM system test does not cover exact eight candidate source files')
    require(proof.get('physical_device_used') is False,
            'Isolated-system proof must not imply hardware execution')
    for key in ['Image','vmlinux','config']:
        item = proof['isolated_kernel'][key]
        file = (ROOT/item['path']).resolve()
        require(file.is_relative_to(ROOT.resolve()) and sha(file) == item['sha256'],
                'Isolated kernel input differs: '+key)
    fixture = proof['fixture']
    require(fixture.get('test_only') is True and fixture.get('physical_device_allowed') is False,
            'System fixture is not restricted to emulation')
    for key in ['ELF','CPIO','source']:
        item = fixture[key]
        file = (ROOT/item['path']).resolve()
        require(file.is_relative_to(ROOT.resolve()) and sha(file) == item['sha256'],
                'Isolated fixture differs: '+key)
    runner = proof['runner']
    source_hashes_match(runner['source_hashes'])
    require(runner['source_hashes'], 'System runner sources absent')
    for key in ['integration','build_log']:
        item = runner[key]
        file = (ROOT/item['path']).resolve()
        require(file.is_relative_to(ROOT.resolve()) and sha(file) == item['sha256'],
                'Isolated source/build provenance differs: '+key)
    integration = json.loads((ROOT/runner['integration']['path']).read_text())
    require(integration['prototype_inputs_sha256'] == expected_sources and
            'Build completed successfully' in (ROOT/runner['build_log']['path']).read_text(),
            'System build is not linked to the exact eight reviewed sources')
    manifest = fixture['manifest']
    require(sha(ROOT/manifest['path']) == manifest['sha256'], 'System fixture manifest changed')
    run = proof['run']
    require(run['cpu'] == 'cortex-a55' and run['memory_mib'] == 6144 and
            run.get('qemu_system_execution') is True and
            run.get('qemu_returncode') == 0 and run.get('termination') is None,
            'MM proof needs actual A55 high-PA QEMU system execution')
    log = ROOT/run['log']
    require(sha(log) == run['log_sha256'], 'System trace log changed')
    command = run['command']
    require(any('qemu-system-aarch64' in str(arg) for arg in command) and
            '-kernel' in command and '-cpu' in command and '-m' in command and
            command[command.index('-cpu')+1] == run['cpu'] and
            command[command.index('-m')+1] in ['6144','6G','6144M'],
            'Missing real high-PA QEMU system command')
    require('-initrd' in command and '-net' in command and
            command[command.index('-net')+1] == 'none' and '-machine' in command and
            command[command.index('-machine')+1] == 'virt,dtb-randomness=off' and
            '-smp' in command and command[command.index('-smp')+1] == '1' and
            Path(command[command.index('-kernel')+1]).resolve() ==
                (ROOT/proof['isolated_kernel']['Image']['path']).resolve() and
            Path(command[command.index('-initrd')+1]).resolve() ==
                (ROOT/fixture['CPIO']['path']).resolve(),
            'System command does not use the pinned isolated kernel/CPIO')
    for flag in MM_SYSTEM_CHECKS:
        require(proof['checks'].get(flag) is True, 'Missing MM system witness: '+flag)
    require(proof.get('decoded_records') and proof.get('live_snapshots'),
            'MM system proof lacks decoded actual trace values')
    records, live = proof['decoded_records'], proof['live_snapshots']
    require(1 <= len(records) <= 24 and
            len({r['slot'] for r in records}) == len(records) and
            len({r['sequence'] for r in records}) == len(records) and
            all(0 <= r['slot'] < 24 for r in records) and
            sum(r['slot'] >= 8 for r in records) <= 16,
            'Decoded system record bounds differ')
    fixture_manifest = json.loads((ROOT/manifest['path']).read_text())
    require(set(live) == {'parent','child'} and
            all(v['status'] == v['word_status'] == 0 and v['pgd_pa'] >= 1<<32
                for v in live.values()) and
            all(live[role]['words'] == [int(word,16) for word in fixture_manifest[role+'_words']]
                for role in ['parent','child']),
            'Live system snapshots do not match high-PA private fixture words')
    for role in [0,1]:
        after = [r for r in records if r['stage'] == 7 and r['role'] == role]
        require(len(after) == 1 and len(after[0]['values']) == 6,
                'Missing actual switch readback pair')
        values = after[0]['values']
        require(values[2:4] == values[4:6] and
                values[1] & 0xffff == (values[5] >> 48) & 0xffff,
                'Actual switch readback/context-ASID mismatch')
    require(all(value is True for value in proof['checks'].values()),
            'System report contains a failed check')
    log_text = log.read_text()
    for marker in ['LYA_ISO_FIXTURE CHILD PRIVATE WORDS WRITTEN',
                   'LYA_ISO_FIXTURE PARENT CANARIES INTACT REUSE COMPLETE NX NEXT',
                   'LYA ISO BEGIN ', 'LYA ISO LIVE parent', 'LYA ISO LIVE child',
                   'LYA ISO END', 'LYA FATAL EL0 page_fault',
                   'Attempted to kill init! exitcode=0x0000000b']:
        require(marker in log_text, 'Missing actual system log witness: '+marker)
    reanalysis = proof.get('saved_log_reanalysis')
    if reanalysis is not None:
        original = reanalysis['original_report']
        original_path = (ROOT/original['path']).resolve()
        require(original_path.is_relative_to(ROOT.resolve()) and
                sha(original_path) == original['sha256'] and
                reanalysis.get('no_new_guest_execution') is True,
                'Saved-log reanalysis does not preserve original evidence')
        previous = json.loads(original_path.read_text())
        require(previous['status'] == 'failed_mm_isolation_system_trace' and
                [name for name,value in previous['checks'].items() if value is not True] ==
                ['expected_fatal_helper'] and
                previous['run'] == proof['run'] and
                previous['isolated_kernel'] == proof['isolated_kernel'] and
                previous['fixture'] == proof['fixture'] and
                previous['source_hashes'] == expected_sources and
                previous['decoded_records'] == records and previous['live_snapshots'] == live,
                'Saved-log correction changes execution or underlying trace evidence')
    return {'identity':identity, 'scope':proof['scope'],
            'isolated_kernel':proof['isolated_kernel'],
            'candidate_sources_match':True, 'candidate_image_system_booted':False,
            'cpu':run['cpu'], 'memory_mib':run['memory_mib'],
            'checks':proof['checks']}


def check_mm_proofs(raw, inputs, diagnostics):
    inherited = check_fault_proof(raw, inputs, diagnostics['historical_fatal_observer'])
    host = check_mm_host_proof(inputs['mm_isolation']['host_proof'], diagnostics['sources'])
    system = check_mm_system_proof(inputs['mm_isolation']['system_proof'], diagnostics['sources'])
    for marker in [b'LYA ISO BEGIN sp=',b'LYA ISO internal_flags=',b'LYA ISO R%u seq=',
                   b'LYA ISO LIVE %s status=',b'LYA ISO STACK[-32]=',b'LYA ISO END']:
        require(marker in raw, 'MM observer absent from compiled Image: '+marker.decode())
    return {**diagnostics, 'inherited_fatal_observer':{
                **inherited,'validation_scope':'historical_helper_plus_exact_added_dump_bridge',
                'new_fault_source_sha256':diagnostics['sources'][FAULT_SOURCE]},
            'host_proof':host, 'system_proof':system,
            'compiled_markers_verified':True}


def strip_mm_order_additions(text):
    sequence = ('\tcpu_set_reserved_ttbr0_nosync();\n'+MM_ORDER_BLOCK+
                '\twrite_sysreg(ttbr1, ttbr1_el1);\n'+MM_ORDER_BLOCK+
                '\twrite_sysreg(ttbr0, ttbr0_el1);\n\tisb();\n')
    require(text.count(MM_ORDER_BLOCK) == 2 and text.count(sequence) == 1,
            'MM order requires exactly two guarded barriers at the reviewed locations')
    stripped = text.replace(MM_ORDER_BLOCK, '')
    require(hashlib.sha256(stripped.encode()).hexdigest() == HISTORICAL_CONTEXT_SHA256,
            'MM context differs beyond the two guarded barriers')
    return stripped


def check_mm_order_series_delta(series, inputs):
    identity = inputs['mm_order']['baseline_inputs']
    path, previous = pinned_identity(identity, 'MM trace baseline')
    require(path == (WORK/'usb2-mm-trace-boot/verification-inputs.json').resolve() and
            previous['target'] == MM_TARGET, 'Wrong historical MM trace baseline')
    baseline_path = WORK/'usb2-mm-trace-boot/sources-at-test/patches/kernel-ack/series.json'
    require(sha(baseline_path) == previous['series_sha256'], 'Historical series19 changed')
    baseline = json.loads(baseline_path.read_text())
    inherited = check_mm_series_delta(baseline, previous)
    require(len(series['patches']) == 20 and len(series['expected_files']) == 73 and
            series['expected_files'] == inputs['expected_files'] and
            set(series['expected_files']) == set(baseline['expected_files']) and
            series['patches'][:19] == baseline['patches'] and
            series['copies'] == baseline['copies'] and
            series['generated_files'] == baseline['generated_files'],
            'MM order changed series19 scope or copied/generated inputs')
    require(baseline['expected_files'][MM_CONTEXT] == HISTORICAL_CONTEXT_SHA256 and
            all(series['expected_files'][name] == digest for name,digest in
                baseline['expected_files'].items() if name != MM_CONTEXT),
            'MM order changed a source other than context.c')
    require(all(inputs[key] == previous[key] for key in
                ['runtime','fault_diagnostics','mm_isolation']),
            'MM order changed runtime or relabelled historical observer proofs')
    patch = series['patches'][19]
    require(patch['path'] == MM_ORDER_PATCH and sha(ROOT/MM_ORDER_PATCH) == patch['sha256'],
            'MM order requires explicit reviewed patch20')
    text = (ROOT/MM_ORDER_PATCH).read_text()
    require(re.findall(r'^--- a/(\S+)$',text,re.M) == [MM_CONTEXT] and
            re.findall(r'^\+\+\+ b/(\S+)$',text,re.M) == [MM_CONTEXT] and
            re.findall(r'^diff --git a/(\S+) b/(\S+)$',text,re.M) in
            ([],[(MM_CONTEXT,MM_CONTEXT)]), 'Patch20 changes files beyond context.c')
    source = WORK/'lya-kernel'/MM_CONTEXT
    require(sha(source) == series['expected_files'][MM_CONTEXT], 'MM order source differs')
    strip_mm_order_additions(source.read_text())
    return {'patch':patch, 'sources':{name:series['expected_files'][name]
                                    for name in sorted(MM_FILES)},
            'historical_mm_observer':inherited, 'baseline_inputs':identity,
            'context_stripback_sha256':HISTORICAL_CONTEXT_SHA256,
            'other_covered_sources_unchanged':72, 'other_observer_sources_unchanged':7,
            'cnp_logic_unchanged':True, 'runtime_unchanged':True}


def check_mm_order_context_proof(identity, diagnostics, pins):
    _, proof = pinned_identity(identity, 'MM context order')
    require(proof.get('status') == 'passed_actual_context_order_guards_and_compiled_sequence' and
            proof.get('scope') == 'actual_context_body_host_guards_and_exact_candidate_elf' and
            proof.get('context_source_sha256') == diagnostics['sources'][MM_CONTEXT] and
            proof.get('baseline_context_sha256') == HISTORICAL_CONTEXT_SHA256 and
            proof.get('patch') == diagnostics['patch'] and
            proof.get('other_observer_sources') == {name:digest for name,digest in
                diagnostics['sources'].items() if name != MM_CONTEXT} and
            proof.get('stripback_baseline_exact') is True and
            proof.get('no_device_actions') is True, 'Context order proof scope/source differs')
    source_hashes_match(proof['test_sources'])
    require(proof['test_sources'], 'Context order test sources absent')
    host = proof['host']
    require(host['cases'] == 12 and host['assertions'] >= 446 and
            host['sanitizers'] == ['address','undefined'] and
            host['guard_enabled_sequence'] == MM_ORDER_ENABLED and
            host['guard_disabled_sequence'] == MM_ORDER_DISABLED and
            host.get('cnp_and_asid_matrix_verified') is True,
            'Context order host guards or CnP/ASID coverage incomplete')
    item = proof['host_report']
    _, host_report = pinned_identity({'report':item['path'],'report_sha256':item['sha256']},
                                    'Context order sanitized run')
    require(host_report['status'] == 'passed_actual_context_order_host_guards_pending_compiled_sequence' and
            host_report['host'] == host and
            all(host_report[key] == proof[key] for key in ['context_source_sha256',
                'baseline_context_sha256','patch','other_observer_sources','stripback_baseline_exact']),
            'Final context proof differs from the preserved sanitized run')
    source_hashes_match(proof['host_log_files'])
    logs = {Path(name).name:digest for name,digest in proof['host_log_files'].items()}
    require(len(proof['host_log_files']) == 4 and set(logs) ==
            {f'guard{guard}-{kind}.log' for guard in [0,1] for kind in ['compile','run']} and
            [run['guard'] for run in host['runs']] == [0,1] and
            all(run['cases'] == 6 and all(logs[f'guard{run["guard"]}-{kind}.log'] ==
                run[kind+'_log_sha256'] for kind in ['compile','run']) for run in host['runs']),
            'Context order sanitized execution logs or both guard runs absent')
    compiled = proof['compiled']
    require(compiled.get('legacy_guard_enabled') is True and
            compiled.get('source_bound') is True and
            compiled['actual_sequence'] == MM_ORDER_ENABLED,
            'Actual candidate does not contain the reviewed switch order')
    for key in ['Image','vmlinux','config','disassembly']:
        item = compiled[key]
        file = (ROOT/item['path']).resolve()
        require(file.is_relative_to(ROOT.resolve()) and sha(file) == item['sha256'],
                'Context order compiled evidence changed: '+key)
        if key in pins:
            require(item['sha256'] == pins[key], 'Context order proof covers another candidate')
        if key == 'config':
            require(file.read_bytes() == (WORK/'bazel-bin/devices/huawei/lya'/
                    (MM_ORDER_TARGET+'_config/out_dir/.config')).read_bytes(),
                    'Context order proof uses another configuration')
    return {'identity':identity, 'scope':proof['scope'], 'host_cases':host['cases'],
            'host_assertions':host['assertions'], 'compiled_sequence':compiled['actual_sequence'],
            'candidate_image_system_booted':False}


def check_mm_order_proofs(raw, inputs, diagnostics):
    inherited = check_mm_proofs(raw, inputs, diagnostics['historical_mm_observer'])
    # Keep all historical hashes and their scope; the changed hook needs its own proofs.
    inherited['validation_scope'] = 'historical_series19_observer_and_seven_unchanged_sources'
    inherited['host_proof']['validation_scope'] = 'historical_series19_eight_source_files'
    inherited['system_proof']['candidate_sources_match'] = False
    inherited['system_proof']['historical_series19_sources_match'] = True
    context = check_mm_order_context_proof(inputs['mm_order']['context_proof'],
                                           diagnostics, inputs['build_outputs'])
    system = check_mm_system_proof(inputs['mm_order']['system_proof'], diagnostics['sources'])
    return {**diagnostics, 'historical_mm_observer':inherited,
            'inherited_fatal_observer':inherited['inherited_fatal_observer'],
            'context_order_proof':context, 'system_proof':system,
            'compiled_markers_verified':True}


def mm_order_baseline_artifact(inputs):
    _, baseline = pinned_identity(inputs['mm_order']['baseline_preparation'], 'MM trace artifact')
    _, previous = pinned_identity(inputs['mm_order']['baseline_inputs'], 'MM trace baseline')
    require(baseline['target'] == MM_TARGET and
            baseline['status'] == 'host_verified_bounded_mm_trace_usb2_candidate_prepared' and
            baseline['input_pin_report'] == inputs['mm_order']['baseline_inputs']['report'] and
            baseline['input_pin_report_sha256'] == inputs['mm_order']['baseline_inputs']['report_sha256'] and
            baseline['build_outputs'] == previous['build_outputs'] and
            baseline['series_sha256'] == previous['series_sha256'],
            'Historical MM trace artifact identity differs')
    return baseline


def check_no_cnp_config(lines, prior_lines):
    require(prior_lines.count('CONFIG_ARM64_CNP=y') == 1 and
            '# CONFIG_ARM64_CNP is not set' not in prior_lines and
            lines == ['# CONFIG_ARM64_CNP is not set' if line == 'CONFIG_ARM64_CNP=y'
                      else line for line in prior_lines],
            'No-CnP configuration differs beyond exactly ARM64_CNP=y to n')


def check_no_cnp_series_delta(series, inputs):
    path, previous = pinned_identity(inputs['no_cnp']['baseline_inputs'], 'MM order baseline')
    require(path == (WORK/'usb2-mm-order-boot/verification-inputs.json').resolve() and
            previous['target'] == MM_ORDER_TARGET, 'Wrong historical MM order baseline')
    baseline_path = WORK/'usb2-mm-order-boot/sources-at-test/patches/kernel-ack/series.json'
    require(sha(baseline_path) == previous['series_sha256'] == inputs['series_sha256'] and
            series == json.loads(baseline_path.read_text()) and
            inputs['expected_files'] == previous['expected_files'] == series['expected_files'] and
            all(inputs[key] == previous[key] for key in
                ['runtime','fault_diagnostics','mm_isolation','mm_order']),
            'No-CnP changed kernel sources/patches/runtime or relabelled historical proofs')
    inherited = check_mm_order_series_delta(series, previous)
    _, artifact = pinned_identity(inputs['no_cnp']['baseline_preparation'], 'MM order artifact')
    require(artifact['target'] == MM_ORDER_TARGET and
            artifact['status'] == 'host_verified_mm_switch_order_usb2_candidate_prepared' and
            artifact['input_pin_report'] == inputs['no_cnp']['baseline_inputs']['report'] and
            artifact['input_pin_report_sha256'] == inputs['no_cnp']['baseline_inputs']['report_sha256'] and
            artifact['build_outputs'] == previous['build_outputs'] and
            artifact['series_sha256'] == previous['series_sha256'],
            'Historical order artifact/input identity differs')
    return {'sources':inherited['sources'], 'historical_mm_order':inherited,
            'baseline_inputs':inputs['no_cnp']['baseline_inputs'],
            'all73_covered_sources_unchanged':True, 'all20_patches_unchanged':True,
            'runtime_unchanged':True, 'only_configuration_delta':'CONFIG_ARM64_CNP=y -> n'}


def check_configuration_compiled_proof(identity, inputs, diagnostics, *, target, status, scope,
                                       extra_flags=(), extra_evidence=()):
    _, proof = pinned_identity(identity, 'Configuration compiled')
    require(proof.get('status') == status and proof.get('scope') == scope and
            proof.get('source_hashes') == diagnostics['sources'] and
            proof.get('inherited_host_proof') == inputs['mm_order']['context_proof'] and
            proof.get('no_device_actions') is True and proof['test_sources'],
            'Configuration proof does not cover exact candidate sources/historical host scope')
    source_hashes_match(proof['test_sources'])
    if target == NO_LSE_TARGET:
        require(proof.get('inherited_no_cnp_proof') == inputs['no_cnp']['compiled_proof'],
                'No-LSE relabelled historical no-CnP compiled proof')
    compiled = proof['compiled']
    require(compiled['actual_sequence'] == MM_ORDER_ENABLED and all(compiled.get(key) is True for key in
            ['legacy_guard_enabled','source_bound','cnp_disabled','cnp_insertion_absent',
             'observers_preserved','ttbr0_pgd_and_ttbr1_asid_preserved', *extra_flags]),
            'Configuration compiled switch contract incomplete')
    for key in ['Image','vmlinux','config','disassembly', *extra_evidence]:
        item = compiled[key]
        path = (ROOT/item['path']).resolve()
        require(path.is_relative_to(ROOT.resolve()) and sha(path) == item['sha256'],
                'Configuration compiled evidence changed: '+key)
        if key in inputs['build_outputs']:
            require(item['sha256'] == inputs['build_outputs'][key], 'Configuration proof uses another Image/ELF')
        if key == 'config':
            require(path.read_bytes() == (WORK/'bazel-bin/devices/huawei/lya'/
                    (target+'_config/out_dir/.config')).read_bytes(),
                    'Configuration compiled proof uses another configuration')
    return {'identity':identity, 'scope':proof['scope'], 'compiled_sequence':compiled['actual_sequence'],
            'candidate_image_system_booted':False}


def check_configuration_system_proof(identity, sources, previous_identity, config_checker):
    system = check_mm_system_proof(identity, sources)
    _, proof = pinned_identity(identity, 'Configuration system')
    _, previous = pinned_identity(previous_identity, 'Historical system')
    config_checker((ROOT/proof['isolated_kernel']['config']['path']).read_text().splitlines(),
                        (ROOT/previous['isolated_kernel']['config']['path']).read_text().splitlines())
    require({k:v for k,v in proof['fixture'].items() if k != 'manifest'} ==
            {k:v for k,v in previous['fixture'].items() if k != 'manifest'} and
            proof['fixture']['manifest']['sha256'] == previous['fixture']['manifest']['sha256'] and
            all(sha(ROOT/r['fixture']['manifest']['path']) == r['fixture']['manifest']['sha256']
                for r in [previous,proof]), 'Configuration system changed the fork fixture')
    commands = []
    for report in [previous,proof]:
        command = list(report['run']['command'])
        command[command.index('-kernel')+1] = '<isolated-kernel>'
        commands.append(command)
    require(commands[0] == commands[1], 'Configuration system changed more than its kernel')
    after = sorted((r for r in proof['decoded_records'] if r['stage'] == 7), key=lambda r:r['role'])
    require([r['role'] for r in after] == [0,1] and
            all(not (value & 1) for r in after for value in r['values'][2:6]) and
            [(r['values'][5] >> 48) & 0xffff for r in after] == [2,4],
            'Configuration system lacks zero CnP bits and distinct observed ASIDs2/4')
    return {**system, 'configuration_delta_checked':True,
            'same_fixture_and_command':True, 'cnp_bits_zero_and_asids_2_4_observed':True}


def check_no_cnp_compiled_proof(identity, inputs, diagnostics):
    return check_configuration_compiled_proof(identity, inputs, diagnostics, target=NO_CNP_TARGET,
        status='passed_no_cnp_compiled_sequence', scope='exact_candidate_elf_no_cnp')


def check_no_cnp_system_proof(identity, inputs, sources):
    return {**check_configuration_system_proof(identity, sources,
                inputs['mm_order']['system_proof'], check_no_cnp_config),
            'configuration_delta_only_cnp':True}


def check_no_cnp_proofs(raw, inputs, diagnostics):
    _, previous = pinned_identity(inputs['no_cnp']['baseline_inputs'], 'MM order baseline')
    inherited = check_mm_order_proofs(raw, previous, diagnostics['historical_mm_order'])
    inherited['validation_scope'] = 'historical_series20_with_CNP_enabled'
    inherited['candidate_configuration_tested'] = False
    compiled = check_no_cnp_compiled_proof(inputs['no_cnp']['compiled_proof'], inputs, diagnostics)
    system = check_no_cnp_system_proof(inputs['no_cnp']['system_proof'], inputs, diagnostics['sources'])
    return {**diagnostics, 'historical_mm_order':inherited,
            'inherited_fatal_observer':inherited['inherited_fatal_observer'],
            'compiled_proof':compiled, 'system_proof':system, 'compiled_markers_verified':True}


def check_no_lse_config(lines, prior_lines):
    require(all(prior_lines.count(option+'=y') == 1 and
                '# '+option+' is not set' not in prior_lines for option in LSE_OPTIONS) and
            lines == ['# CONFIG_ARM64_USE_LSE_ATOMICS is not set'
                      if line == 'CONFIG_ARM64_USE_LSE_ATOMICS=y' else line
                      for line in prior_lines if line != 'CONFIG_ARM64_LSE_ATOMICS=y'],
            'No-LSE configuration differs beyond the two public/derived LSE symbols')


def check_no_lse_series_delta(series, inputs):
    path, previous = pinned_identity(inputs['no_lse']['baseline_inputs'], 'No-CnP baseline')
    require(path == (WORK/'usb2-no-cnp-boot/verification-inputs.json').resolve() and
            previous['target'] == NO_CNP_TARGET, 'Wrong historical no-CnP baseline')
    baseline_path = WORK/'usb2-no-cnp-boot/sources-at-test/patches/kernel-ack/series.json'
    require(sha(baseline_path) == previous['series_sha256'] == inputs['series_sha256'] and
            series == json.loads(baseline_path.read_text()) and
            inputs['expected_files'] == previous['expected_files'] == series['expected_files'] and
            all(inputs[key] == previous[key] for key in
                ['runtime','fault_diagnostics','mm_isolation','mm_order','no_cnp']),
            'No-LSE changed sources/patches/runtime or historical proofs')
    inherited = check_no_cnp_series_delta(series, previous)
    _, artifact = pinned_identity(inputs['no_lse']['baseline_preparation'], 'No-CnP artifact')
    require(artifact['target'] == NO_CNP_TARGET and
            artifact['status'] == 'host_verified_no_cnp_usb2_candidate_prepared' and
            artifact['input_pin_report'] == inputs['no_lse']['baseline_inputs']['report'] and
            artifact['input_pin_report_sha256'] == inputs['no_lse']['baseline_inputs']['report_sha256'] and
            artifact['build_outputs'] == previous['build_outputs'] and
            artifact['series_sha256'] == previous['series_sha256'],
            'Historical no-CnP artifact/input identity differs')
    return {'sources':inherited['sources'], 'historical_no_cnp':inherited,
            'baseline_inputs':inputs['no_lse']['baseline_inputs'],
            'all73_covered_sources_unchanged':True, 'all20_patches_unchanged':True,
            'runtime_unchanged':True, 'only_configuration_delta':list(LSE_OPTIONS)}


def check_no_lse_compiled_proof(identity, inputs, diagnostics):
    return check_configuration_compiled_proof(identity, inputs, diagnostics, target=NO_LSE_TARGET,
        status='passed_no_lse_compiled_sequence', scope='exact_candidate_elf_no_lse',
        extra_flags=['lse_disabled','use_lse_atomics_disabled','configuration_delta_only_two_lse_symbols',
                     'pte_clear_llsc_verified','pte_clear_lse_alternative_absent',
                     'all_kernel_lse_capability_alternatives_absent'],
        extra_evidence=['pte_clear_disassembly','alternatives_audit'])


def check_no_lse_system_proof(identity, inputs, sources):
    return {**check_configuration_system_proof(identity, sources,
                inputs['no_cnp']['system_proof'], check_no_lse_config),
            'configuration_delta_only_two_lse_symbols':True}


def check_no_lse_proofs(raw, inputs, diagnostics):
    _, previous = pinned_identity(inputs['no_lse']['baseline_inputs'], 'No-CnP baseline')
    inherited = check_no_cnp_proofs(raw, previous, diagnostics['historical_no_cnp'])
    inherited['validation_scope'] = 'historical_series20_with_CNP_disabled_LSE_enabled'
    inherited['candidate_configuration_tested'] = False
    compiled = check_no_lse_compiled_proof(inputs['no_lse']['compiled_proof'], inputs, diagnostics)
    system = check_no_lse_system_proof(inputs['no_lse']['system_proof'], inputs, diagnostics['sources'])
    return {**diagnostics, 'historical_no_cnp':inherited,
            'inherited_fatal_observer':inherited['inherited_fatal_observer'],
            'compiled_proof':compiled, 'system_proof':system, 'compiled_markers_verified':True}


def rebind_baseline(inputs):
    path, previous = pinned_identity(inputs['rebind']['baseline_inputs'], 'No-LSE baseline')
    require(path == (WORK/'usb2-no-lse-boot/verification-inputs.json').resolve() and
            previous['target'] == NO_LSE_TARGET, 'Wrong rebind baseline inputs')
    _, artifact = pinned_identity(inputs['rebind']['baseline_preparation'], 'No-LSE artifact')
    require(artifact['target'] == NO_LSE_TARGET and
            artifact['status'] == 'host_verified_no_lse_usb2_candidate_prepared' and
            artifact['input_pin_report'] == inputs['rebind']['baseline_inputs']['report'] and
            artifact['input_pin_report_sha256'] == inputs['rebind']['baseline_inputs']['report_sha256'] and
            artifact['build_outputs'] == previous['build_outputs'] and
            artifact['series_sha256'] == previous['series_sha256'],
            'Historical no-LSE artifact/input identity differs')
    return previous, artifact


def check_rebind_series_delta(series, inputs):
    previous, artifact = rebind_baseline(inputs)
    path = WORK/'usb2-no-lse-boot/sources-at-test/patches/kernel-ack/series.json'
    require(sha(path) == previous['series_sha256'], 'Historical no-LSE series changed')
    baseline = json.loads(path.read_text())
    generated = 'usr/lya-usb-rebind-initramfs.cpio'
    require(generated not in baseline['generated_files'] and len(baseline['generated_files']) == 3 and
            series == {**baseline, 'generated_files':{**baseline['generated_files'],
                generated:inputs['rebind_runtime']['sha256']}} and
            inputs['expected_files'] == previous['expected_files'] == series['expected_files'] and
            all(inputs[key] == previous[key] for key in
                ['runtime','fault_diagnostics','mm_isolation','mm_order','no_cnp','no_lse']),
            'Rebind changes kernel sources/patches/old archives or historical proof identities')
    inherited = check_no_lse_series_delta(baseline, previous)
    return {'sources':inherited['sources'], 'historical_no_lse':inherited,
            'all73_covered_sources_unchanged':True, 'all20_patches_unchanged':True,
            'three_historical_generated_archives_unchanged':True,
            'only_added_generated_file':generated, 'baseline_inputs':inputs['rebind']['baseline_inputs']}


def check_rebind_config(lines, prior_lines):
    old = 'CONFIG_INITRAMFS_SOURCE="usr/lya-usb-startup-initramfs.cpio"'
    new = 'CONFIG_INITRAMFS_SOURCE="usr/lya-usb-rebind-initramfs.cpio"'
    require(prior_lines.count(old) == 1 and lines.count(new) == 1 and
            lines == [new if line == old else line for line in prior_lines],
            'Rebind configuration changed beyond exact INITRAMFS_SOURCE path')


def check_rebind_compiled_proof(inputs):
    _, proof = pinned_identity(inputs['rebind']['compiled_proof'], 'Rebind compiled candidate')
    previous, artifact = rebind_baseline(inputs)
    expected = ['source_manifest_73_unchanged','patches_20_unchanged',
                'configuration_delta_only_initramfs_source','embedded_config_matches_generated',
                'cnp_disabled','lse_disabled','all_kernel_lse_capability_alternatives_absent',
                'embedded_cpio_exact','exact_57_entry_delta_only_supervisor',
                'all_other_cpio_raw_records_unchanged','embedded_dtb_unchanged',
                'image_agrees_with_elf_allocated_sections','gzip_matches_image',
                'legacy_switch_order_preserved','mm_observers_preserved']
    require(proof['status'] == 'passed_rebind_compiled_runtime_only' and
            proof['scope'] == 'exact_candidate_elf_and_image_runtime_only_change' and
            proof['no_device_actions'] is True and
            all(proof['checks'].get(k) is True for k in expected) and
            proof['source_hashes'] == inputs['expected_files'] == previous['expected_files'],
            'Incomplete exact-candidate compiled rebind proof')
    source_hashes_match(proof['test_sources'])
    prior_series = json.loads((WORK/'usb2-no-lse-boot/sources-at-test/patches/kernel-ack/series.json').read_text())
    require(proof['patches'] == prior_series['patches'] and len(proof['patches']) == 20,
            'Compiled rebind proof has different patches')
    for key in ['manifest','input_pin_report']:
        expected_identity = inputs['rebind']['baseline_preparation' if key == 'manifest' else 'baseline_inputs']
        require(proof['baseline'][key] == {'path':expected_identity['report'],
                'sha256':expected_identity['report_sha256']}, 'Compiled baseline association changed')
    for item in proof['baseline'].values():
        rebind_evidence(item, 'Compiled historical evidence')
    rt = inputs['rebind_runtime']
    require(proof['runtime'] == {'manifest':{'path':rt['manifest'],'sha256':rt['manifest_sha256']},
                'cpio':{'path':rt['path'],'sha256':rt['sha256']}}, 'Compiled runtime association differs')
    compiled = proof['compiled']
    require(compiled['actual_sequence'] == MM_ORDER_ENABLED and compiled['lse_alternative_entries'] == 0,
            'Compiled context order/LSE alternatives differ')
    for key in ['Image','vmlinux','config','build_log','disassembly']:
        path = rebind_evidence(compiled[key], 'Compiled current evidence '+key)
        if key in inputs['build_outputs']:
            require(compiled[key]['sha256'] == inputs['build_outputs'][key], 'Compiled proof uses another kernel')
        if key == 'config':
            require(path.read_bytes() == (WORK/'bazel-bin/devices/huawei/lya/lya_usb2_rebind_config/out_dir/.config').read_bytes(),
                    'Compiled proof uses another configuration')
    return {'identity':inputs['rebind']['compiled_proof'], 'scope':proof['scope'],
            'checks':expected, 'candidate_image_executed':False}


def check_rebind_proofs(raw, inputs, diagnostics):
    previous, artifact = rebind_baseline(inputs)
    entry = artifact['artifacts']['Image']
    require(sha(ROOT/entry['path']) == entry['sha256'] == previous['build_outputs']['Image'],
            'Historical no-LSE Image changed')
    historical = check_no_lse_proofs((ROOT/entry['path']).read_bytes(), previous,
                                     diagnostics['historical_no_lse'])
    historical['validation_scope'] = 'historical_no_lse_kernel_with_original_supervisor'
    historical['candidate_image_tested'] = False
    compiled = check_rebind_compiled_proof(inputs)
    return {**diagnostics, 'historical_no_lse':historical,
            'inherited_fatal_observer':historical['inherited_fatal_observer'],
            'candidate_compiled_proof':compiled,
            'candidate_runtime_execution_claimed':False,
            'candidate_coverage':'Unchanged 73 kernel sources/config except initramfs; separate current Image host matrix'}


def rebind_evidence(identity, label):
    path = (ROOT/identity['path']).resolve()
    require(path.is_relative_to(ROOT.resolve()) and sha(path) == identity['sha256'],
            label+' identity changed')
    return path


def rebind_raw_records(payload):
    records, pos = [], 0
    while True:
        require(payload[pos:pos+6] == b'070701', 'Invalid rebind raw newc')
        h = [int(payload[pos+6+i*8:pos+14+i*8],16) for i in range(13)]
        start, name_end = pos, pos+110+h[11]
        require(h[11] > 0 and name_end <= len(payload), 'Raw name bounds')
        name = payload[pos+110:name_end-1].decode()
        data_start = (name_end+3)&~3
        data_end = data_start+h[6]
        pos = (data_end+3)&~3
        require(pos <= len(payload) and not any(payload[name_end:data_start]) and
                not any(payload[data_end:pos]), 'Raw CPIO padding/bounds differs')
        records.append((name,h,payload[start:data_start],payload[start:pos]))
        if name == 'TRAILER!!!':
            require(h[6] == 0 and not any(payload[pos:]), 'Bad raw trailer')
            return records,payload[pos:]


def check_rebind_archive_delta(old_payload, payload, old_manifest, manifest):
    old, new = read_archive(old_payload,old_manifest), read_archive(payload,manifest)
    name = 'sbin/lya-usb-init'
    require(set(old) == set(new) and
            [n for n in old if old[n] != new[n]] == [name] and
            new[name][0] == old[name][0] and new[name][2:] == old[name][2:],
            'Rebind must change only the supervisor content')
    before, old_tail = rebind_raw_records(old_payload)
    after, new_tail = rebind_raw_records(payload)
    require(len(before) == len(after) == 58 and old_tail == new_tail and
            [r[0] for r in before] == [r[0] for r in after], 'Raw entry order/trailer changed')
    for a,b in zip(before,after):
        if a[0] != name:
            require(a[3] == b[3], 'Raw historical entry changed: '+a[0])
        else:
            fields = a[1].copy(); fields[6] = len(new[name][1])
            header = bytearray(a[2]); header[54:62] = f'{fields[6]:08x}'.encode()
            require(b[1] == fields and b[2] == bytes(header), 'Supervisor raw metadata changed')
    return new


def check_rebind_runtime(raw, inputs):
    from prepare_ack_usb_rebind_initramfs import verify_host, verify_system
    previous, artifact = rebind_baseline(inputs)
    old_identity, identity = previous['runtime'], inputs['rebind_runtime']
    require(inputs['runtime'] == old_identity, 'Historical runtime identity relabelled')
    manifests, payloads = [], []
    for label, record in [('Historical',old_identity),('Rebind',identity)]:
        mp,cp = ROOT/record['manifest'],ROOT/record['path']
        require(sha(mp) == record['manifest_sha256'] and sha(cp) == record['sha256'],
                label+' runtime identity differs')
        m = json.loads(mp.read_text()); p = cp.read_bytes()
        require(m['cpio_sha256'] == record['sha256'], label+' manifest CPIO differs')
        manifests.append(m);payloads.append(p)
    old_manifest, manifest = manifests; old_payload, payload = payloads
    require(raw.count(payload) == 1 and raw.count(old_payload) == 0,
            'Exact new CPIO must be embedded once, without historical archive')
    require(manifest['status'] == 'verified_rebind_runtime_ready_for_kernel_integration' and
            manifest['generated_source'] == 'usr/lya-usb-rebind-initramfs.cpio' and
            manifest['only_changed_entry'] == 'sbin/lya-usb-init' and manifest['entry_count'] == 57 and
            manifest['physical_device_allowed'] is True and manifest['ready_for_kernel_integration'] is True and
            manifest.get('disposable_dummy_archive_hashed') is True and
            all(manifest.get(k) is False for k in ['dummy_test_only','contains_disposable_test_private_keys',
                'authentication_disabled','tcp_fallback_allowed','phone_reconnect_verified','personal_private_keys_read_or_copied',
                'test_private_keys_copied_to_physical_archive']),
            'Runtime is not a verified authenticated physical rebind profile')
    for key in ['exact_udc','usb_identity','public_key','startup_wrapper','required_kernel_y',
                'required_kernel_n','recovery_runtime_identity']:
        require(manifest[key] == old_manifest[key], 'Historical runtime contract changed: '+key)
    hist = manifest['historical_artifact']
    require(hist['manifest'] == {'path':old_identity['manifest'],'sha256':old_identity['manifest_sha256']} and
            hist['cpio'] == {'path':old_identity['path'],'sha256':old_identity['sha256']},
            'Wrong historical runtime provenance')
    entries = check_rebind_archive_delta(old_payload,payload,old_manifest,manifest)
    source_hashes_match(manifest['source_hashes'])
    sup = manifest['supervisor']
    for key in ['source','helper','production_elf']:
        rebind_evidence(sup[key], 'Rebind supervisor '+key)
    require(sup['path'] == 'sbin/lya-usb-init' and sup['byte_identical_to_original'] is False and
            sup['dummy_test_launcher_enabled'] is False and
            sup['original_production_sha256'] == old_manifest['supervisor']['sha256'] and
            entries['sbin/lya-usb-init'][1] == (ROOT/sup['production_elf']['path']).read_bytes() and
            hashlib.sha256(entries['sbin/lya-usb-init'][1]).hexdigest() == sup['sha256'],
            'Supervisor ELF identity/mode differs')
    for name,key in [('init.cpp','source'),('rebind.h','helper')]:
        require(sha(ROOT/'device/huawei/lya/ack/runtime'/name) == sup[key]['sha256'],
                'Production runtime differs from tested source: '+name)
    body = (ROOT/sup['source']['path']).read_text()
    for block in REBIND_SOURCE_BLOCKS:
        require(body.count(block) == 1, 'Unexpected runtime integration shape')
        body = body.replace(block,'')
    baseline_source_hash = old_manifest['source_hashes']['device/huawei/lya/ack/runtime/init.cpp']
    require(hashlib.sha256(body.encode()).hexdigest() == baseline_source_hash,
            'Rebind changed original authentication/key/filter/launch/cleanup body')
    elf = ELFFile(io.BytesIO(entries['sbin/lya-usb-init'][1])); segments = list(elf.iter_segments())
    require(elf['e_machine'] == 'EM_AARCH64' and elf['e_type'] == 'ET_DYN' and
            [s.get_interp_name() for s in segments if s['p_type']=='PT_INTERP'] == ['/system/bin/linker64'] and
            not any(s['p_type']=='PT_LOAD' and s['p_flags']&3 == 3 for s in segments) and
            not any(s['p_type']=='PT_GNU_STACK' and s['p_flags']&1 for s in segments) and
            b'/system/bin/lya-usb-test\0' not in entries['sbin/lya-usb-init'][1], 'Unsafe or dummy supervisor ELF')
    needed = sorted(t.needed for sec in elf.iter_sections() if sec.name=='.dynamic'
                    for t in sec.iter_tags() if t.entry.d_tag=='DT_NEEDED')
    require(needed == ['libc.so','libselinux.so'], 'Supervisor dependencies changed')
    evidence = {k:json.loads(rebind_evidence(manifest[k], k).read_text())
                for k in ['host_evidence','system_evidence','production_build']}
    host, system, build = (evidence[k] for k in ['host_evidence','system_evidence','production_build'])
    verify_host(host);verify_system(system,build)
    require(host['source']['sha256'] == sup['source']['sha256'] and
            host['helper']['sha256'] == sup['helper']['sha256'] and
            host['baseline']['sha256'] == baseline_source_hash and
            build['binary_sha256'] == sup['sha256'], 'Proof/source/ELF association differs')
    source_hashes_match(build['source_hashes'])
    require(build['status'] == 'production_mode_prototype_ELF_built_no_archive_created' and
            build['test_launcher_absent'] is True and build['same_sources_as_dummy'] is True and
            all(c['returncode'] == 0 and '-DLYA_DUMMY_USB_TEST' not in c['argv'] for c in build['compile_commands']) and
            sha(WORK/'usb-rebind-prototype/build_production.py') == build['build_script_sha256'],
            'Production supervisor build differs')
    log = (ROOT/system['log']).read_text()
    for kind in ['AUTHENTICATED','ROOT_SHELL']:
        require(sorted(set(map(int,re.findall(r'REBIND_ROUND (\d+) '+kind,log)))) == list(range(1,7)),
                'Missing real reconnect round: '+kind)
    require(max([0]+[int(n) for n in re.findall(r'binding restored; reconnect=(\d+)',log)]) == 5 and
            set(re.findall(r'adbd pid=(\d+) attempt=(\d+)',log)) == {tuple(system['checks']['initial_daemons'][0])} and
            not re.search(r'Kernel panic|LYA_USB_TEST FAIL|AddressSanitizer|runtime error:',log),
            'Reconnect log lacks same-daemon recovery or contains failure')
    markers = ['LYA_EARLY_INIT entered pid rc=1','LYA_EARLY_INIT exec /sbin/lya-usb-init rc=0',
               'LYA_USB_INIT PID1 started; authenticated root USB shell only']
    require(all(m in log for m in markers) and
            log.index(markers[0]) < log.index(markers[1]) < log.index(markers[2]), 'PID1 startup order changed')
    for seconds in [5,15,30,60]:
        require('LYA_EARLY_INIT watch seconds rc='+str(seconds) in log,'Missing watchdog sample')
    require('watchdog complete rc=0' in log and
            'reaped pid='+str(system['checks']['watchdog_pid'])+' status=0' in log, 'Watchdog incomplete')
    _, builder_tests = pinned_identity(inputs['rebind']['builder_tests'],'Rebind physical builder tests')
    require(builder_tests['status'] == 'passed_actual_physical_rebind_builder_gates' and
            builder_tests['case_count'] == len(builder_tests['cases']) >= 54 and
            all(c['passed'] is True for c in builder_tests['cases']),
            'Physical builder rejection proof incomplete')
    for key in ['builder','test_script']:
        rebind_evidence(builder_tests[key], 'Physical builder tests '+key)
    require(builder_tests['builder']['sha256'] == sha(ROOT/'scripts/prepare_ack_usb_rebind_initramfs.py'),
            'Physical builder tests cover a different builder')
    return {**identity, 'entries_verified':57, 'only_changed_entry':'sbin/lya-usb-init',
            'raw_metadata_and_all_other_entries_preserved':True, 'supervisor':sup,
            'startup_wrapper':manifest['startup_wrapper'], 'host_evidence':manifest['host_evidence'],
            'system_evidence':manifest['system_evidence'], 'production_build':manifest['production_build'],
            'historical_runtime':old_identity, 'phone_reconnect_verified':False}


def check_config_delta(lines, prior_lines, *, target):
    if target == REBIND_TARGET:
        target = NO_LSE_TARGET
    if target == NO_LSE_TARGET:
        public = '# CONFIG_ARM64_USE_LSE_ATOMICS is not set'
        require(lines.count(public) == 1 and 'CONFIG_ARM64_USE_LSE_ATOMICS=y' not in lines and
                not any('CONFIG_ARM64_LSE_ATOMICS' in line for line in lines),
                'Public LSE must be disabled and the derived hidden symbol absent')
        # Kconfig omits the disabled hidden symbol; its original position precedes the public one.
        lines = [restored for line in lines for restored in
                 (['CONFIG_ARM64_LSE_ATOMICS=y','CONFIG_ARM64_USE_LSE_ATOMICS=y']
                  if line == public else [line])]
        target = NO_CNP_TARGET
    if target == NO_CNP_TARGET:
        require(lines.count('# CONFIG_ARM64_CNP is not set') == 1 and
                'CONFIG_ARM64_CNP=y' not in lines, 'No-CnP option is not disabled')
        lines = ['CONFIG_ARM64_CNP=y' if line == '# CONFIG_ARM64_CNP is not set' else line
                 for line in lines]
        target = MM_ORDER_TARGET
    ignored = ('CONFIG_INITRAMFS_SOURCE=',)
    if target in (FAULT_TARGET, MM_TARGET, MM_ORDER_TARGET):
        prior_cmdline = [line for line in prior_lines if line.startswith('CONFIG_CMDLINE=')]
        actual_cmdline = [line for line in lines if line.startswith('CONFIG_CMDLINE=')]
        require(len(prior_cmdline) == 1 and prior_cmdline[0].endswith('"') and
                actual_cmdline == [prior_cmdline[0][:-1]+FAULT_CMDLINE_SUFFIX+'"'],
                'Fault command line differs beyond the exact exception-trace suffix')
        require('CONFIG_SYSCTL=y' in lines and 'CONFIG_SYSCTL_EXCEPTION_TRACE=y' in lines,
                'Fatal-signal register tracing is unavailable')
        ignored += ('CONFIG_CMDLINE=',)
    require([line for line in lines if not line.startswith(ignored)] ==
            [line for line in prior_lines if not line.startswith(ignored)],
            'Kernel configuration differs beyond explicitly allowed startup diagnostics')


def read_archive(payload, manifest, *, expected_count=57):
    entries, position = {}, 0
    while True:
        require(payload[position:position+6] == b'070701', 'Invalid newc archive')
        h = [int(payload[position+6+i*8:position+14+i*8], 16) for i in range(13)]
        position += 110
        require(h[11] > 0 and position+h[11] <= len(payload) and
                payload[position+h[11]-1] == 0, 'Invalid archive name bounds')
        name = payload[position:position+h[11]-1].decode()
        position = (position+h[11]+3)&~3
        require(position+h[6] <= len(payload), 'Truncated archive entry')
        data = payload[position:position+h[6]]
        position = (position+h[6]+3)&~3
        if name == 'TRAILER!!!':
            break
        require(name not in entries and not name.startswith('/') and
                '..' not in Path(name).parts and h[2:4] == [0, 0] and h[5] == 0,
                'Unsafe/duplicate archive entry')
        require(not name.startswith('test/') and not name.endswith('.pem') and
                'lya-usb-test' not in name and 'lya-socket-probe' not in name,
                'Test credentials or client in physical archive')
        declared = manifest['entries'][name]
        require(oct(h[1]) == declared['mode'] and h[6] == declared['bytes'] and
                hashlib.sha256(data).hexdigest() == declared['sha256'] and
                h[9:11] == [declared['rdev_major'], declared['rdev_minor']],
                'Archive entry differs: '+name)
        entries[name] = (h[1], data, h[9], h[10])
    require(not any(payload[position:]) and len(entries) == expected_count and
            set(entries) == set(manifest['entries']), 'Physical archive coverage differs')
    return entries


def check_runtime(raw, inputs):
    identity = inputs['runtime']
    manifest_path, archive_path = ROOT/identity['manifest'], ROOT/identity['path']
    require(sha(manifest_path) == identity['manifest_sha256'] and
            sha(archive_path) == identity['sha256'], 'Runtime pin differs')
    manifest = json.loads(manifest_path.read_text())
    payload = archive_path.read_bytes()
    require(manifest['cpio_sha256'] == identity['sha256'] and raw.count(payload) == 1,
            'Exact startup CPIO must be embedded once')
    require(manifest['physical_device_allowed'] and manifest['ready_for_kernel_integration'] and
            not manifest['dummy_test_only'] and not manifest['contains_disposable_test_private_keys'] and
            not manifest['authentication_disabled'] and not manifest['tcp_fallback_allowed'],
            'Runtime is not the authenticated physical profile')
    require(manifest['exact_udc'] == 'ff100000.dwc3' and
            manifest['usb_identity'] == {'vid':'18d1', 'pid':'4ee7',
                'serial':NATIVE_SERIAL, 'purpose':'temporary diagnostic ADB'},
            'Diagnostic USB identity differs')
    source_hashes_match(manifest['source_hashes'])
    entries = read_archive(payload, manifest)
    old_manifest = ROOT/'artifacts/ack-usb-initramfs-6892a94ab827/manifest.json'
    baseline = json.loads(old_manifest.read_text())
    baseline_payload = (old_manifest.parent/'lya-usb-initramfs.cpio').read_bytes()
    require(hashlib.sha256(baseline_payload).hexdigest() ==
            '6892a94ab827127045643e0a93645e8c984b32a1b26044006d94a0805645c54a',
            'Original tested userspace archive changed')
    original_entries = read_archive(baseline_payload,baseline,expected_count=54)
    require(set(entries) == set(original_entries)|{'sbin','sbin/lya-usb-init','dev/null'},
            'Unexpected runtime additions')
    for name, original in original_entries.items():
        if name != 'init':
            require(entries[name] == original, 'Original runtime entry changed: '+name)
    require(entries['sbin/lya-usb-init'] == original_entries['init'],
            'Original Bionic supervisor metadata/bytes changed')
    require(entries['dev/kmsg'][0] == stat.S_IFCHR|0o600 and
            entries['dev/kmsg'][2:] == (1, 11) and
            entries['dev/null'][0] == stat.S_IFCHR|0o666 and
            entries['dev/null'][2:] == (1, 3), 'Early logging device nodes differ')
    wrapper, supervisor = manifest['startup_wrapper'], manifest['supervisor']
    require(hashlib.sha256(entries['init'][1]).hexdigest() == wrapper['elf_sha256'] and
            entries['init'][0] == stat.S_IFREG|0o755, 'Static wrapper differs')
    host_path = ROOT/'reports/kernel-ack-usb2-startup-host-tests.json'
    host = json.loads(host_path.read_text())
    require(host['status'] == 'passed_static_elf_and_sanitized_mock_and_qemu_user_refusal' and
            host['source_sha256'] == wrapper['source_sha256'] and
            host['elf_sha256'] == wrapper['elf_sha256'] and
            host['test_script_sha256'] == sha(ROOT/'device/huawei/lya/ack/runtime/test_early_init.py') and
            host['mock_cases'] >= 32 and host['mock_assertions'] >= 2379 and
            host['mock_sanitizers'] == ['address','undefined'] and
            host['qemu_user_refusal']['syscalls'] == ['getpid','exit_group'],
            'Static startup host proof differs')
    elf = ELFFile(io.BytesIO(entries['init'][1]))
    require(elf['e_machine'] == 'EM_AARCH64' and elf['e_type'] == 'ET_EXEC' and
            elf.elfclass == 64 and elf.little_endian, 'Not a static AArch64 executable')
    segments = list(elf.iter_segments())
    require(not any(s['p_type'] in ['PT_INTERP','PT_DYNAMIC','PT_TLS'] for s in segments) and
            not any(s['p_type'] == 'PT_LOAD' and s['p_flags']&3 == 3 for s in segments) and
            any(s['p_type'] == 'PT_GNU_STACK' and not s['p_flags']&1 for s in segments),
            'Wrapper needs a runtime, TLS, or executable writable memory')
    require(any(s['p_type'] == 'PT_LOAD' and s['p_flags']&1 and
            s['p_vaddr'] <= elf['e_entry'] < s['p_vaddr']+s['p_filesz'] for s in segments),
            'Wrapper entry is outside initialized executable memory')
    require(supervisor['path'] == 'sbin/lya-usb-init' and
            supervisor['byte_identical_to_original'] and
            hashlib.sha256(entries['sbin/lya-usb-init'][1]).hexdigest() == supervisor['sha256'] ==
            supervisor['original_production_sha256'], 'Bionic supervisor changed')
    require(entries['adb_keys'][0] == stat.S_IFREG|0o444 and
            hashlib.sha256(entries['adb_keys'][1]).hexdigest() == manifest['public_key']['sha256'],
            'Public authentication key differs')
    recovery = json.loads((ROOT/'reports/kernel-ack-usb-recovery-runtime.json').read_text())
    for name, expected in recovery['files'].items():
        require(hashlib.sha256(entries[name][1]).hexdigest() == expected['sha256'],
                'Recovery ELF changed: '+name)
    evidence = manifest['associated_qemu_usb_evidence']
    test_path = ROOT/evidence['report']
    require(sha(test_path) == evidence['sha256'], 'Startup QEMU proof changed')
    test = json.loads(test_path.read_text())
    require(test['status'] == 'passed' and test['test_credentials_only'] and
            not test['physical_device_used'] and not test['host_nic_present'] and
            test['cpio_sha256'] == evidence['test_cpio_sha256'] and
            sha(ROOT/test['log']) == test['log_sha256'], 'Incomplete startup USB proof')
    for flag in ['startup_runtime_test','dtb_randomness_disabled','missing_console_confirmed',
                 'pid1_preserved','watchdog_observed','watchdog_complete','watchdog_reaped',
                 'watchdog_proc_diagnostics_verified',
                 'no_proc_mount_before_exec','authentication_proof_complete']:
        require(test.get(flag) is True, 'Missing startup-specific runtime proof: '+flag)
    runner = ROOT/'device/huawei/lya/ack/runtime/test_startup_boot.py'
    require(sha(runner) == test['runner_sha256'], 'Startup runtime verifier changed')
    arguments = test['argv']
    require(arguments[arguments.index('-machine')+1] == 'virt,dtb-randomness=off' and
            arguments[arguments.index('-net')+1] == 'none', 'Unexpected QEMU fixture')
    log = (ROOT/test['log']).read_text()
    for marker in ['FunctionFS descriptors and strings ready', 'UDC bound: dummy_udc.0',
                   'invalid RSA signature rejected',
                   'valid signature from untrusted disposable key rejected',
                   'trusted disposable key authenticated by unchanged adbd',
                   'uid=0(root)', 'context=kernel',
                   'LYA_PROPERTIES_ACTUAL_RECOVERY_LIBC_OK auth=1 recovery_auth=1 explicit_root=1',
                   'LYA_SOCKET_FILTER_EXEC_INHERITANCE_OK', 'LYA_USB_TEST PASS ']:
        require(marker in log, 'Missing genuine runtime witness: '+marker)
    entry = 'LYA_EARLY_INIT entered pid rc=1'
    execute = 'LYA_EARLY_INIT exec /sbin/lya-usb-init rc=0'
    main = 'LYA_USB_INIT PID1 started; authenticated root USB shell only'
    for marker in [entry,execute,main,'LYA_EARLY_INIT watchdog complete rc=0',
                   'Warning: unable to open an initial console.']:
        require(marker in log, 'Missing static startup witness: '+marker)
    require(log.index(entry) < log.index(execute) < log.index(main),
            'Static/dynamic PID1 order differs')
    for seconds in [5,15,30,60]:
        require('LYA_EARLY_INIT watch seconds rc='+str(seconds) in log,
                'Missing scheduled observer sample')
    require('LYA_USB_INIT reaped pid='+str(test['watchdog_pid'])+' status=0' in log,
            'Observer was not reaped by the supervisor')
    for name in ['wchan','syscall']:
        require(re.search(r'LYA_EARLY_INIT watch /proc/1/'+name+r' rc=[1-9][0-9]* data=',log),
                'Observer did not read real process diagnostics: '+name)
    require(log.index('FunctionFS descriptors and strings ready') < log.index('UDC bound: dummy_udc.0'),
            'UDC bound before FunctionFS readiness')
    return {**identity, 'entries_verified':len(entries), 'supervisor':supervisor,
            'startup_wrapper':wrapper, 'qemu_evidence':evidence,
            'host_report':str(host_path.relative_to(ROOT)), 'host_report_sha256':sha(host_path)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', choices=TARGETS, default=TARGET)
    parser.add_argument('--inputs', type=Path)
    args = parser.parse_args()
    target = args.target
    args.inputs = (args.inputs or target_work('verification-inputs.json', target)).resolve()
    inputs = json.loads(args.inputs.read_text())
    require(inputs['target'] == target, 'Wrong trial target')
    pins = inputs['build_outputs']
    require(set(pins) == {'Image','Image.gz','System.map','vmlinux'}, 'Build pins incomplete')
    out = target_build(target)
    for name, digest in pins.items():
        require(sha(out/name) == digest, 'Build output changed: '+name)
    source_hashes_match(inputs['verifier_scripts'])
    source_hashes_match(inputs['copied_sources'])
    source_hashes_match(inputs['preparation_sources'])
    series_path = ROOT/'patches/kernel-ack/series.json'
    require(sha(series_path) == inputs['series_sha256'], 'Series changed after freeze')
    series = json.loads(series_path.read_text())
    fault_diagnostics = check_series_delta(series,inputs,target=target)
    for name, digest in {**series['expected_files'], **series['generated_files']}.items():
        require(sha(WORK/'lya-kernel'/name) == digest, 'Kernel source/input changed: '+name)
    for patch in series['patches']:
        require(sha(ROOT/patch['path']) == patch['sha256'], 'Patch differs')
    pin = json.loads((ROOT/'config/kernel-ack.json').read_text())
    require(git(WORK/'common','rev-parse','HEAD') == series['base_commit'] == pin['commit'] and
            not git(WORK/'common','status','--porcelain'), 'Pristine ACK baseline differs')
    build_log = ROOT/inputs['build_log']['path']
    require(sha(build_log) == inputs['build_log']['sha256'] and
            'Build completed successfully' in build_log.read_text(), 'Build proof differs')
    raw, compressed = (out/'Image').read_bytes(), (out/'Image.gz').read_bytes()
    require(gzip.decompress(compressed) == raw, 'Compressed Image differs')
    mm_diagnostics = None
    if target == FAULT_TARGET:
        fault_diagnostics = check_fault_proof(raw,inputs,fault_diagnostics)
    elif target in (MM_TARGET, MM_ORDER_TARGET, NO_CNP_TARGET, NO_LSE_TARGET, REBIND_TARGET):
        checker = (check_rebind_proofs if target == REBIND_TARGET else
                   check_no_lse_proofs if target == NO_LSE_TARGET else
                   check_no_cnp_proofs if target == NO_CNP_TARGET else
                   check_mm_order_proofs if target == MM_ORDER_TARGET else check_mm_proofs)
        mm_diagnostics = checker(raw, inputs, fault_diagnostics)
        fault_diagnostics = mm_diagnostics['inherited_fatal_observer']
    start = raw.index(b'IKCFG_ST')+8
    config = gzip.decompress(raw[start:raw.index(b'IKCFG_ED',start)])
    require(config == (WORK/'bazel-bin/devices/huawei/lya'/
            (target+'_config/out_dir/.config')).read_bytes(), 'Embedded config differs')
    lines = config.decode().splitlines()
    symbols = {p[2]:int(p[0],16) for row in (out/'System.map').read_text().splitlines()
               if len(p:=row.split()) == 3}
    fragment = ROOT/'device/huawei/lya/ack'/(target+'.fragment')
    dt = check_board(raw,symbols,lines,fragment=fragment)
    previous = ROOT/'artifacts/kernel-ack-usb2-test-a0c9ef40a7eb'
    require(dt == (previous/'embedded.dtb').read_bytes(), 'Previously tested hardware DT changed')
    prior_lines = (previous/'kernel.config').read_text().splitlines()
    check_config_delta(lines,prior_lines,target=target)
    if target == MM_ORDER_TARGET:
        baseline = mm_order_baseline_artifact(inputs)
        for name,data in [('kernel.config',config),('embedded.dtb',dt)]:
            item = baseline['artifacts'][name]
            require(sha(ROOT/item['path']) == item['sha256'] and
                    (ROOT/item['path']).read_bytes() == data,
                    'MM order changed historical configuration/DT: '+name)
    if target in (NO_CNP_TARGET, NO_LSE_TARGET):
        key = 'no_lse' if target == NO_LSE_TARGET else 'no_cnp'
        check_config = check_no_lse_config if target == NO_LSE_TARGET else check_no_cnp_config
        _, baseline = pinned_identity(inputs[key]['baseline_preparation'], 'Configuration baseline artifact')
        for name,data in [('kernel.config',config),('embedded.dtb',dt)]:
            item = baseline['artifacts'][name]
            require(sha(ROOT/item['path']) == item['sha256'], 'Historical order artifact changed')
            prior = (ROOT/item['path']).read_bytes()
            if name == 'kernel.config':
                check_config(data.decode().splitlines(),prior.decode().splitlines())
            else:
                require(data == prior, 'No-CnP changed the hardware DT')
    if target == REBIND_TARGET:
        _, baseline = rebind_baseline(inputs)
        for name,data in [("kernel.config",config),("embedded.dtb",dt)]:
            item = baseline["artifacts"][name]
            require(sha(ROOT/item["path"]) == item["sha256"], "Historical no-LSE artifact changed")
            prior = (ROOT/item["path"]).read_bytes()
            if name == "kernel.config":
                check_rebind_config(data.decode().splitlines(),prior.decode().splitlines())
            else:
                require(data == prior,"Rebind hardware DT changed")
    runtime = check_rebind_runtime(raw,inputs) if target == REBIND_TARGET else check_runtime(raw,inputs)
    manifest = json.loads((ROOT/runtime['manifest']).read_text())
    for key in manifest['required_kernel_y']:
        require(key+'=y' in lines, 'Missing runtime kernel dependency: '+key)
    for key in manifest['required_kernel_n']:
        require('# '+key+' is not set' in lines, 'Unexpected transport kernel option: '+key)
    report_paths = {name:target_report(name,target) for name in REPORT_STATUSES}
    reports = {name:json.loads(path.read_text()) for name,path in report_paths.items()}
    coverage = verify_host_reports(reports,symbols,lines,target=target,pins=pins,
                                   verifier_pins=inputs['verifier_scripts'])
    drivers = check_driver_tests()
    reference = check_reference(ROOT/inputs['reference']['directory'],
                                expected_boot_id=inputs['reference']['boot_id'])
    image = package_stock(compressed)
    prefix = ('kernel-ack-usb-rebind-test-' if target == REBIND_TARGET else
              'kernel-ack-usb-no-lse-test-' if target == NO_LSE_TARGET else
              'kernel-ack-usb-no-cnp-test-' if target == NO_CNP_TARGET else
              'kernel-ack-usb-mm-order-test-' if target == MM_ORDER_TARGET else
              'kernel-ack-usb-mm-trace-test-' if target == MM_TARGET else
              'kernel-ack-usb-fault-test-' if target == FAULT_TARGET else 'kernel-ack-usb-startup-test-')
    artifact_name = prefix+hashlib.sha256(image).hexdigest()[:12]
    if target == REBIND_TARGET:
        # Preserve distinct immutable proof bundles for identical kernel bytes.
        artifact_name += '-'+sha(args.inputs)[:12]
    destination = ROOT/'artifacts'/artifact_name
    destination.mkdir(exist_ok=True)
    artifacts = {}
    for name,data in [('kernel.img',image),('Image',raw),('Image.gz',compressed),
                      ('vmlinux',(out/'vmlinux').read_bytes()),
                      ('System.map',(out/'System.map').read_bytes()),
                      ('embedded.dtb',dt),('kernel.config',config)]:
        path = destination/name
        require(not path.exists() or path.read_bytes() == data, 'Artifact replacement refused')
        path.write_bytes(data)
        artifacts[name] = {'path':str(path.relative_to(ROOT)), 'sha256':sha(path), 'bytes':len(data)}
    report = {'status':('host_verified_rebind_usb2_candidate_prepared' if target == REBIND_TARGET else
                       'host_verified_no_lse_usb2_candidate_prepared' if target == NO_LSE_TARGET else
                       'host_verified_no_cnp_usb2_candidate_prepared' if target == NO_CNP_TARGET else
                       'host_verified_mm_switch_order_usb2_candidate_prepared' if target == MM_ORDER_TARGET else
                       'host_verified_bounded_mm_trace_usb2_candidate_prepared' if target == MM_TARGET else
                       'host_verified_pid1_fault_diagnostic_usb2_candidate_prepared' if target == FAULT_TARGET
                       else 'host_verified_syscall_first_usb2_candidate_prepared'),
        'target':target,'artifacts':artifacts,'runtime':runtime,'host_coverage':coverage,
        'series_sha256':sha(series_path),'kernel_commit':pin['commit'],
        'input_pin_report':str(args.inputs.relative_to(ROOT)), 'input_pin_report_sha256':sha(args.inputs),
        'build_outputs':pins,'source_hashes':{**inputs['verifier_scripts'],
            **inputs['copied_sources'],**inputs['preparation_sources']},
        'host_reports':{name:{'path':str(path.relative_to(ROOT)),'sha256':sha(path)}
            for name,path in report_paths.items()},'driver_host_tests':drivers,
        'normal_cable_reference':reference,'device_flash_performed':False,
        'hardware_userspace_or_usb_verified':False,'kernel_hardware_sources_changed':False,
        'kernel_exception_diagnostics_changed':target in (FAULT_TARGET, MM_TARGET, MM_ORDER_TARGET, NO_CNP_TARGET, NO_LSE_TARGET),
        'kernel_mm_observation_changed':target in (MM_TARGET, MM_ORDER_TARGET, NO_CNP_TARGET, NO_LSE_TARGET),
        'kernel_mm_context_order_changed':target in (MM_ORDER_TARGET, NO_CNP_TARGET, NO_LSE_TARGET),
        'kernel_cnp_disabled':target in (NO_CNP_TARGET, NO_LSE_TARGET, REBIND_TARGET),
        'kernel_lse_disabled':target in (NO_LSE_TARGET, REBIND_TARGET),
        'runtime_rebind_changed':target == REBIND_TARGET,
        'mm_isolation':mm_diagnostics,
        'fault_diagnostics':fault_diagnostics,
        'limits':['Host tests do not emulate Kirin PHY, firmware or physical USB.',
                  'Static startup diagnostics change logging and process layout; no hardware success is inferred.',
                  'No Android framework, UFS, policy or energy-management port is included.']}
    text = json.dumps(report,indent=2)+'\n'
    if target in (MM_TARGET, MM_ORDER_TARGET, NO_CNP_TARGET, NO_LSE_TARGET, REBIND_TARGET):
        require(not (destination/'manifest.json').exists() or
                (destination/'manifest.json').read_text() == text,
                'Existing MM artifact manifest replacement refused')
    (destination/'manifest.json').write_text(text)
    target_report('test-preparation',target).write_text(text)
    print('ACK_USB_REBIND_CANDIDATE_PREPARED' if target == REBIND_TARGET else
          'ACK_USB_NO_LSE_CANDIDATE_PREPARED' if target == NO_LSE_TARGET else
          'ACK_USB_NO_CNP_CANDIDATE_PREPARED' if target == NO_CNP_TARGET else
          'ACK_USB_MM_ORDER_CANDIDATE_PREPARED' if target == MM_ORDER_TARGET else
          'ACK_USB_MM_TRACE_CANDIDATE_PREPARED' if target == MM_TARGET else
          'ACK_USB_DIAGNOSTIC_CANDIDATE_PREPARED' if target == FAULT_TARGET else
          'ACK_USB_STARTUP_CANDIDATE_PREPARED', destination/'kernel.img', artifacts['kernel.img']['sha256'])


if __name__ == '__main__':
    main()
