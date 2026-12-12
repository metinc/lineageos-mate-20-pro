#!/usr/bin/env python3
"""Genuine dummy-HCD reconnect/re-authentication, same prior runtime-test kernel."""
import hashlib,importlib.util,json,re,subprocess,time
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/'scripts/prepare_ack_usb_initramfs.py').is_file())
WORK=ROOT/'work/kernel-ack-6.18/usb-rebind-reproducible'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
source=ROOT/'device/huawei/lya/ack/runtime/test_startup_boot.py'
spec=importlib.util.spec_from_file_location('old_runner',source);old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
pin=json.loads((WORK/'dummy-artifact.json').read_text());cpio=ROOT/pin['cpio'];manifest=json.loads((ROOT/pin['manifest']).read_text())
assert sha(cpio)==pin['sha256']==manifest['cpio_sha256'] and manifest['dummy_test_only'] and not manifest['physical_device_allowed'] and manifest['exact_udc']=='dummy_udc.0'
for path,digest in manifest['source_hashes'].items():assert sha(ROOT/path)==digest,path
prior=ROOT/'work/kernel-ack-6.18/usb-startup-userspace/qemu-startup-03.json';previous=json.loads(prior.read_text());argv=list(previous['argv']);kernel=Path(argv[argv.index('-kernel')+1]);assert sha(kernel)==previous['kernel_sha256'];argv[argv.index('-initrd')+1]=str(cpio)
def inspect(text):
 checks=old.inspect(text)
 checks.update(rebind_rounds=sorted({int(n) for n in re.findall(r'LYA_USB_TEST REBIND_ROUND (\d+) ROOT_SHELL',text)}),
  authenticated_rounds=sorted({int(n) for n in re.findall(r'LYA_USB_TEST REBIND_ROUND (\d+) AUTHENTICATED',text)}),
  verified_rebind_count=max([0]+[int(n) for n in re.findall(r'FunctionFS UDC binding restored; reconnect=(\d+)',text)]),
  reset_successes=sorted({int(n) for n in re.findall(r'LYA_USB_TEST REBIND_RESET_SUCCEEDED (\d+)',text)}),
  stable_rebind_completions=sorted({int(n) for n in re.findall(r'LYA_USB_TEST REBIND_COMPLETED (\d+) real-counter stable-configured-1000ms',text)}),
  initial_daemons=sorted(set(re.findall(r'adbd pid=(\d+) attempt=(\d+)',text))),
  reconnect_and_bus_reset='REBIND_TEST PASS six authenticated sessions five host USB resets' in text)
 checks['all_rebind_checks']=checks['reset_successes']==list(range(1,6)) and checks['stable_rebind_completions']==list(range(1,6)) and checks['rebind_rounds']==list(range(1,7)) and checks['authenticated_rounds']==list(range(1,7)) and checks['verified_rebind_count']>=5 and len(checks['initial_daemons'])==1 and checks['initial_daemons'][0][1]=='1' and checks['reconnect_and_bus_reset']
 return checks
stamp=time.strftime('%Y%m%dT%H%M%SZ',time.gmtime());directory=WORK/'system-tests'/stamp;directory.mkdir(parents=True,exist_ok=False);log=directory/'boot.log';result='timeout'
start=time.monotonic()
with log.open('wb') as stream:
 process=subprocess.Popen(argv,stdout=stream,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL)
 try:
  while process.poll() is None and time.monotonic()-start<120:
   time.sleep(.25);checks=inspect(log.read_text(errors='replace'))
   if checks['explicit_failure']:result='failed';break
   if all(checks[k] for k in ['authentication_proof_complete','pid1_preserved','watchdog_observed','watchdog_complete','watchdog_reaped','watchdog_proc_diagnostics_verified','missing_console_confirmed','all_rebind_checks']):result='passed';break
 finally:
  if process.poll() is None:process.terminate()
  try:process.wait(timeout=5)
  except subprocess.TimeoutExpired:process.kill();process.wait(timeout=5)
checks=inspect(log.read_text(errors='replace'))
report={'status':result,'scope':'unchanged_runtime_test_kernel_genuine_dummy_hcd_reconnect_and_reauthentication','argv':argv,'kernel_sha256':sha(kernel),'cpio':str(cpio.relative_to(ROOT)),'cpio_sha256':sha(cpio),'manifest_sha256':sha(ROOT/pin['manifest']),'runner_sha256':sha(Path(__file__)),'historical_runner':{'path':str(source.relative_to(ROOT)),'sha256':sha(source)},'baseline_runtime_test':{'path':str(prior.relative_to(ROOT)),'sha256':sha(prior)},'source_hashes':manifest['source_hashes'],'log':str(log.relative_to(ROOT)),'log_sha256':sha(log),'duration_seconds':time.monotonic()-start,'qemu_returncode':process.returncode,'termination':'host_stopped_after_check_result','physical_device_used':False,'test_credentials_only':True,'same_prior_kernel':True,'recovery_elf_and_static_wrapper_unchanged':manifest['recovery_elf_and_static_wrapper_unchanged'],'checks':checks,'limits':['QEMU dummy HCD does not prove real Kirin disconnect/reconnect.','No new production archive or hardware image is created by this trial.','The kernel is the frozen prior runtime-test kernel, not the physical no-LSE candidate.']}
(directory/'report.json').write_text(json.dumps(report,indent=2)+'\n');(WORK/'system-report.json').write_text(json.dumps(report,indent=2)+'\n')
(ROOT/'reports/kernel-ack-usb-rebind-repro-system-tests.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':result,'directory':str(directory),'checks':checks},indent=2))
if result!='passed':print(log.read_text(errors='replace')[-10000:]);raise SystemExit(1)
