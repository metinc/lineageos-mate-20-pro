#!/usr/bin/env python3
"""Compile the actual helper and five dispatchers with clock/prototype stubs."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from verify_bpf_relative import function

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/'work/kernel-screen-log/kernel/source'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, default=SOURCE)
    parser.add_argument('--report', type=Path, default=ROOT/'reports/kernel-bpf-boottime-host-tests.json')
    args = parser.parse_args()
    source = args.source
    header = (source/'include/uapi/linux/bpf.h').read_text()
    helpers = (source/'kernel/bpf/helpers.c').read_text()
    network = (source/'net/core/filter.c').read_text()
    tracing = (source/'kernel/trace/bpf_trace.c').read_text()
    enum = re.search(r'enum bpf_func_id\s*\{.*?\};', header, re.S)[0]
    body = function(helpers, 'BPF_CALL_0(bpf_ktime_get_boot_ns)')
    proto = re.search(r'const struct bpf_func_proto bpf_ktime_get_boot_ns_proto = \{.*?\};', helpers, re.S)[0]
    reference = (ROOT/'work/kernel-4.14-review/source/kernel/bpf/helpers.c').read_text()
    assert body == function(reference, 'BPF_CALL_0(bpf_ktime_get_boot_ns)')
    assert proto in reference
    before = (ROOT/'work/kernel-bpf-boottime/before/kernel/bpf/helpers.c').read_text()
    assert function(helpers, 'BPF_CALL_0(bpf_ktime_get_ns)') == function(before, 'BPF_CALL_0(bpf_ktime_get_ns)')
    dispatch = '\n'.join('static const struct bpf_func_proto *\n'+function(network,n+'(enum bpf_func_id')
                        for n in ['sk_filter_func_proto','tc_cls_act_func_proto','xdp_func_proto','cg_skb_func_proto'])
    dispatch += '\n'+function(tracing, 'static const struct bpf_func_proto *tracing_func_proto')
    refs = sorted(set(re.findall(r'&([a-zA-Z0-9_]+_proto)',dispatch))-{'bpf_ktime_get_boot_ns_proto'})
    prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#define BPF_CALL_0(name) static uint64_t name(void)
enum {RET_INTEGER};
struct bpf_func_proto {uint64_t (*func)(void);bool gpl_only;int ret_type;};
static uint64_t clock_ns;
static unsigned calls;
static uint64_t ktime_get_boot_fast_ns(void) {calls++;return clock_ns;}
#define CAP_SYS_ADMIN 0
static bool capable(int unused) {(void)unused;return true;}
static const struct bpf_func_proto *bpf_get_trace_printk_proto(void) {return NULL;}
static const struct bpf_func_proto *bpf_get_probe_write_proto(void) {return NULL;}
'''
    stubs = '\n'.join('static const struct bpf_func_proto '+n+' = {0};' for n in refs)
    stubs += '\nstatic const struct bpf_func_proto *bpf_get_skb_set_tunnel_proto(enum bpf_func_id id) {(void)id;return NULL;}\n'
    cases = r'''
int main(void) {
    assert(BPF_FUNC_get_socket_uid==47 && BPF_FUNC_skb_load_bytes_relative==68);
    assert(BPF_FUNC_ktime_get_boot_ns==125 && __BPF_FUNC_MAX_ID==126);
    assert(BPF_FUNC_skb_adjust_room==50);
    const struct bpf_func_proto *(*get[])(enum bpf_func_id)={
        sk_filter_func_proto,tc_cls_act_func_proto,xdp_func_proto,cg_skb_func_proto,tracing_func_proto};
    for(unsigned i=0;i<5;i++) {
        assert(get[i](125)==&bpf_ktime_get_boot_ns_proto);
        assert(get[i](126)==NULL);
        for(int id=48;id<125;id++) {
            if(id==68)continue;
            if(id==BPF_FUNC_skb_adjust_room && i==1)
                assert(get[i](id)==&bpf_skb_adjust_room_proto);
            else
                assert(get[i](id)==NULL);
        }
    }
    assert(!bpf_ktime_get_boot_ns_proto.gpl_only);
    assert(bpf_ktime_get_boot_ns_proto.ret_type==RET_INTEGER);
    uint64_t values[]={0,UINT64_C(4294967297),UINT64_C(100000000000),UINT64_MAX};
    for(unsigned i=0;i<4;i++) {
        clock_ns=values[i];unsigned previous=calls;
        assert(bpf_ktime_get_boot_ns_proto.func()==values[i] && calls==previous+1);
    }
    puts("PASS four 64-bit clock values; five dispatchers; reserved IDs and prototype");
}
'''
    with tempfile.TemporaryDirectory(prefix='lya-bpf-boottime-') as td:
        p=Path(td);(p/'test.c').write_text(prefix+enum+body+proto+stubs+dispatch+cases)
        subprocess.run(['cc','-O1','-g','-Wall','-Wextra','-Werror','-Wno-implicit-fallthrough',
                        '-fsanitize=address,undefined','-fno-pie','-no-pie',str(p/'test.c'),'-o',str(p/'test')],check=True)
        result=subprocess.run([str(p/'test')],text=True,capture_output=True,
                              env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
        assert result.returncode==0,result.stdout+result.stderr
    report={'status':'host_helper_and_dispatch_checks_passed','source_sha256':{
        name:hashlib.sha256((source/name).read_bytes()).hexdigest() for name in
        ['include/uapi/linux/bpf.h','kernel/bpf/helpers.c','net/core/filter.c','kernel/trace/bpf_trace.c']},
        'helper_body_and_prototype_match_reference':True,'old_monotonic_helper_unchanged':True,
        'dispatchers_tested':5,'clock_values_tested':4,'sanitizers':['address','undefined'],
        'limitations':['Clock and unrelated helper prototypes are stubs; real packet execution and suspend still need device tests.']}
    args.report.parent.mkdir(parents=True,exist_ok=True)
    args.report.write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout,end='')


if __name__=='__main__':main()
