#!/usr/bin/env python3
"""Compare agent registration fields and exercise native request/response queues."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import VENDOR
from verify_ack_trustedcore_secs import extract


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    out=WORK/'tee-port/agent-tests';out.mkdir(parents=True,exist_ok=True)
    vendor=VENDOR/'agent.c';assert sha(vendor)=='726c8792fb699912b79f7fd1c58b18ebeba68f1929a4a88c612f32b54e68c37b'
    text=vendor.read_text();blocks=[]
    for name in ['TC_NS_register_agent','TC_NS_unregister_agent']:
        fn=extract(text,name);start=fn.index('mb_pack->operation.paramTypes');end=fn.index('smc_cmd.agent_id = agent_id;',start)+len('smc_cmd.agent_id = agent_id;')
        block=fn[start:end].replace('virt_to_phys(shared_mem->kernel_addr)','buffer_phys').replace('virt_to_phys(event_data->buffer->kernel_addr)','buffer_phys')
        block=block.replace('virt_to_phys(mb_pack->uuid)','descriptor_phys').replace('virt_to_phys(&mb_pack->operation)','(descriptor_phys+24)').replace('shared_mem->len','bytes')
        blocks.append(block)
    legacy=out/'legacy-agent-wire.h';legacy.write_text('static void legacy_agent_wire(struct mb_cmd_pack *mb_pack,TC_NS_SMC_CMD *out,uint64_t buffer_phys,uint64_t descriptor_phys,unsigned int bytes,unsigned int agent_id,bool unregister) {\nTC_NS_SMC_CMD smc_cmd={0};\nif(!unregister){'+blocks[0]+'\n}else{'+blocks[1]+'\n}\n*out=smc_cmd;\n}\n')
    prior=ROOT/'reports/kernel-ack-trustedcore-mailbox-tests.json'
    for name,digest in json.loads(prior.read_text())['inputs'].items():assert sha(ROOT/name)==digest,name
    inc=out/'include';(inc/'linux').mkdir(parents=True,exist_ok=True)
    wait_fixture=WORK/'tee-port/wait-tests';wait=(wait_fixture/'include/linux/wait.h').read_text()
    wait+='\n#define wait_event_timeout(q,p,t) wait_event_interruptible_timeout(q,p,t)\n'
    shims={
      'types.h':'#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef uint8_t __u8;typedef uint32_t __u32;typedef uint64_t __u64;\n#define READ_ONCE(x) __atomic_load_n(&(x),__ATOMIC_RELAXED)\n#define WRITE_ONCE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELAXED)\n',
      'mutex.h':'''#pragma once
#include <pthread.h>
#include <assert.h>
struct mutex { pthread_mutex_t value; };
static inline void mutex_init(struct mutex *m){assert(!pthread_mutex_init(&m->value,NULL));}
static inline void mutex_lock(struct mutex *m){assert(!pthread_mutex_lock(&m->value));}
static inline void mutex_unlock(struct mutex *m){assert(!pthread_mutex_unlock(&m->value));}
''',
      'wait.h':wait,'jiffies.h':'#define msecs_to_jiffies(n) (n)\n',
      'string.h':'#include <string.h>\nvoid memzero_explicit(void *,size_t);\n',
      'errno.h':'#include <asm-generic/errno.h>\n',
    }
    for name,value in shims.items():(inc/'linux'/name).write_text(value)
    tee=ROOT/'device/huawei/lya/ack/tee';test=ROOT/'scripts/tests/ack-trustedcore-agent-test.c';source=tee/'lya-trustedcore-agent.c';binary=out/'test'
    subprocess.run(['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
        '-fno-pie','-no-pie','-pthread','-I'+str(inc),'-I'+str(out),'-I'+str(WORK/'tee-port/mailbox-tests'),'-I'+str(tee),
        str(test),str(source),str(tee/'lya-trustedcore-mailbox.c'),'-o',str(binary)],check=True)
    run=subprocess.run([str(binary)],capture_output=True,text=True,check=True,timeout=30,env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
    expected='TRUSTEDCORE_AGENT_PASS wire_cases=32 sequential_requests=64 concurrent_requests=64 callers=8 rollback_cases=2 fault_cases=3'
    assert run.stdout.strip()==expected,run.stdout
    assert not run.stderr,run.stderr
    (out/'host.log').write_text(run.stdout)
    inputs=[Path(__file__),test,vendor,legacy,prior,source,tee/'lya-trustedcore-agent.h',tee/'lya-trustedcore-mailbox.c',
        tee/'lya-trustedcore-mailbox.h',wait_fixture/'include/linux/wait.h',*[inc/'linux'/n for n in shims]]
    report=dict(status='agent_registration_wire_and_native_request_response_lifetimes_passed_host',output=expected,
        wire_cases=32,sequential_requests=64,concurrent_requests=64,callers=8,rollback_cases=2,fault_cases=3,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},sanitizers=['address','undefined','leak'],
        firmware_calls_made=False,hardware_tested=False,
        limits=['Wire oracle extracts registration/unregistration assignment blocks, not the complete legacy agent implementation.',
                'Actual agent/mailbox sources run with pthread-backed kernel queue/mutex models and synthetic authorization, cache, firmware and agent data.',
                'Legacy ioctl/mmap wrappers, real credential/file ownership policy and teecd/RPMB agent implementations are not installed.',
                'Published-buffer failure pins ownership and poisons the service. Confirmed unregister does not authorize freeing still-mapped VMAs.',
                'Daemon restart/rebinding is not enabled; published slots are not recycled.'])
    (ROOT/'reports/kernel-ack-trustedcore-agent-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_AGENT_HOST_PASS')


if __name__=='__main__':main()
