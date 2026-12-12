#!/usr/bin/env python3
"""Compare owned token prepare/collect/resume against full Huawei helper bodies."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import VENDOR
from verify_ack_trustedcore_bootstrap import function


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/token-tests';out.mkdir(parents=True,exist_ok=True)
    vendor=VENDOR/'gp_ops.c'
    assert sha(vendor)=='97bd35a73cf316dae93a2ae23858441c631c19f735cecdee8e53f8e87091afbd'
    legacy=out/'legacy-token.h';text=vendor.read_text()
    legacy.write_text('\n'.join(function(text,n) for n in
        ['save_token_info','fill_token_info','append_teec_token','post_process_token'])+'\n')
    prior=ROOT/'reports/kernel-ack-trustedcore-command-auth-tests.json'
    for name,digest in json.loads(prior.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    inc=out/'include/linux';inc.mkdir(parents=True,exist_ok=True)
    mutex=WORK/'tee-port/agent-tests/include/linux/mutex.h';(inc/'mutex.h').write_bytes(mutex.read_bytes())
    auth=WORK/'tee-port/command-auth-tests';types=WORK/'tee-port/mailbox-tests/legacy-mailbox-types.h'
    tee=ROOT/'device/huawei/lya/ack/tee';test=ROOT/'scripts/tests/ack-trustedcore-token-test.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-pthread','-DCONFIG_TEE_SMP','-DSECURITY_AUTH_ENHANCE','-DCONFIG_TEE_CFC_ABI',
        '-I'+str(inc.parent),'-I'+str(auth/'include'),'-I'+str(out),'-I'+str(auth),'-I'+str(types.parent),'-I'+str(tee),
        str(test),str(tee/'lya-trustedcore-token.c'),str(tee/'lya-trustedcore-auth.c'),'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=False,timeout=30,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    assert not run.returncode,run.stdout+run.stderr
    assert not run.stderr,run.stderr
    expected='TRUSTEDCORE_TOKEN_PASS transfers=288 pending_resumes=96 guards=13 faults=4'
    assert run.stdout.splitlines()[-1]==expected,run.stdout
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),test,ROOT/'scripts/tests/ack-trustedcore-command-auth-test.c',vendor,legacy,prior,mutex,inc/'mutex.h',
            tee/'lya-trustedcore-token.c',tee/'lya-trustedcore-token.h',tee/'lya-trustedcore-auth.c',tee/'lya-trustedcore-command-auth.h']
    report=dict(status='owned_session_token_transfers_match_vendor_and_pending_lifetime_host',
        output=run.stdout.strip(),transfers=288,pending_resumes=96,guards=13,faults=4,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
        sanitizers=['address','undefined','leak'],firmware_calls_made=False,hardware_tested=False,
        limits=['Full vendor token helpers execute with synthetic client copies, current task, session lookup and mailbox mapping.',
                'The adjacent kernel_api/login_setup bytes are explicit inputs; no read beyond a one-byte object.',
                'Caller still owns authorization, TA-session serialization, payload pins and cache/slot verification.',
                'Post-publication identity, flag and client-copy failure poisons token owner and calls transport fault; buffers remain pinned.',
                'No ioctl, real copy_from_user/copy_to_user wrapper, session registry or firmware call is activated.'])
    (ROOT/'reports/kernel-ack-trustedcore-token-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(expected)


if __name__=='__main__':main()
