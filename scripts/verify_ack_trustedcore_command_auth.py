#!/usr/bin/env python3
"""Compare token counters and command framing to complete vendor auth helpers."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import VENDOR


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/command-auth-tests';out.mkdir(parents=True,exist_ok=True)
    vendor=VENDOR/'security_auth_enhance.c'
    assert sha(vendor)=='70c08470fa38a91c156350c31b906fe9712243ee34b3d4e86af58dbe068cc67d'
    legacy=out/'legacy-auth.h'
    legacy.write_text('\n'.join(line for line in vendor.read_text().splitlines() if not line.startswith('#include'))+'\n')
    prior=ROOT/'reports/kernel-ack-trustedcore-session-tests.json'
    for name,digest in json.loads(prior.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    inc=out/'include/linux';inc.mkdir(parents=True,exist_ok=True)
    shims={
      'types.h':(WORK/'tee-port/dispatch-tests/include/linux/types.h').read_text(),
      'crc32.h':'#include <stdint.h>\n#include <stddef.h>\nuint32_t crc32_le(uint32_t,const unsigned char *,size_t);\n',
      'errno.h':'#include <asm-generic/errno.h>\n',
      'string.h':'#include <string.h>\nvoid memzero_explicit(void *,size_t);\n',
    }
    fallback=WORK/'tee-port/dispatch-tests/include'
    for n,value in shims.items():(inc/n).write_text(value)
    tee=ROOT/'device/huawei/lya/ack/tee';test=ROOT/'scripts/tests/ack-trustedcore-command-auth-ring-test.c'
    types=WORK/'tee-port/mailbox-tests/legacy-mailbox-types.h';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-DCONFIG_TEE_SMP','-DSECURITY_AUTH_ENHANCE','-DCONFIG_TEE_CFC_ABI',
        '-I'+str(inc.parent),'-I'+str(fallback),'-I'+str(out),'-I'+str(types.parent),'-I'+str(tee),
        str(test),str(tee/'lya-trustedcore-auth.c'),str(tee/'lya-trustedcore-ring.c'),'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=False,timeout=30,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    assert run.returncode==0,run.stdout+run.stderr
    assert run.stdout.startswith('TRUSTEDCORE_AUTH_PASS '),run.stdout
    assert not run.stderr,run.stderr
    counts={k:int(v) for item in run.stdout.splitlines()[0].split()[1:] for k,v in [item.split('=')]}
    assert counts['wire_cases']==1024 and counts['guards']==9 and counts['corruptions']>10000
    assert run.stdout.splitlines()[1]=='TRUSTEDCORE_AUTH_RING_PASS ring_cases=38 pending_resumes=38'
    counts.update(ring_cases=38,pending_resumes=38)
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),test,ROOT/'scripts/tests/ack-trustedcore-command-auth-test.c',
            tee/'lya-trustedcore-ring.c',tee/'lya-trustedcore-ring.h',
            *[fallback/n for n in ['linux/types.h','linux/atomic.h','linux/preempt.h','asm/barrier.h','asm/processor.h']],vendor,legacy,types,prior,tee/'lya-trustedcore-auth.c',tee/'lya-trustedcore-command-auth.h',
            tee/'lya-trustedcore-session.h',tee/'lya-trustedcore-abi.h',*[inc/n for n in shims]]
    report=dict(status='session_token_counters_and_command_checksums_match_vendor_helpers_host',
        output=run.stdout.strip(),**counts,inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
        sanitizers=['address','undefined','leak'],firmware_calls_made=False,hardware_tested=False,
        limits=['Complete vendor helpers run with synthetic bounded physical mapping, session lookup and CRC primitive.',
                'Pinned buffers, session identity, caller authorization, cache ownership and lifetime remain transport obligations.',
                'CRC/XOR is the vendor wire protocol, not a new cryptographic MAC or authorization proof.',
                'IS_SYNCED returns success in the port; original helper returned an ignored generic error. Invalid flags now must be honored.',
                'Missing session/key/identity fails explicitly; original checksum helper silently skipped an absent session.',
                'No userspace token copy, ioctl, firmware registration or TA session is activated.'])
    (ROOT/'reports/kernel-ack-trustedcore-command-auth-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(run.stdout.strip())


if __name__=='__main__':main()
