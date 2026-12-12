#!/usr/bin/env python3
"""Read-only no-LSE packaging gate positives and rejected evidence mutations."""
import argparse, copy, importlib.util, json, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[5]
HERE=ROOT/'work/kernel-ack-6.18/usb2-no-lse-preparation'
sys.path.insert(0,str(ROOT/'scripts'))
spec=importlib.util.spec_from_file_location('prep',ROOT/'scripts/prepare_ack_usb_startup_test.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
a=argparse.ArgumentParser();a.add_argument('--structure-only',action='store_true')
a.add_argument('--compiled-proof',type=Path,default=m.WORK/'usb2-no-lse/compiled-tests/report.json')
a.add_argument('--system-proof',type=Path,default=m.WORK/'usb2-no-lse-system/report.json')
args=a.parse_args();cases=[]
def good(name,call):
    call();cases.append({'name':name,'result':'accepted'})
def bad(name,call):
    try:call()
    except (RuntimeError,KeyError,ValueError):
        cases.append({'name':name,'result':'rejected'});return
    raise AssertionError('Invalid evidence accepted: '+name)
def identity(p):
    return {'report':str(p.resolve().relative_to(ROOT)),'report_sha256':m.sha(p)}
series=json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
bp=m.WORK/'usb2-no-cnp-boot/verification-inputs.json';base=json.loads(bp.read_text())
artifact=ROOT/'artifacts/kernel-ack-usb-no-cnp-test-4ea784d7fa1f/manifest.json'
i=copy.deepcopy(base);i['target']=m.NO_LSE_TARGET
i['no_lse']={'baseline_inputs':identity(bp),'baseline_preparation':identity(artifact)}
d=m.check_series_delta(series,i,target=m.NO_LSE_TARGET)
good('unchanged_series20_all73_sources',lambda:m.check_series_delta(series,i,target=m.NO_LSE_TARGET))
for name,change in [
    ('new_patch',lambda s:s['patches'].append(s['patches'][-1])),
    ('changed_patch20',lambda s:s['patches'][-1].update(sha256='0'*64)),
    ('changed_context',lambda s:s['expected_files'].update({m.MM_CONTEXT:'0'*64})),
    ('changed_CPU_state',lambda s:s['expected_files'].update({'arch/arm64/mm/proc.S':'0'*64})),
    ('changed_core',lambda s:s['expected_files'].update({m.MM_CORE:'0'*64})),
    ('changed_DT',lambda s:s['expected_files'].update({'arch/arm64/boot/dts/hisilicon/kirin980-lya-usb2.dts':'0'*64})),
    ('changed_copy',lambda s:s['copies'].update(extra='extra')),
    ('changed_generated',lambda s:s['generated_files'].update(extra='0'*64)),
]:
    s=copy.deepcopy(series);change(s);n=copy.deepcopy(i);n['expected_files']=s['expected_files']
    bad(name,lambda s=s,n=n:m.check_series_delta(s,n,target=m.NO_LSE_TARGET))
for name,change in [
    ('baseline_identity_changed',lambda n:n['no_lse']['baseline_inputs'].update(report_sha256='0'*64)),
    ('baseline_artifact_changed',lambda n:n['no_lse']['baseline_preparation'].update(report_sha256='0'*64)),
    ('runtime_changed',lambda n:n['runtime'].update(sha256='0'*64)),
    ('historical_no_cnp_relabelled',lambda n:n['no_cnp']['compiled_proof'].update(report_sha256='0'*64)),
    ('historical_context_relabelled',lambda n:n['mm_order']['context_proof'].update(report_sha256='0'*64)),
    ('historical_system_relabelled',lambda n:n['mm_order']['system_proof'].update(report_sha256='0'*64)),
    ('historical_host_relabelled',lambda n:n['mm_isolation']['host_proof'].update(report_sha256='0'*64)),
]:
    n=copy.deepcopy(i);change(n);bad(name,lambda n=n:m.check_series_delta(series,n,target=m.NO_LSE_TARGET))
prior=(artifact.parent/'kernel.config').read_text().splitlines()
lines=['# CONFIG_ARM64_USE_LSE_ATOMICS is not set' if line=='CONFIG_ARM64_USE_LSE_ATOMICS=y' else line for line in prior if line!='CONFIG_ARM64_LSE_ATOMICS=y']
good('only_both_LSE_disable_accepted',lambda:m.check_no_lse_config(lines,prior))
for name,change in [
    ('LSE_still_enabled',lambda x:prior),
    ('public_LSE_still_enabled',lambda x:[l.replace('# CONFIG_ARM64_USE_LSE_ATOMICS is not set','CONFIG_ARM64_USE_LSE_ATOMICS=y') for l in x]),
    ('derived_LSE_still_enabled',lambda x:x+['CONFIG_ARM64_LSE_ATOMICS=y']),
    ('duplicate_public_LSE_off',lambda x:x+['# CONFIG_ARM64_USE_LSE_ATOMICS is not set']),
    ('derived_LSE_off_comment_invented',lambda x:x+['# CONFIG_ARM64_LSE_ATOMICS is not set']),
    ('LSE_plus_CnP_change',lambda x:[l.replace('# CONFIG_ARM64_CNP is not set','CONFIG_ARM64_CNP=y') for l in x]),
    ('LSE_plus_CPU_change',lambda x:[l.replace('CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE=y','# CONFIG_HUAWEI_LYA_LEGACY_CPU_STATE is not set') for l in x]),
    ('LSE_plus_AFDBM_change',lambda x:[l.replace('# CONFIG_ARM64_HW_AFDBM is not set','CONFIG_ARM64_HW_AFDBM=y') for l in x]),
    ('LSE_plus_cmdline_change',lambda x:[l.replace('maxcpus=1','maxcpus=2') for l in x]),
    ('LSE_plus_CPIO_change',lambda x:[l.replace('CONFIG_INITRAMFS_SOURCE="','CONFIG_INITRAMFS_SOURCE="changed-') for l in x]),
]:bad(name,lambda change=change:m.check_no_lse_config(change(lines),prior))
raw=(artifact.parent/'Image').read_bytes()
good('historical_no_CnP_proofs_preserved',lambda:m.check_no_cnp_proofs(raw,base,d['historical_no_cnp']))
bad('historical_LSE_on_system_not_new_LSE_off_proof',lambda:m.check_no_lse_system_proof(i['no_cnp']['system_proof'],i,d['sources']))
if not args.structure_only:
    i['no_lse'].update(compiled_proof=identity(args.compiled_proof),system_proof=identity(args.system_proof))
    out=m.target_build(m.NO_LSE_TARGET);i['build_outputs']={n:m.sha(out/n) for n in ['Image','Image.gz','vmlinux','System.map']}
    raw=(out/'Image').read_bytes()
    good('actual_new_compiled_proof',lambda:m.check_no_lse_compiled_proof(i['no_lse']['compiled_proof'],i,d))
    good('actual_fresh_LSE_off_26_system_proof',lambda:m.check_no_lse_system_proof(i['no_lse']['system_proof'],i,d['sources']))
    good('complete_historical_and_new_proofs',lambda:m.check_no_lse_proofs(raw,i,d))
    proof=json.loads(args.compiled_proof.read_text())
    with tempfile.TemporaryDirectory(prefix='negative-',dir=HERE) as temp:
        path=Path(temp)/'proof.json'
        for name,change in [
            ('compiled_status_wrong',lambda p:p.update(status='passed')),
            ('compiled_source_wrong',lambda p:p['source_hashes'].update({m.MM_CONTEXT:'0'*64})),
            ('compiled_old_host_relabelled',lambda p:p['inherited_host_proof'].update(report_sha256='0'*64)),
            ('compiled_LSE_still_enabled',lambda p:p['compiled'].update(lse_disabled=False)),
            ('compiled_public_LSE_still_enabled',lambda p:p['compiled'].update(use_lse_atomics_disabled=False)),
            ('compiled_LSE_delta_extra',lambda p:p['compiled'].update(configuration_delta_only_two_lse_symbols=False)),
            ('compiled_LL_SC_not_verified',lambda p:p['compiled'].update(pte_clear_llsc_verified=False)),
            ('compiled_LSE_alternative_present',lambda p:p['compiled'].update(pte_clear_lse_alternative_absent=False)),
            ('compiled_global_LSE_alternative_present',lambda p:p['compiled'].update(all_kernel_lse_capability_alternatives_absent=False)),
            ('compiled_PTE_evidence_changed',lambda p:p['compiled']['pte_clear_disassembly'].update(sha256='0'*64)),
            ('compiled_alt_evidence_changed',lambda p:p['compiled']['alternatives_audit'].update(sha256='0'*64)),
            ('compiled_no_CnP_inheritance_changed',lambda p:p['inherited_no_cnp_proof'].update(report_sha256='0'*64)),
            ('compiled_CNP_still_enabled',lambda p:p['compiled'].update(cnp_disabled=False)),
            ('compiled_CNP_insertion_unknown',lambda p:p['compiled'].update(cnp_insertion_absent=False)),
            ('compiled_observers_changed',lambda p:p['compiled'].update(observers_preserved=False)),
            ('compiled_ASID_not_preserved',lambda p:p['compiled'].update(ttbr0_pgd_and_ttbr1_asid_preserved=False)),
            ('compiled_ISB_order_wrong',lambda p:p['compiled'].update(actual_sequence=m.MM_ORDER_DISABLED)),
            ('compiled_source_unbound',lambda p:p['compiled'].update(source_bound=False)),
            ('compiled_Image_hash_wrong',lambda p:p['compiled']['Image'].update(sha256='0'*64)),
            ('compiled_disassembly_changed',lambda p:p['compiled']['disassembly'].update(sha256='0'*64)),
        ]:
            v=copy.deepcopy(proof);change(v);path.write_text(json.dumps(v));ident=identity(path)
            bad(name,lambda ident=ident:m.check_no_lse_compiled_proof(ident,i,d))
        n=copy.deepcopy(i);n['build_outputs']['Image']='0'*64
        bad('compiled_different_candidate',lambda:m.check_no_lse_compiled_proof(i['no_lse']['compiled_proof'],n,d))
report={'status':'passed_no_lse_preparation_structure_only' if args.structure_only else 'passed_no_lse_preparation_scope_and_negative_tests',
        'case_count':len(cases),'cases':cases,'preparer_sha256':m.sha(ROOT/'scripts/prepare_ack_usb_startup_test.py'),
        'test_script_sha256':m.sha(Path(__file__)),'no_device_actions':True,'no_artifacts_packaged':True,
        'new_compiled_and_system_proofs_tested':not args.structure_only}
(HERE/('structure-test-report.json' if args.structure_only else 'test-report.json')).write_text(json.dumps(report,indent=2)+'\n')
print(report['status'],len(cases))
