#!/usr/bin/env python3
"""Sanitized actual-helper tests and exact unchanged-supervisor-body check; no device."""
from pathlib import Path
import hashlib
import json
import os
import re
import subprocess

HERE=Path(__file__).resolve().parent
ROOT=next(p for p in HERE.parents if (p/'device/huawei/lya/ack/runtime/init.cpp').exists())
RUNTIME=HERE.parent
WORK=ROOT/'work/kernel-ack-6.18/usb-rebind-reproducible/host-tests'
WORK.mkdir(parents=True,exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def item(p):return {'path':str(p.relative_to(ROOT)),'sha256':sha(p)}
baseline=HERE/'baseline-init.cpp'
assert sha(baseline)=='ee07c1c366647aed371cf969b163b85a6fc020a1b5770b3fdf032211daa6585f'
source=RUNTIME/'init.cpp'
text=source.read_text()
blocks=['#include "rebind.h"\n\n','                RebindState rebind;\n',
        '                    int binding = supervise_binding(child, udc, &rebind);\n'
        '                    if (binding == -2) idle("unknown UDC ownership; leaving controller untouched");\n'
        '                    if (binding < 0) break;\n']
for block in blocks:
    assert text.count(block)==1
    text=text.replace(block,'')
assert text==baseline.read_text()
header=RUNTIME/'rebind.h';before={str(p):sha(p) for p in [source,header,baseline]}
command=['c++','-std=c++17','-Wall','-Wextra','-Werror','-O1','-g',
         '-fsanitize=address,undefined','-fno-omit-frame-pointer',str(HERE/'test_rebind.cpp'),'-o',str(WORK/'test_rebind')]
p=subprocess.run(command,capture_output=True,text=True)
(WORK/'compile.log').write_text(p.stdout+p.stderr)
assert p.returncode==0,p.stderr
env=dict(os.environ,ASAN_OPTIONS='detect_leaks=0:halt_on_error=1',UBSAN_OPTIONS='halt_on_error=1:print_stacktrace=1')
p=subprocess.run([str(WORK/'test_rebind')],capture_output=True,text=True,env=env)
(WORK/'run.log').write_text(p.stdout+p.stderr)
assert p.returncode==0,p.stdout+p.stderr
match=re.search(r'^RESULT cases=(\d+) assertions=(\d+)$',p.stdout,re.M);assert match
cases=re.findall(r'^PASS (.+)$',p.stdout,re.M);assert len(cases)==int(match[1])==32
assert before=={str(p):sha(p) for p in [source,header,baseline]}
report={'status':'passed_actual_rebind_helper_sanitized_and_integration_stripback',
        'scope':'actual_production_header_mocked_io_and_historical_body_stripback',
        'no_device_actions':True,'production_sources_modified':False,
        'source':item(source),'helper':item(header),'baseline':item(baseline),
        'test_sources':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),HERE/'test_rebind.cpp']},
        'cases':cases,'case_count':len(cases),'assertion_count':int(match[2]),
        'sanitizers':['address','undefined'],'leak_detector_enabled':False,
        'compile_command':command,'compile_log':item(WORK/'compile.log'),'run_log':item(WORK/'run.log'),
        'binary':item(WORK/'test_rebind'),
        'supervisor_body_exact_after_removing_three_additions':True,
        'auth_key_property_filter_launch_and_cleanup_body_unchanged':True,
        'safety_related_sources':{str(p.relative_to(ROOT)):sha(p) for p in [
            ROOT/'device/huawei/lya/ack/runtime/properties.cpp',ROOT/'device/huawei/lya/ack/runtime/socket_filter.h']},
        'limits':['Mocks exercise the actual helper with synthetic sysfs/liveness races; they do not emulate FunctionFS, DWC3 or real USB reconnection.',
                  'Backoff and timeout are measured in caller iterations; the existing caller supplies100ms delays. Slow or stuck syscalls are not bounded by the helper.',
                  'The final stop/liveness checks narrow but cannot eliminate a signal/death race after the last check and before a kernel write. Configfs owns bind/descriptor lifetime.',
                  'Failclosed -2 paths enter existing idle before cleanup. No unknown-controller cleanup write occurs through this new return path.',
                  'Full guest USB re-enumeration and renewed RSA authentication remain separate required tests; no physical success is inferred.']}
(WORK/'report.json').write_text(json.dumps(report,indent=2)+'\n')
(ROOT/'reports/kernel-ack-usb-rebind-repro-host-tests.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps({'status':report['status'],'cases':len(cases),'assertions':report['assertion_count'],
                  'report':str((WORK/'report.json').relative_to(ROOT)),'sha256':sha(WORK/'report.json')}))
