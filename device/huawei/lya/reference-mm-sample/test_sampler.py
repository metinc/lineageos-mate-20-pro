#!/usr/bin/env python3
"""Run mocked host guards against the actual sampler; no kernel/device execution."""
import hashlib,json,os,re,subprocess
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/'patches/kernel-ack/series.json').exists())
OUT=HERE/'host-tests';OUT.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
source=HERE/'lya_reference_mm_sample.c'
before=sha(source)
actual=re.sub(r'^#include[^\n]*\n','',source.read_text(),flags=re.M)
unit=(HERE/'test_mock.h').read_text()+'\n'+actual+'\n'+(HERE/'test_cases.c').read_text()
(OUT/'unit.c').write_text(unit)
command=['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
 '-fsanitize=address,undefined','-fno-omit-frame-pointer',str(OUT/'unit.c'),'-o',str(OUT/'test')]
compile_run=subprocess.run(command,text=True,capture_output=True)
(OUT/'compile.log').write_text(compile_run.stdout+compile_run.stderr)
compile_run.check_returncode()
run=subprocess.run([str(OUT/'test')],text=True,capture_output=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0:abort_on_error=1'})
(OUT/'run.log').write_text(run.stdout+run.stderr)
run.check_returncode()
match=re.fullmatch(r'passed (\d+) cases (\d+) assertions\n',run.stdout)
assert match and not run.stderr and sha(source)==before
report={'status':'passed_actual_sampler_host_guards','cases':int(match[1]),'assertions':int(match[2]),
 'source':str(source.relative_to(ROOT)),'source_sha256':before,
 'test_sources':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),HERE/'test_mock.h',HERE/'test_cases.c']},
 'generated_unit_sha256':sha(OUT/'unit.c'),'sanitizers':['address','undefined'],
 'leak_detector_enabled':False,'leak_detector_limitation':'LeakSanitizer cannot run under this traced tool environment; first environment failure is preserved in first-lsan-environment-failure.log.',
 'command':command,'compile_returncode':compile_run.returncode,'run_returncode':run.returncode,
 'compile_log_sha256':sha(OUT/'compile.log'),'run_log_sha256':sha(OUT/'run.log'),
 'stdout':run.stdout.strip(),'actual_source_preserved':True,'no_device_actions':True,
 'coverage':['Nonroot open and show rejected before capture/output','Root-open descriptor handed to nonroot fails actual show callback before capture',
 'Null current mm restores preemption and produces no output','All nine MRS reads are ordered inside one preempt-disabled region',
 'Both context reads and compiler barriers bracket register capture','Output formatting occurs only after preemption restored',
 'Stable/differing context values and mismatched ASID readback are preserved raw','single_open allocation failure propagated',
 'proc registration failure propagated','proc0400, THIS_MODULE owner, seq callbacks, release and removal lifecycle'],
 'limits':['Host mocks do not emulate ARM64 sysregs, real procfs/seq buffering, module loading, SMP rollover or firmware.',
 'The transferred-fd case exercises a new show callback; existing seq_file cached bytes are not modeled.',
 'Actual ARM64 compilation, instruction inspection, CRC and signature proofs are provided separately by the module builder.']}
(OUT/'report.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':report['status'],'cases':report['cases'],'assertions':report['assertions'],'report':str((OUT/'report.json').relative_to(ROOT))}))
