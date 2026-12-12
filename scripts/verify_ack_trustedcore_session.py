#!/usr/bin/env python3
"""Compare session wire codec to original headers and encrypted OPEN generation."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_crypto import function
from verify_ack_trustedcore_bootstrap import function as static_function
from verify_ack_trustedcore_abi import structure, VENDOR, PINNED


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/session-tests';out.mkdir(parents=True,exist_ok=True)
    source=VENDOR/'tc_client_driver.c';header=VENDOR/'teek_ns_client.h'
    assert sha(source)=='5f2d7f30a6485ba46f70baeaafee71584f53f860f2848b5145cb7490848cdec6'
    assert sha(header)==PINNED['teek_ns_client.h']
    text=source.read_text(encoding='latin1');types=header.read_text(encoding='latin1')
    declarations='\n'.join(structure(types,r'(struct '+n+r' \{.*?\n\};)') for n in
        ['session_crypto_info','session_secure_info','encryption_head','session_secure_params'])
    validator=static_function(text,'is_valid_encryption_head')
    legacy=out/'legacy-session.h'
    legacy.write_text(declarations+'\nstatic struct session_secure_info g_cur_session_secure_info;\n'+validator+'\n'+
        '\n'.join(function(text,n) for n in ['set_encryption_head','generate_encrypted_session_secure_params']))
    prior=ROOT/'reports/kernel-ack-trustedcore-crypto-tests.json';checked=json.loads(prior.read_text())
    for name,digest in checked['inputs'].items():assert sha(ROOT/name)==digest,name
    inc=WORK/'tee-port/crypto-tests/include';crypto_out=inc.parent
    tee=ROOT/'device/huawei/lya/ack/tee';test=ROOT/'scripts/tests/ack-trustedcore-session-test.c'
    # Header shim includes the exact fixed-width names used by production ABI.
    local=out/'include/linux';local.mkdir(parents=True,exist_ok=True)
    shims={'types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t __u8;typedef uint32_t __u32;typedef uint64_t __u64;\n',
           'crc32.h':'#include <stddef.h>\n#include <stdint.h>\nuint32_t crc32_le(uint32_t,const unsigned char *,size_t);\n'}
    for name,value in shims.items():(local/name).write_text(value)
    binary=out/'test'
    production=[tee/'lya-trustedcore-session.c',tee/'lya-trustedcore-crypto.c']
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-I'+str(local.parent),'-I'+str(inc),'-I'+str(out),'-I'+str(crypto_out),'-I'+str(tee),
        str(test),*[str(p) for p in production],'-lcrypto','-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    expected='TRUSTEDCORE_SESSION_PASS original_open_cases=64 response_bit_cases=672 failure_cases=7'
    assert run.stdout.splitlines()[-1]==expected,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),source,header,legacy,prior,test,ROOT/'scripts/tests/ack-trustedcore-crypto-test.c',
            *production,tee/'lya-trustedcore-session.h',tee/'lya-trustedcore-bootstrap.h',tee/'lya-trustedcore-abi.h',
            *[local/n for n in shims]]
    report=dict(status='session_params_match_original_open_and_response_validation_host',
        output=expected,original_open_cases=64,response_bit_cases=672,failure_cases=7,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
        sanitizers=['address','undefined','leak'],firmware_calls_made=False,hardware_tested=False,
        limits=['Only synthetic root/session material and an OpenSSL host AES primitive are used.',
                'CRC is not a MAC. Firmware transport, CFC and per-command session/identity ownership are still mandatory.',
                'Vendor reply does not echo challenge; the codec does not invent such a check.',
                'Original response validation ignores two unused magic bytes and padding; production retains that behavior.',
                'No command is sent, no TA is opened, and KEYS_READY does not authorize userspace.'])
    (ROOT/'reports/kernel-ack-trustedcore-session-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_SESSION_HOST_PASS')


if __name__=='__main__':main()
