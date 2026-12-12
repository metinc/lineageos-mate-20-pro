#!/usr/bin/env python3
"""Check the installed rebind preparer with actual artifacts and rejected mutations."""
from pathlib import Path
import importlib.util,sys,json,hashlib,copy,tempfile,contextlib
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/'scripts/ack_geometry.py').exists())
sys.path.insert(0,str(ROOT/'scripts'))
PREPARER=ROOT/'scripts/prepare_ack_usb_startup_test.py'
TEST_WORK=ROOT/'work/kernel-ack-6.18/usb2-rebind-preparation-installed'
TEST_WORK.mkdir(parents=True,exist_ok=True)
REPORT=ROOT/'reports/kernel-ack-usb2-rebind-preparation-tests.json'
spec=importlib.util.spec_from_file_location('candidate_preparer',PREPARER);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def ident(p):return {'report':str(p.relative_to(ROOT)),'report_sha256':sha(p)}
base=ROOT/'work/kernel-ack-6.18/usb2-no-lse-boot/verification-inputs.json'
baseman=ROOT/'artifacts/kernel-ack-usb-no-lse-test-16fe0cae8d0f/manifest.json'
newman=ROOT/'artifacts/ack-usb-rebind-initramfs-bc37bc6b9e4e-9f9592a17d3c/manifest.json'
nm=json.loads(newman.read_text());cpio=ROOT/nm['cpio'];payload=cpio.read_bytes()
inputs=json.loads(base.read_text());inputs.update(target=m.REBIND_TARGET,rebind={'baseline_inputs':ident(base),'baseline_preparation':ident(baseman),'builder_tests':ident(ROOT/'reports/kernel-ack-usb2-rebind-builder-tests.json')},rebind_runtime={'manifest':str(newman.relative_to(ROOT)),'manifest_sha256':sha(newman),'path':str(cpio.relative_to(ROOT)),'sha256':sha(cpio)})
inputs['rebind']['compiled_proof']=ident(ROOT/'reports/kernel-ack-usb2-rebind-compiled-tests.json')
inputs['build_outputs']={name:sha(ROOT/'work/kernel-ack-6.18/bazel-bin/devices/huawei/lya/lya_usb2_rebind'/name) for name in ['Image','Image.gz','vmlinux','System.map']}
series=json.loads((ROOT/'patches/kernel-ack/series.json').read_text());inputs['series_sha256']=sha(ROOT/'patches/kernel-ack/series.json')
cases=[]
def run(name,fn,accept=False):
 try:fn()
 except (AssertionError,ValueError,RuntimeError,SystemExit,KeyError) as e:
  if accept:raise
  cases.append({'name':name,'expected':'reject','passed':True});return
 if not accept:raise AssertionError('accepted forbidden '+name)
 cases.append({'name':name,'expected':'accept','passed':True})
run('actual_series_only_fourth_archive',lambda:m.check_rebind_series_delta(series,inputs),True)
run('actual_runtime_57_entries_source_and_real_usb_proofs',lambda:m.check_rebind_runtime(b'newimage'+payload,inputs),True)
diag=m.check_rebind_series_delta(series,inputs)
run('historical_no_lse_proofs_preserve_original_scope',lambda:m.check_rebind_proofs(b'newimage'+payload,inputs,diag),True)
for key in ['runtime','fault_diagnostics','mm_isolation','mm_order','no_cnp','no_lse']:
 bad=copy.deepcopy(inputs);bad[key]={}
 run('historical_'+key+'_not_relabelled',lambda bad=bad:m.check_rebind_series_delta(series,bad))
for key in ['patches','copies','expected_files','generated_files']:
 bad=copy.deepcopy(series)
 if isinstance(bad[key],list):bad[key]=bad[key][:-1]
 else:bad[key].pop(next(iter(bad[key])))
 run('series_'+key+'_cannot_change',lambda bad=bad:m.check_rebind_series_delta(bad,inputs))
run('new_archive_not_embedded',lambda:m.check_rebind_runtime(b'empty',inputs))
run('new_archive_not_duplicated',lambda:m.check_rebind_runtime(payload+payload,inputs))
oldi=inputs['runtime'];oldm=json.loads((ROOT/oldi['manifest']).read_text());oldp=(ROOT/oldi['path']).read_bytes()
run('old_archive_not_also_embedded',lambda:m.check_rebind_runtime(payload+oldp,inputs))
# Independently alter raw fields that entry-mode/content comparisons do not cover.
rows,_=m.rebind_raw_records(payload)
for name in ['init','sbin/lya-usb-init']:
 row=next(r for r in rows if r[0]==name);start=payload.index(row[3]);
 for field in [0,1,2,3,4,5,7,8,9,10,12]:
  bad=bytearray(payload);offset=start+6+field*8;bad[offset:offset+8]=f'{int(bad[offset:offset+8],16)^1:08x}'.encode()
  run('raw_'+name.replace('/','_')+'_field'+str(field),lambda bad=bytes(bad):m.check_rebind_archive_delta(oldp,bad,oldm,nm))
