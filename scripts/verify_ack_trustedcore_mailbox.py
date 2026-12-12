#!/usr/bin/env python3
"""Verify original registration bytes and mailbox lifetime/allocator properties."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import structure, VENDOR, PINNED
from verify_ack_trustedcore_bootstrap import function


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/mailbox-tests';out.mkdir(parents=True,exist_ok=True)
    original=VENDOR/'mailbox_mempool.c';header=VENDOR/'teek_ns_client.h'
    assert sha(original)=='87df93b5093dd9f8ffd4ba8b697cd4097ef3c24670b40a8942c9d3d78e1bf975'
    assert sha(header)==PINNED['teek_ns_client.h']
    text=header.read_text(encoding='latin1')
    declarations='\n'.join(structure(text,pattern) for pattern in [
        r'(typedef union \{.*?\} TC_NS_Parameter;)',
        r'(typedef struct tag_TC_NS_Operation \{.*?\} TC_NS_Operation;)',
        r'(typedef struct\s+tag_TC_NS_SMC_CMD\s*\{.*?\}\s*__attribute__\(\(__packed__\)\)\s*TC_NS_SMC_CMD;)'])
    legacy_types=out/'legacy-mailbox-types.h';legacy_types.write_text(declarations+'\n')
    legacy=out/'legacy-mailbox-register.h';legacy.write_text(function(original.read_text(),'mailbox_register')+'\n')
    inc=out/'include/linux';inc.mkdir(parents=True,exist_ok=True)
    shims={'types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t __u8;typedef uint32_t __u32;typedef uint64_t __u64;\n',
           'errno.h':'#include <asm-generic/errno.h>\n',
           'mutex.h':'#pragma once\nstruct mutex { int unused; };\nvoid mutex_init(struct mutex *);void mutex_lock(struct mutex *);void mutex_unlock(struct mutex *);\n',
           'gfp.h':'#define GFP_KERNEL 0\n#define __GFP_ZERO 1\nunsigned long __get_free_pages(unsigned int,unsigned int);unsigned long get_zeroed_page(unsigned int);void free_pages(unsigned long,unsigned int);void free_page(unsigned long);\n',
           'mm.h':'#define PAGE_SIZE 4096\n#define BUILD_BUG_ON(c) _Static_assert(!(c),"build bug")\n',
           'string.h':'#include <string.h>\nvoid memzero_explicit(void *,size_t);\n'}
    for name,value in shims.items():(inc/name).write_text(value)
    asm=out/'include/asm';asm.mkdir(exist_ok=True)
    physical=asm/'memory.h';physical.write_text('#include <stdint.h>\nuint64_t virt_to_phys(const void *);\n')
    tee=ROOT/'device/huawei/lya/ack/tee';source=tee/'lya-trustedcore-mailbox.c'
    test=ROOT/'scripts/tests/ack-trustedcore-mailbox-test.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-I'+str(inc.parent),'-I'+str(out),'-I'+str(tee),str(test),str(source),str(tee/'lya-trustedcore-mailbox-native.c'),'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    match=re.fullmatch(r'TRUSTEDCORE_MAILBOX_PASS original_registrations=16 mixed_operations=4096 successful_allocations=(\d+) exhaustion_pages=1024 native_lifetime_cases=6\n',run.stdout)
    assert match and int(match[1])>100,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),original,header,legacy_types,legacy,source,tee/'lya-trustedcore-mailbox.h',
            tee/'lya-trustedcore-bootstrap.h',tee/'lya-trustedcore-abi.h',tee/'lya-trustedcore-mailbox-native.c',physical,test,*[inc/n for n in shims]]
    report=dict(status='mailbox_registration_matches_original_and_lifetime_properties_passed_host',
        output=run.stdout.strip(),original_registrations=16,mixed_operations=4096,
        successful_allocations=int(match[1]),exhaustion_pages=1024,native_lifetime_cases=6,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
        sanitizers=['address','undefined','leak'],firmware_calls_made=False,hardware_tested=False,
        limits=['Registration peer and physical addresses are synthetic. No command is submitted to firmware.',
                'Aligned first-fit preserves power-of-two buddy extent sizes, not vendor free-list allocation order.',
                'Caller must serialize operations, synchronize caches and verify terminal replies before releasing ownership.',
                'Published pools/descriptors remain pinned until reboot, including failed registration.',
                'Actual native owner runs against host allocation/physical-map fixtures; real order-10 allocation and physical addresses require hardware verification.'])
    (ROOT/'reports/kernel-ack-trustedcore-mailbox-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_MAILBOX_HOST_PASS')


if __name__=='__main__':main()
