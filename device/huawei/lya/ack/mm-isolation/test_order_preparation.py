#!/usr/bin/env python3
"""Check exact MM-order scope and reject stale or altered evidence; no packaging."""
import argparse, copy, importlib.util, json, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[5]
HERE = ROOT/'work/kernel-ack-6.18/usb2-mm-order-preparation'
sys.path.insert(0, str(ROOT/'scripts'))
spec = importlib.util.spec_from_file_location('order_prep', ROOT/'scripts/prepare_ack_usb_startup_test.py')
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
p = argparse.ArgumentParser(); p.add_argument('--structure-only',action='store_true')
p.add_argument('--context-proof',type=Path,default=m.WORK/'usb2-mm-order/context-order-tests/report.json')
p.add_argument('--system-proof',type=Path,default=m.WORK/'usb2-mm-order/system-tests/report.json')
a = p.parse_args(); cases=[]
def good(label, call):
    call(); cases.append({'name':label,'result':'accepted'})
def bad(label, call):
    try: call()
    except (RuntimeError,KeyError,ValueError):
        cases.append({'name':label,'result':'rejected'}); return
    raise AssertionError('Invalid evidence accepted: '+label)
def ident(path):
    return {'report':str(path.resolve().relative_to(ROOT)), 'report_sha256':m.sha(path)}
s = json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
bpath=m.WORK/'usb2-mm-trace-boot/verification-inputs.json'
b=json.loads(bpath.read_text()); i=copy.deepcopy(b)
i.update(target=m.MM_ORDER_TARGET,expected_files=s['expected_files'])
i['mm_order']={'baseline_inputs':ident(bpath),
    'baseline_preparation':ident(ROOT/'artifacts/kernel-ack-usb-mm-trace-test-edb354aba21b/manifest.json')}
d=m.check_series_delta(s,i,target=m.MM_ORDER_TARGET)
good('actual_series20_only_context_changed',lambda:m.check_series_delta(s,i,target=m.MM_ORDER_TARGET))
good('historical_artifact_identity',lambda:m.mm_order_baseline_artifact(i))
for label,change in [
    ('extra_patch',lambda v:v['patches'].append(v['patches'][-1])),
    ('changed_earlier_patch',lambda v:v['patches'][18].update(sha256='0'*64)),
    ('changed_copy',lambda v:v['copies'].update(extra='extra')),
    ('changed_generated',lambda v:v['generated_files'].update(extra='0'*64)),
    ('extra_source',lambda v:v['expected_files'].update(extra='0'*64)),
    ('missing_source',lambda v:v['expected_files'].pop(m.MM_HEADER)),
    ('changed_core',lambda v:v['expected_files'].update({m.MM_CORE:'0'*64})),
    ('changed_CPU_state',lambda v:v['expected_files'].update({'arch/arm64/mm/proc.S':'0'*64})),
    ('changed_context_hash',lambda v:v['expected_files'].update({m.MM_CONTEXT:'0'*64})),
    ('wrong_patch20',lambda v:v['patches'][19].update(path='other.patch')),
]:
    v=copy.deepcopy(s);change(v);n=copy.deepcopy(i);n['expected_files']=v['expected_files']
    bad(label,lambda v=v,n=n:m.check_series_delta(v,n,target=m.MM_ORDER_TARGET))
for label,change in [
    ('runtime_changed',lambda v:v['runtime'].update(sha256='0'*64)),
    ('historical_host_relabelled',lambda v:v['mm_isolation']['host_proof'].update(report_sha256='0'*64)),
    ('historical_system_relabelled',lambda v:v['mm_isolation']['system_proof'].update(report_sha256='0'*64)),
    ('historical_fatal_relabelled',lambda v:v['fault_diagnostics'].update(report_sha256='0'*64)),
    ('baseline_changed',lambda v:v['mm_order']['baseline_inputs'].update(report_sha256='0'*64)),
]:
    n=copy.deepcopy(i);change(n);bad(label,lambda n=n:m.check_series_delta(s,n,target=m.MM_ORDER_TARGET))
