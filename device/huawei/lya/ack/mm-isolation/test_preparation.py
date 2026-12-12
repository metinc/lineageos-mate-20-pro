#!/usr/bin/env python3
"""Read-only validation gates; generated proof mutations stay under preparation/."""
import copy,hashlib,importlib.util,json,tempfile,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[5]
sys.path.insert(0,str(ROOT/'scripts'))
here=ROOT/'work/kernel-ack-6.18/usb2-mm-trace/preparation-tests'
here.mkdir(parents=True,exist_ok=True)
spec=importlib.util.spec_from_file_location('mm_prep',ROOT/'scripts/prepare_ack_usb_startup_test.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
cases=[]
def good(name,call):
 call();cases.append({'name':name,'result':'accepted'})
def bad(name,call):
 try:call()
 except (RuntimeError,KeyError,ValueError):cases.append({'name':name,'result':'rejected'});return
 raise AssertionError('Invalid input accepted: '+name)
series=json.loads((m.ROOT/'patches/kernel-ack/series.json').read_text())
base=m.WORK/'usb2-fault-boot/verification-inputs.json';b=json.loads(base.read_text())
i={'target':m.MM_TARGET,'expected_files':series['expected_files'],'runtime':b['runtime'],'fault_diagnostics':b['fault_diagnostics'],'mm_isolation':{'baseline_inputs':{'report':str(base.relative_to(m.ROOT)),'report_sha256':m.sha(base)}}}
good('actual73-source_series',lambda:m.check_series_delta(series,i,target=m.MM_TARGET))
d=m.check_series_delta(series,i,target=m.MM_TARGET)
for label,change in [
 ('extra_patch',lambda s:s['patches'].append(s['patches'][-1])),
 ('changed_old_patch',lambda s:s['patches'][0].update(sha256='0'*64)),
 ('changed_copy',lambda s:s['copies'].update({'extra':'extra'})),
 ('changed_generated',lambda s:s['generated_files'].update(extra='0'*64)),
 ('extra_source',lambda s:s['expected_files'].update(extra='0'*64)),
 ('missing_source',lambda s:s['expected_files'].pop(m.MM_HEADER)),
 ('unrelated_source_change',lambda s:s['expected_files'].update({'arch/arm64/mm/proc.S':'0'*64})),
 ('wrong_patch19',lambda s:s['patches'][-1].update(path='patches/kernel-ack/other.patch')),
]:
 s=copy.deepcopy(series);change(s);n=copy.deepcopy(i);n['expected_files']=s['expected_files'];bad(label,lambda s=s,n=n:m.check_series_delta(s,n,target=m.MM_TARGET))
for label,change in [
 ('runtime_change',lambda n:n['runtime'].update(sha256='0'*64)),
 ('fatal_proof_change',lambda n:n['fault_diagnostics'].update(report_sha256='0'*64)),
 ('baseline_identity_change',lambda n:n['mm_isolation']['baseline_inputs'].update(report_sha256='0'*64)),
]:
 n=copy.deepcopy(i);change(n);bad(label,lambda n=n:m.check_series_delta(series,n,target=m.MM_TARGET))
patch=(m.ROOT/m.MM_PATCH).read_text();good('actual_patch19_scope',lambda:m.check_mm_patch_scope(patch))
for label,change in [
 ('extra_file_header',lambda s:s+'\n--- a/extra\n+++ b/extra\n'),
 ('duplicate_file_header',lambda s:s+'\n+++ b/'+m.MM_CORE+'\n'),
 ('deleted_file_header',lambda s:s.replace('+++ b/'+m.MM_CORE,'+++ /dev/null')),
 ('wrong_new_file_origin',lambda s:s.replace('--- /dev/null','--- a/extra',1)),
]:bad(label,lambda change=change:m.check_mm_patch_scope(change(patch)))
newfault=(m.WORK/'lya-kernel'/m.FAULT_SOURCE).read_text()
good('exact_historical_fatal_body',lambda:m.require(hashlib.sha256(m.strip_mm_fault_additions(newfault).encode()).hexdigest()==m.HISTORICAL_FAULT_SHA256,'body changed'))
for label,change in [('missing_dump',lambda s:s.replace('\tlya_mm_iso_dump();\n','')),('duplicate_dump',lambda s:s.replace('\tlya_mm_iso_dump();\n','\tlya_mm_iso_dump();\n\tlya_mm_iso_dump();\n')),('changed_old_body',lambda s:s.replace('LYA FATAL EL0','ALTERED FATAL EL0'))]:
 bad(label,lambda change=change:m.require(hashlib.sha256(m.strip_mm_fault_additions(change(newfault)).encode()).hexdigest()==m.HISTORICAL_FAULT_SHA256,'body changed'))
raw=(m.ROOT/'artifacts/kernel-ack-usb-fault-test-65473d3c7521/Image').read_bytes()
good('historical_helper_proof_explicit_scope',lambda:m.check_fault_proof(raw,i,d['historical_fatal_observer']))
wrong=copy.deepcopy(d['historical_fatal_observer']);wrong['source_sha256']=d['sources'][m.FAULT_SOURCE]
bad('old_helper_proof_not_relabelled_new_source',lambda:m.check_fault_proof(raw,i,wrong))
prior=(m.ROOT/'artifacts/kernel-ack-usb2-test-a0c9ef40a7eb/kernel.config').read_text().splitlines()
lines=(m.ROOT/'artifacts/kernel-ack-usb-fault-test-65473d3c7521/kernel.config').read_text().splitlines()
good('exact_fault_config_no_new_policy',lambda:m.check_config_delta(lines,prior,target=m.MM_TARGET))
for label,change in [('extra_cmdline',lambda x:[l.replace('maxcpus=1','maxcpus=2') for l in x]),('AFDBM_enable',lambda x:[l.replace('# CONFIG_ARM64_HW_AFDBM is not set','CONFIG_ARM64_HW_AFDBM=y') for l in x]),('missing_exception_trace',lambda x:[l for l in x if l!='CONFIG_SYSCTL_EXCEPTION_TRACE=y'])]:bad(label,lambda change=change:m.check_config_delta(change(lines),prior,target=m.MM_TARGET))
host_path=m.ROOT/'reports/kernel-ack-usb2-mm-trace-host-tests.json'
host=json.loads(host_path.read_text());host_id={'report':str(host_path.relative_to(m.ROOT)),'report_sha256':m.sha(host_path),'test_root':'device/huawei/lya/ack/mm-isolation'}
good('actual_tracked_host_proof',lambda:m.check_mm_host_proof(host_id,d['sources']))
with tempfile.TemporaryDirectory(prefix='negative-',dir=here) as temp:
 p=Path(temp)/'mutated-report.json'
 def identity(proof,**extras):
  p.write_text(json.dumps(proof));return {'report':str(p.relative_to(m.ROOT)),'report_sha256':m.sha(p),**extras}
 for label,change in [
  ('host_wrong_core',lambda h:h.update(source_sha256='0'*64)),
  ('host_wrong_header',lambda h:h.update(header_sha256='0'*64)),
  ('host_missing_sanitizer',lambda h:h.update(sanitizers=['address'])),
  ('host_low_coverage',lambda h:h.update(explicit_assertions=88)),
  ('host_guard_missing',lambda h:h.update(disabled_config_stubs_compile_and_run=False)),
  ('host_wrong_hook',lambda h:h['integration_files'].update({'kernel/fork.c':'0'*64})),
  ('host_outside_test_root',lambda h:h['test_inputs'].update({'../../outside':'0'*64})),
 ]:
  h=copy.deepcopy(host);change(h);pid=identity(h,test_root=host_id['test_root']);bad(label,lambda pid=pid:m.check_mm_host_proof(pid,d['sources']))
 for label,proof in [
  ('system_wrong_status',{'status':'passed'}),
  ('system_wrong_scope',{'status':'passed_mm_isolation_system_trace','scope':'candidate_image_booted'}),
  ('system_wrong_sources',{'status':'passed_mm_isolation_system_trace','scope':'isolated_virt_kernel_exact_eight_source_files','source_hashes':{}}),
  ('system_hardware_claim',{'status':'passed_mm_isolation_system_trace','scope':'isolated_virt_kernel_exact_eight_source_files','source_hashes':d['sources'],'physical_device_used':True}),
 ]:
  pid=identity(proof);bad(label,lambda pid=pid:m.check_mm_system_proof(pid,d['sources']))
system_path=m.WORK/'mm-isolation-prototype/tests/system/report.json'
system=json.loads(system_path.read_text());system_id={'report':str(system_path.relative_to(m.ROOT)),'report_sha256':m.sha(system_path)}
good('genuine_system_proof_all26_checks',lambda:m.check_mm_system_proof(system_id,d['sources']))
with tempfile.TemporaryDirectory(prefix='negative-system-',dir=here) as temp:
 p=Path(temp)/'mutated-report.json'
 for label,change in [
  ('system_new_completion_check_false',lambda s:s['checks'].update(clean_qemu_completion=False)),
  ('system_new_asid_check_false',lambda s:s['checks'].update(context_id_matches_ttbr1_asid=False)),
  ('system_nonzero_exit',lambda s:s['run'].update(qemu_returncode=1)),
  ('system_forced_termination',lambda s:s['run'].update(termination='timeout')),
  ('system_wrong_kernel_command',lambda s:s['run']['command'].__setitem__(s['run']['command'].index('-kernel')+1,'/tmp/otherImage')),
  ('system_log_changed',lambda s:s['run'].update(log_sha256='0'*64)),
  ('system_record_overflow',lambda s:s['decoded_records'][0].update(slot=24)),
  ('system_live_word_change',lambda s:s['live_snapshots']['parent']['words'].__setitem__(0,0)),
  ('system_check_missing',lambda s:s['checks'].pop('fork_parent_write_protected')),
  ('system_reanalysis_original_changed',lambda s:s['saved_log_reanalysis']['original_report'].update(sha256='0'*64)),
  ('system_reanalysis_new_execution',lambda s:s['saved_log_reanalysis'].update(no_new_guest_execution=False)),
 ]:
  n=copy.deepcopy(system);change(n);p.write_text(json.dumps(n));identity={'report':str(p.relative_to(m.ROOT)),'report_sha256':m.sha(p)}
  bad(label,lambda identity=identity:m.check_mm_system_proof(identity,d['sources']))
report={'status':'passed_preparation_scope_and_negative_tests','cases':cases,'case_count':len(cases),'preparer_sha256':m.sha(ROOT/'scripts/prepare_ack_usb_startup_test.py'),'test_script_sha256':m.sha(Path(__file__)),'no_artifacts_packaged':True,'no_device_actions':True,'system_positive_gate':'passed genuine26-check system proof; no synthetic success claimed','system_proof_identity':system_id}
(here/'test-report.json').write_text(json.dumps(report,indent=2)+'\n')
print('Passed',len(cases),'positive/negative gate checks')