for name in ['init','adb_keys','system/bin/adbd','etc/lya-udc','sbin/lya-usb-init']:
 row=next(r for r in rows if r[0]==name);start=payload.index(row[3]);offset=start+len(row[2]);bad=bytearray(payload);bad[offset]^=1
 run('payload_'+name.replace('/','_'),lambda bad=bytes(bad):m.check_rebind_archive_delta(oldp,bad,oldm,nm))
run('raw_trailing_padding_preserved',lambda:m.check_rebind_archive_delta(oldp,payload+b'\0'*4,oldm,nm))
# Self-consistent modified manifest pins still cannot relax required gates.
with tempfile.TemporaryDirectory(dir=TEST_WORK,prefix='cases-') as tmp:
 temp=Path(tmp)/'manifest.json'
 mutations=[('dummy_hash_scope',lambda d:d.update(disposable_dummy_archive_hashed=False)),('dummy',lambda d:d.update(dummy_test_only=True)),('auth',lambda d:d.update(authentication_disabled=True)),('tcp',lambda d:d.update(tcp_fallback_allowed=True)),('phoneclaim',lambda d:d.update(phone_reconnect_verified=True)),('key',lambda d:d['public_key'].update(sha256='0'*64)),('oldidentity',lambda d:d['historical_artifact']['cpio'].update(sha256='0'*64)),('supervisor_scope',lambda d:d['supervisor'].update(byte_identical_to_original=True)),('supervisor_hash',lambda d:d['supervisor'].update(sha256='0'*64)),('sourcehash',lambda d:d['supervisor']['source'].update(sha256='0'*64)),('helperhash',lambda d:d['supervisor']['helper'].update(sha256='0'*64)),('hostidentity',lambda d:d['host_evidence'].update(sha256='0'*64)),('systemidentity',lambda d:d['system_evidence'].update(sha256='0'*64)),('buildidentity',lambda d:d['production_build'].update(sha256='0'*64))]
 for name,mutate in mutations:
  data=copy.deepcopy(nm);mutate(data);temp.write_text(json.dumps(data));bad=copy.deepcopy(inputs);bad['rebind_runtime'].update(manifest=str(temp.relative_to(ROOT)),manifest_sha256=sha(temp));run(name,lambda bad=bad:m.check_rebind_runtime(payload,bad))
# Candidate-bound compiled evidence must not be relabelled or partially successful.
proof_path=ROOT/'reports/kernel-ack-usb2-rebind-compiled-tests.json';proof=json.loads(proof_path.read_text())
run('actual_candidate_compiled_proof',lambda:m.check_rebind_compiled_proof(inputs),True)
with tempfile.TemporaryDirectory(dir=TEST_WORK,prefix='proof-cases-') as tmp:
 temp=Path(tmp)/'proof.json'
 mutations=[(key,lambda d,key=key:d['checks'].update({key:False})) for key in proof['checks']]
 mutations += [('wrong_Image',lambda d:d['compiled']['Image'].update(sha256='0'*64)),('wrong_runtime',lambda d:d['runtime']['cpio'].update(sha256='0'*64)),('wrong_sources',lambda d:d['source_hashes'].pop(next(iter(d['source_hashes'])))),('wrong_sequence',lambda d:d['compiled'].update(actual_sequence=['TTBR0','TTBR1','TTBR0','ISB'])),('wrong_LSE',lambda d:d['compiled'].update(lse_alternative_entries=1)),('wrong_baseline',lambda d:d['baseline']['manifest'].update(sha256='0'*64))]
 for name,mutate in mutations:
  data=copy.deepcopy(proof);mutate(data);temp.write_text(json.dumps(data));bad=copy.deepcopy(inputs);bad['rebind']['compiled_proof']=ident(temp);run('compiled_'+name,lambda bad=bad:m.check_rebind_compiled_proof(bad))
prior=(ROOT/'artifacts/kernel-ack-usb-no-lse-test-16fe0cae8d0f/kernel.config').read_text().splitlines()
new=[line.replace('usr/lya-usb-startup-initramfs.cpio','usr/lya-usb-rebind-initramfs.cpio') for line in prior]
run('exact_config_one_path',lambda:m.check_rebind_config(new,prior),True)
for name,bad in [('cnp',[line.replace('# CONFIG_ARM64_CNP is not set','CONFIG_ARM64_CNP=y') for line in new]),('lse',[line.replace('# CONFIG_ARM64_USE_LSE_ATOMICS is not set','CONFIG_ARM64_USE_LSE_ATOMICS=y') for line in new]),('cmdline',[line+'x' if line.startswith('CONFIG_CMDLINE=') else line for line in new]),('old_cpio',prior)]:run('config_'+name,lambda bad=bad:m.check_rebind_config(bad,prior))
report={'status':'passed_rebind_candidate_preparation_gates','case_count':len(cases),'cases':cases,'preparer':{'path':str(PREPARER.relative_to(ROOT)),'sha256':sha(PREPARER)},'test_script':{'path':str(Path(__file__).resolve().relative_to(ROOT)),'sha256':sha(Path(__file__).resolve())},'inputs':{'baseline':ident(base),'baseline_preparation':ident(baseman),'new_manifest':ident(newman)},'no_device_actions':True,'no_new_kernel_or_guest_execution':True}
REPORT.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({'status':report['status'],'cases':len(cases),'sha256':sha(REPORT)}))
