#!/usr/bin/env python3
"""Compare the actual session codec to Huawei, using synthetic public keys only."""
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from sync_ack_build import ROOT, WORK


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def function(text,name):
    m=re.search(r'^int '+name+r'\([^;]*?\)\s*\{',text,re.M)
    assert m,name
    opening=text.index('{',m.start());end=opening+1;depth=1
    while depth:
        depth+=(text[end]=='{')-(text[end]=='}');end+=1
    return text[m.start():end]


def main():
    vendor=ROOT/'work/kernel/source-restored/drivers/hisi/tzdriver/tc_client_driver.c'
    out=WORK/'tee-port/crypto-tests';out.mkdir(parents=True,exist_ok=True)
    assert sha(vendor)=='5f2d7f30a6485ba46f70baeaafee71584f53f860f2848b5145cb7490848cdec6'
    text=vendor.read_text(encoding='latin1')
    legacy=out/'legacy-crypto.h'
    legacy.write_text('\n'.join(function(text,n) for n in ['crypto_session_aescbc_key256','crypto_aescbc_cms_padding']))
    inc=out/'include/linux';inc.mkdir(parents=True,exist_ok=True)
    shims={'types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\n',
           'errno.h':'#include <asm-generic/errno.h>\n',
           'string.h':'#include <string.h>\nvoid memzero_explicit(void *,size_t);\n'}
    for name,value in shims.items():(inc/name).write_text(value)
    tee=ROOT/'device/huawei/lya/ack/tee'
    source=tee/'lya-trustedcore-crypto.c';test=ROOT/'scripts/tests/ack-trustedcore-crypto-test.c'
    binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-I'+str(inc.parent),'-I'+str(out),'-I'+str(tee),str(test),str(source),'-lcrypto','-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    assert run.stdout.strip()=='TRUSTEDCORE_CRYPTO_PASS original_cases=2048 padding_cases=8512 nist_cases=2 invalid_cases=5 failures=2',run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),vendor,legacy,source,tee/'lya-trustedcore-crypto.h',test,*[inc/n for n in shims]]
    report=dict(status='session_crypto_wire_and_padding_match_original_host',output=run.stdout.strip(),
        original_cases=2048,padding_cases=8512,nist_cases=2,invalid_cases=5,failures=2,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
        sanitizers=['address','undefined','leak'],firmware_calls_made=False,hardware_tested=False,
        limits=['OpenSSL supplies the host AES primitive; native Linux crypto requires separate full-kernel verification.',
                'Only synthetic keys and public vectors are used; no actual session is established.',
                'CBC framing is not authentication. Header/session/token and CFC validation remain necessary.',
                'Production adds bounded lengths and rejects partial overlap; exact in-place remains supported.',
                'Native implementation waits for kernel RNG and accepts only synchronous skcipher implementations.'])
    (ROOT/'reports/kernel-ack-trustedcore-crypto-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_CRYPTO_HOST_PASS')


if __name__=='__main__':main()
