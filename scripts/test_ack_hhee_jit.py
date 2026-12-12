#!/usr/bin/env python3
"""Test the actual ACK HHEE helper with mocked firmware; no device action."""
from pathlib import Path
import hashlib
import json
import re
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/kernel-ack-6.18/hhee-jit-host'

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    OUT.mkdir(exist_ok=True)
    helper=ROOT/'device/huawei/lya/ack/lya-hhee-jit.h'
    source=ROOT/'scripts/tests/ack-hhee-jit-test.c'
    vendor=ROOT/'work/kernel-screen-log/kernel/source/include/linux/hisi/hisi_hhee.h'
    smccc=ROOT/'work/kernel-ack-6.18/common/include/linux/arm-smccc.h'
    vendor_smccc=ROOT/'work/kernel-screen-log/kernel/source/include/linux/arm-smccc.h'
    vendor_module=ROOT/'work/kernel-screen-log/kernel/source/kernel/module.c'
    token_init=vendor_module.read_text().split('static int __init module_token_init(void)',1)[1]
    assert 'arm_smccc_hvc(HHEE_HVC_TOKEN' in token_init
    assert 'module_init(module_token_init)' in token_init
    assert 'static inline void __arm_smccc_hvc' in vendor_smccc.read_text()
    assert '#define arm_smccc_1_1_hvc' in smccc.read_text()
    oases=ROOT/'work/kernel-screen-log/kernel/source/drivers/oases/util.h'
    oases_text=oases.read_text().split('get_oases_hkip_token',1)[1]
    assert re.search(r'if\s*\(res.a0\s*!=\s*0\)',oases_text)
    assert re.search(r'#define\s+SMCCC_RET_NOT_SUPPORTED\s+-1\b',smccc.read_text())
    compiler=Path(shutil.which('cc')).resolve()
    flags=['-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
           '-fsanitize=address,undefined','-fno-omit-frame-pointer','-fno-pie','-no-pie']
    results={}
    def case(name,header,enabled,expected_pass):
        binary=OUT/name
        command=[str(compiler),*flags,'-DLYA_HHEE_JIT_HEADER="'+str(header)+'"']
        if enabled:command+=['-DCONFIG_HUAWEI_LYA_HHEE_JIT']
        command += [str(source),'-o',str(binary)]
        subprocess.run(command,check=True,capture_output=True)
        r=subprocess.run([str(binary)],capture_output=True,text=True)
        (OUT/(name+'.log')).write_text(r.stdout+r.stderr)
        assert (r.returncode==0)==expected_pass,(name,r.stdout,r.stderr)
        if not expected_pass:assert 'CHECK failed' in r.stderr,(name,r.stderr)
        results[name]={'returncode':r.returncode,'stdout':r.stdout,
                       'compile_command':command,'log_sha256':sha(OUT/(name+'.log'))}
    case('enabled',helper,True,True)
    case('disabled',helper,False,True)
    mutations={
        'ignored_authorization_error':('if (res.a0) {\n\t\tpr_err_ratelimited',
                                      'if (false) {\n\t\tpr_err_ratelimited'),
        'unaligned_firmware_range':('start = address & PAGE_MASK;','start = address;'),
        'wrong_token_register':('lya_hhee_jit_token = res.a1;','lya_hhee_jit_token = res.a0;'),
    }
    text=helper.read_text()
    for name,(old,new) in mutations.items():
        assert text.count(old)==1
        mutated=OUT/(name+'.h');mutated.write_text(text.replace(old,new))
        case(name,mutated,True,False)
    for ours,theirs in [('LYA_HHEE_HVC_TOKEN','HHEE_HVC_TOKEN'),
                        ('LYA_HHEE_LKM_UPDATE','HHEE_LKM_UPDATE')]:
        own=re.search(r'#define\s+'+ours+r'\s+(0x[0-9a-fA-F]+)',text)
        old=re.search(r'#define\s+'+theirs+r'\s+(0x[0-9a-fA-F]+)',vendor.read_text())
        assert own and old and int(own[1],16)==int(old[1],16)
    report={'status':'actual_hhee_helper_sanitized_tests_passed',
            'device_tested':False,'hvc_abi_matches_huawei_source':True,
            'results':results,'mutations_rejected':len(mutations),
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),helper,source,vendor,smccc,oases,vendor_smccc,vendor_module]},
            'compiler':{'path':str(compiler),'sha256':sha(compiler)},
            'limits':['Mocks check ABI, board/range guards, token caching and error propagation.',
                      'They do not execute firmware or establish JIT publication, lifecycle or hardware execution.']}
    (ROOT/'reports/kernel-ack-hhee-jit-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(results['enabled']['stdout'].strip())
    print('Disabled profile passed; three compiling mutations rejected.')

if __name__=='__main__':main()
