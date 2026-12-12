#!/usr/bin/env python3
"""Compare complete policy-test diagnostics with prior-image System-Ext inputs."""
from pathlib import Path
import json,subprocess,shlex,hashlib
from collections import Counter
root=Path(__file__).resolve().parents[1];android=root/'work/android';out=root/'work/keymint-software-test';baseline=out/'baseline'
import sys
sys.path.insert(0,str(root/'scripts'))
from check_image import Ext4
image=root/'artifacts/android17-system-2f69ba346cb1/system.img'
with image.open('rb') as stream:assert hashlib.file_digest(stream,'sha256').hexdigest()=='2f69ba346cb1b41833f2f7b705cbc45d5e7c41b4c6b7c5becada6e157e7b7f2c'
fs=Ext4(image,baseline)
for name in ['system_ext_sepolicy.cil','system_ext_file_contexts']:
 fs.dump('/system/system_ext/etc/selinux/'+name,baseline/name)
result=subprocess.check_output(['prebuilts/build-tools/linux-x86/bin/ninja','-f','out/gapps/combined-lineage_lya_gapps.ninja','-t','commands','out/gapps/target/product/lya/vendor/etc/selinux/precompiled_sepolicy'],cwd=android,text=True)
line=[s for s in result.splitlines() if s.startswith('out/gapps/host/linux-x86/bin/secilc ') and ' -o ' in s and 'precompiled_sepolicy_policy' in s][-1]
args=shlex.split(line.split(' && ')[0]);replacement=[]
for a in args:
 if a.endswith('/system_ext_sepolicy.cil'): replacement.append(str(baseline/'system_ext_sepolicy.cil'))
 else:replacement.append(a)
replacement[replacement.index('-o')+1]=str(baseline/'precompiled_sepolicy')
run=subprocess.run(replacement,cwd=android,capture_output=True,text=True)
(out/'baseline-compile.log').write_text(run.stdout+run.stderr);assert run.returncode==0
fcbase=root/'work/out-gapps/target/product/lya';tool=root/'work/out-gapps/host/linux-x86/bin/sepolicy_tests'
if not tool.exists():tool=root/'work/out-gapps/soong/.intermediates/system/sepolicy/tests/sepolicy_tests/linux_glibc_x86_64/sepolicy_tests'
context_root=root/'work/out-gapps/soong/.intermediates/system/sepolicy/contexts'
contexts=[]
for name in ['plat_file_contexts','vendor_file_contexts','system_ext_file_contexts','product_file_contexts','odm_file_contexts']:
 matches=list((context_root/name).rglob(name));assert len(matches)==1,(name,matches);contexts.append(matches[0])
logs={}
for name in ['baseline','current']:
 fcs=[baseline/'system_ext_file_contexts' if name=='baseline' and p.name=='system_ext_file_contexts' else p for p in contexts]
 policy=baseline/'precompiled_sepolicy' if name=='baseline' else fcbase/'vendor/etc/selinux/precompiled_sepolicy'
 command=[str(tool),*[x for p in fcs for x in ['-f',str(p)]],'-p',str(policy)]
 run=subprocess.run(command,capture_output=True,text=True);logs[name]=run.stdout+run.stderr
 (out/(name+'-policy-tests.log')).write_text(logs[name]);assert run.returncode==1,(name,run.returncode)
assert 'hal_fingerprint_oppo_compat' in logs['current'] and 'mtk_hal_mms_hwservice' in logs['current']
assert 'does not exist\nusage:' not in logs['current']
assert Counter(logs['baseline'].splitlines())==Counter(logs['current'].splitlines()),'New policy has different full-suite diagnostic content'
assert 'lya_ack_keymint_test' not in logs['current']
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
report={'status':'full_suite_failures_identical_to_prior_image_policy','baseline_image':'artifacts/android17-system-2f69ba346cb1/system.img','baseline_returncode':1,'current_returncode':1,'diagnostic_line_multisets_identical':True,'new_domain_named_in_failure':False,'baseline_compile_command':replacement,'inputs':{str(p.relative_to(root)):sha(p) for p in [Path(__file__).resolve(),baseline/'system_ext_sepolicy.cil',baseline/'system_ext_file_contexts',baseline/'precompiled_sepolicy',*[p for p in contexts],fcbase/'vendor/etc/selinux/precompiled_sepolicy',out/'baseline-policy-tests.log',out/'current-policy-tests.log']}}
(out/'policy-comparison.json').write_text(json.dumps(report,indent=2)+'\n');print('BASELINE_POLICY_FAILURES_IDENTICAL_NO_ADDITIONAL_DIAGNOSTICS')
