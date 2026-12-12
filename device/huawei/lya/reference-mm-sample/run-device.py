#!/usr/bin/env python3
"""Sample the verified reference module and unload it in the same root shell."""
import datetime
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
from lya_local import REFERENCE_SERIAL as SERIAL
BOOT = '8ee8b4ca-e393-4c25-893d-d286697e5bc4'
KERNEL = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
build = json.loads((HERE/'report.json').read_text())
assert build['status'] == 'signed_reference_mm_sampler_checks_passed'
assert all(build[k] is True for k in ['signature_verified', 'certificate_in_exact_reference_kernel',
                                      'reference_trees_metadata_unchanged', 'protected_inputs_unchanged',
                                      'no_msr_hvc_smc_tlbi_cache_or_control_barriers'])
module = ROOT/build['signed_module']
assert sha(module) == build['signed_module_sha256']
assert sha(HERE/'lya_reference_mm_sample.c') == build['module_source_sha256']
host = json.loads((HERE/'host-tests/report.json').read_text())
assert host['status'].startswith('passed')
assert host['source_sha256'] == build['module_source_sha256']
out = HERE/'device'
out.mkdir(exist_ok=False)
remote = '/data/local/tmp/lya_reference_mm_sample.ko'
subprocess.run(['adb', '-s', SERIAL, 'push', str(module), remote], check=True, timeout=30)
script = f'''set -e
[ "$(getprop ro.serialno)" = {SERIAL} ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = {BOOT} ]
[ "$(getenforce)" = Enforcing ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {KERNEL} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {RAMDISK} ]
[ "$(sha256sum {remote} | cut -d ' ' -f 1)" = {build['signed_module_sha256']} ]
[ ! -e /proc/lya_reference_mm ]
echo LYA_REFERENCE_STATE_BEFORE
cat /proc/sys/kernel/random/boot_id /proc/sys/kernel/tainted
cat /sys/devices/system/cpu/online
dmesg > /data/local/tmp/lya_reference_mm_dmesg_before.txt
lya_mm_loaded=0
lya_mm_cleanup() {{
    if [ "$lya_mm_loaded" = 1 ]; then
        rmmod lya_reference_mm_sample
    fi
}}
trap lya_mm_cleanup EXIT
insmod {remote}
lya_mm_loaded=1
echo LYA_REFERENCE_SAMPLE_cpu0_first
taskset 1 cat /proc/lya_reference_mm
echo LYA_REFERENCE_SAMPLE_cpu0_second
taskset 1 cat /proc/lya_reference_mm
echo LYA_REFERENCE_SAMPLE_cpu1_first
taskset 2 cat /proc/lya_reference_mm
echo LYA_REFERENCE_SAMPLE_cpu1_second
taskset 2 cat /proc/lya_reference_mm
rmmod lya_reference_mm_sample
lya_mm_loaded=0
[ ! -e /proc/lya_reference_mm ]
echo LYA_REFERENCE_STATE_AFTER
cat /proc/sys/kernel/random/boot_id /proc/sys/kernel/tainted
getprop sys.boot_completed
getenforce
sha256sum /dev/block/sdd40 /dev/block/sdd42
echo LYA_REFERENCE_MODULE_REMOVED
'''
(out/'capture.sh').write_text(script)
run = subprocess.run(['adb', '-s', SERIAL, 'shell', '-T', 'su', '-c', 'sh'],
                     input=script, text=True, capture_output=True, timeout=60)
raw = run.stdout+run.stderr
(out/'capture.txt').write_text(raw)
print(raw, flush=True)
samples = {}
for match in re.finditer(r'LYA_REFERENCE_SAMPLE_(\w+)\n(.*?)(?=LYA_REFERENCE_SAMPLE_|LYA_REFERENCE_STATE_AFTER|\Z)', raw, re.S):
    block = match[2]
    values = {k: int(v, 16) for k, v in re.findall(
        r'\b(mm|pgd_phys|context_before|context_after|CurrentEL|TTBR0_EL1|TTBR1_EL1|TCR_EL1|SCTLR_EL1|CONTEXTIDR_EL1|MIDR_EL1|ID_AA64MMFR0_EL1|ID_AA64MMFR2_EL1)=([0-9a-f]{16})', block)}
    values.update({k: int(v) for k, v in re.findall(r'\b(pid|tgid|cpu|stable)=(\d+)', block)})
    values['context_asid'] = values['context_before'] & 65535
    values['observed_ttbr1_asid'] = values['TTBR1_EL1'] >> 48
    values['asid_matches'] = values['context_asid'] == values['observed_ttbr1_asid']
    samples[match[1]] = values
checks = {
    'capture_completed': run.returncode == 0,
    'all_four_samples': set(samples) == {'cpu0_first', 'cpu0_second', 'cpu1_first', 'cpu1_second'},
    'distinct_readers': len({s['pid'] for s in samples.values()}) == 4,
    'stable_mm_contexts': len(samples) == 4 and all(s['stable'] == 1 and s['context_before'] == s['context_after'] for s in samples.values()),
    'same_a55_class': len(samples) == 4 and all(s['MIDR_EL1'] == 0x411fd050 for s in samples.values()),
    'expected_cpu_affinity': len(samples) == 4 and all(s['cpu'] == int(name[3]) for name, s in samples.items()),
    'el1': len(samples) == 4 and all(s['CurrentEL'] == 4 for s in samples.values()),
    'module_removed': 'LYA_REFERENCE_MODULE_REMOVED' in raw,
    'same_boot': raw.count(BOOT) == 2,
    'partitions_unchanged': KERNEL+'  /dev/block/sdd40' in raw and RAMDISK+'  /dev/block/sdd42' in raw,
    'android_still_enforcing': '\n1\nEnforcing\n' in raw,
}
report = {'status': 'passed_reference_mm_sampling' if all(checks.values()) else 'failed_reference_mm_sampling',
          'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'serial': SERIAL,
          'boot_id': BOOT, 'checks': checks, 'samples': samples, 'returncode': run.returncode,
          'module': {'path': str(module.relative_to(ROOT)), 'sha256': sha(module)},
          'build_report_sha256': sha(HERE/'report.json'), 'host_report_sha256': sha(HERE/'host-tests/report.json'),
          'client_sha256': sha(Path(__file__)), 'capture_sha256': sha(out/'capture.txt'),
          'no_flash_or_reboot': True,
          'limits': ['Register readback is a sample, not a direct TLB dump.',
                     'An out-of-tree module adds persistent kernel taint even after unload.']}
(out/'report.json').write_text(json.dumps(report, indent=2)+'\n')
assert all(checks.values()), checks