context=(m.WORK/'lya-kernel'/m.MM_CONTEXT).read_text()
good('literal_two_block_stripback',lambda:m.strip_mm_order_additions(context))
for label,change in [
    ('one_barrier_missing',lambda x:x.replace(m.MM_ORDER_BLOCK,'',1)),
    ('third_barrier_added',lambda x:x+m.MM_ORDER_BLOCK),
    ('unconditional_guard',lambda x:x.replace('if (IS_ENABLED(CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE))','if (1)')),
    ('wrong_second_location',lambda x:x.replace(m.MM_ORDER_BLOCK+'\twrite_sysreg(ttbr0, ttbr0_el1);\n','\twrite_sysreg(ttbr0, ttbr0_el1);\n'+m.MM_ORDER_BLOCK)),
    ('cnp_changed',lambda x:x.replace('ttbr0 |= TTBR_CNP_BIT;','ttbr0 &= ~TTBR_CNP_BIT;')),
    ('other_context_statement_changed',lambda x:x.replace('post_ttbr_update_workaround();','post_ttbr_update_workaround_changed();')),
]: bad(label,lambda change=change:m.strip_mm_order_additions(change(context)))
raw=(ROOT/'artifacts/kernel-ack-usb-mm-trace-test-edb354aba21b/Image').read_bytes()
good('historical89_and26_retain_historical_hashes',lambda:m.check_mm_proofs(raw,i,d['historical_mm_observer']))
bad('historical26_not_accepted_as_new_context',lambda:m.check_mm_system_proof(i['mm_isolation']['system_proof'],d['sources']))
bad('historical89_not_accepted_as_new_context',lambda:m.check_mm_host_proof(i['mm_isolation']['host_proof'],d['sources']))
prior=(ROOT/'artifacts/kernel-ack-usb2-test-a0c9ef40a7eb/kernel.config').read_text().splitlines()
lines=(ROOT/'artifacts/kernel-ack-usb-mm-trace-test-edb354aba21b/kernel.config').read_text().splitlines()
good('unchanged_MM_trace_config_accepted',lambda:m.check_config_delta(lines,prior,target=m.MM_ORDER_TARGET))
bad('cnp_config_change_rejected',lambda:m.check_config_delta([l.replace('CONFIG_ARM64_CNP=y','# CONFIG_ARM64_CNP is not set') for l in lines],prior,target=m.MM_ORDER_TARGET))
if not a.structure_only:
    i['mm_order'].update(context_proof=ident(a.context_proof),system_proof=ident(a.system_proof))
    out=m.target_build(m.MM_ORDER_TARGET)
    i['build_outputs']={name:m.sha(out/name) for name in ['Image','Image.gz','vmlinux','System.map']}
    raw=(out/'Image').read_bytes()
    good('actual_new_context_proof',lambda:m.check_mm_order_context_proof(i['mm_order']['context_proof'],d,i['build_outputs']))
    good('actual_new26_system_proof',lambda:m.check_mm_system_proof(i['mm_order']['system_proof'],d['sources']))
    good('complete_inherited_and_new_proofs',lambda:m.check_mm_order_proofs(raw,i,d))
    proof=json.loads(a.context_proof.read_text())
    with tempfile.TemporaryDirectory(prefix='negative-',dir=HERE) as tmp:
        file=Path(tmp)/'proof.json'
        for label,change in [
            ('wrong_context_proof_status',lambda v:v.update(status='passed')),
            ('context_proof_claims_device',lambda v:v.update(no_device_actions=False)),
            ('context_proof_old_source',lambda v:v.update(context_source_sha256=m.HISTORICAL_CONTEXT_SHA256)),
            ('context_proof_other_hook_changed',lambda v:v['other_observer_sources'].update({m.MM_CORE:'0'*64})),
            ('context_proof_guard_disabled_changed',lambda v:v['host'].update(guard_disabled_sequence=m.MM_ORDER_ENABLED)),
            ('context_proof_cnp_missing',lambda v:v['host'].update(cnp_and_asid_matrix_verified=False)),
            ('context_proof_coverage_low',lambda v:v['host'].update(cases=11)),
            ('context_proof_compiled_order_wrong',lambda v:v['compiled'].update(actual_sequence=m.MM_ORDER_DISABLED)),
            ('context_proof_source_unbound',lambda v:v['compiled'].update(source_bound=False)),
            ('context_proof_wrong_Image',lambda v:v['compiled']['Image'].update(sha256='0'*64)),
            ('context_proof_wrong_disassembly',lambda v:v['compiled']['disassembly'].update(sha256='0'*64)),
        ]:
            n=copy.deepcopy(proof);change(n);file.write_text(json.dumps(n));identity=ident(file)
            bad(label,lambda identity=identity:m.check_mm_order_context_proof(identity,d,i['build_outputs']))
        n=copy.deepcopy(i);n['build_outputs']['Image']='0'*64
        bad('context_proof_different_candidate',lambda:m.check_mm_order_context_proof(i['mm_order']['context_proof'],d,n['build_outputs']))
report={'status':'passed_mm_order_preparation_structure_only' if a.structure_only else 'passed_mm_order_preparation_scope_and_negative_tests',
        'case_count':len(cases),'cases':cases,'preparer_sha256':m.sha(ROOT/'scripts/prepare_ack_usb_startup_test.py'),
        'test_script_sha256':m.sha(Path(__file__)),'no_device_actions':True,'no_artifacts_packaged':True,
        'new_context_and_system_proofs_tested':not a.structure_only}
(HERE/('structure-test-report.json' if a.structure_only else 'test-report.json')).write_text(json.dumps(report,indent=2)+'\n')
print(report['status'],len(cases))
