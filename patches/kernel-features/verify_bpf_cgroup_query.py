#!/usr/bin/env python3
"""Check the actual single-program query functions with explicit lifetime/usercopy stubs."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT/'work/kernel-screen-log/kernel/source'
WORK = ROOT/'work/kernel-bpf-query/host-tests'


def main():
    WORK.mkdir(parents=True, exist_ok=True)
    spec = importlib.util.spec_from_file_location('extract', Path(__file__).with_name('verify_bpf_adjust_room.py'))
    extract = importlib.util.module_from_spec(spec); spec.loader.exec_module(extract)
    sources = {n: (SOURCE/n).read_text() for n in ['kernel/bpf/cgroup.c', 'kernel/cgroup.c', 'kernel/bpf/syscall.c']}
    header = SOURCE/'include/uapi/linux/bpf.h'
    include = WORK/'include/linux'; include.mkdir(parents=True, exist_ok=True)
    (include/'bpf.h').write_bytes(header.read_bytes())
    bodies = '\n'.join(extract.function(sources[n], f) for n, f in [
        ('kernel/bpf/cgroup.c', '__cgroup_bpf_query'), ('kernel/cgroup.c', 'cgroup_bpf_query'),
        ('kernel/bpf/syscall.c', 'bpf_prog_query')])
    prefix = r'''
#include <linux/bpf.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
#define __user
static unsigned checks;
#define CHECK(x) do { checks++; if (!(x)) { fprintf(stderr,"FAIL line=%d check=%u\n",__LINE__,checks); exit(1); } } while (0)
_Static_assert(BPF_PROG_QUERY==16,"upstream syscall ID");
_Static_assert(BPF_F_QUERY_EFFECTIVE==1,"query flags");
_Static_assert(offsetof(union bpf_attr,query.prog_ids)==16,"wire pointer");
_Static_assert(offsetof(union bpf_attr,query.prog_cnt)==24,"wire count");
_Static_assert(sizeof(union bpf_attr)==48,"existing union extent unchanged");
struct bpf_prog_aux { u32 id; };
struct bpf_prog { struct bpf_prog_aux *aux; };
struct cgroup { struct { struct bpf_prog *prog[2],*effective[2]; bool disallow_override[2]; } bpf; };
static struct cgroup group;
static int cgroup_mutex,locked,refs,get_calls,put_calls,copies,fail_copy,admin=1;
#define CAP_NET_ADMIN 12
#define IS_ERR(p) ((intptr_t)(p)<0 && (intptr_t)(p)>=-4095)
#define PTR_ERR(p) ((intptr_t)(p))
#define u64_to_user_ptr(v) ((void *)(uintptr_t)(v))
#define lockdep_is_held(p) (locked)
#define rcu_dereference_protected(p,c) (CHECK_EXPR(c),(p))
#define CHECK_EXPR(c) ((c)?0:(fprintf(stderr,"FAIL unlocked rcu\n"),exit(1),0))
static int capable(int c) { CHECK(c==CAP_NET_ADMIN);return admin; }
static void mutex_lock(int *p) { CHECK(p==&cgroup_mutex&&!locked);locked=1; }
static void mutex_unlock(int *p) { CHECK(p==&cgroup_mutex&&locked);locked=0; }
static struct cgroup *cgroup_get_from_fd(unsigned fd) {
 CHECK(!locked);get_calls++;if(fd!=10)return (void *)(intptr_t)-EBADF;refs++;return &group;
}
static void cgroup_put(struct cgroup *p) { CHECK(p==&group&&refs==1&&!locked);refs--;put_calls++; }
static unsigned long copy_to_user(void *to,const void *from,unsigned long size) {
 CHECK(locked&&refs==1);copies++;if(copies==fail_copy)return size;memcpy(to,from,size);return 0;
}
static void *memchr_inv(const void *p,int value,size_t n) {
 const unsigned char *b=p;for(size_t i=0;i<n;i++)if(b[i]!=value)return (void *)(b+i);return NULL;
}
#define BPF_PROG_QUERY_LAST_FIELD query.prog_cnt
#define CHECK_ATTR(CMD) (memchr_inv((void *)&attr->CMD##_LAST_FIELD+sizeof(attr->CMD##_LAST_FIELD),0,sizeof(*attr)-offsetof(union bpf_attr,CMD##_LAST_FIELD)-sizeof(attr->CMD##_LAST_FIELD))!=NULL)
'''
    cases = (Path(__file__).parent/'tests/cgroup_query_cases.c').read_text()
    flags = ['-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-Wno-unused-function', '-fno-pie', '-no-pie',
             '-fsanitize=address,undefined', '-I'+str(include.parent)]
    env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0:abort_on_error=1', UBSAN_OPTIONS='halt_on_error=1')
    def run(name, body):
        p = WORK/(name+'.c'); binary = WORK/name;p.write_text(prefix+body+cases)
        subprocess.run(['cc', *flags, str(p), '-o', str(binary)], check=True, capture_output=True)
        out = subprocess.run([str(binary)], capture_output=True, text=True, env=env, timeout=30)
        (WORK/(name+'.stdout')).write_text(out.stdout);(WORK/(name+'.stderr')).write_text(out.stderr)
        return out
    result = run('actual', bodies);assert result.returncode==0,result.stderr
    mutations=[]
    for name,old,new in [
        ('ignore_effective','if (attr->query.query_flags & BPF_F_QUERY_EFFECTIVE)','if (0)'),
        ('leak_inherited_flags','local && !cgrp->bpf.disallow_override[type]','!cgrp->bpf.disallow_override[type]'),
        ('omit_cgroup_put','cgroup_put(cgrp);','(void)cgrp;'),
        ('omit_permission','if (!capable(CAP_NET_ADMIN))','if (capable(CAP_NET_ADMIN) && 0)'),
        ('ignore_id_usercopy','if (copy_to_user(prog_ids, &id, sizeof(id)))','if (copy_to_user(prog_ids, &id, sizeof(id)) && 0)'),
    ]:
        assert bodies.count(old)==1,name
        v=run(name,bodies.replace(old,new));assert v.returncode==1 and 'FAIL' in v.stderr,(name,v.stderr)
        mutations.append({'name':name,'detected':True,'stderr':v.stderr.strip()})
    preserved=[]
    for n, functions in [('kernel/bpf/cgroup.c',['cgroup_bpf_put','cgroup_bpf_inherit','__cgroup_bpf_update','__cgroup_bpf_run_filter']),('kernel/cgroup.c',['cgroup_bpf_update']),('kernel/bpf/syscall.c',['bpf_prog_attach','bpf_prog_detach'])]:
        before=(ROOT/'work/kernel-bpf-query/before'/n).read_text()
        for f in functions:assert extract.function(before,f)==extract.function(sources[n],f),f;preserved.append(f)
    assert 'case BPF_PROG_QUERY:\n\t\terr = bpf_prog_query(&attr, uattr);' in sources['kernel/bpf/syscall.c']
    report={'status':'cgroup_query_host_checks_passed','stdout':result.stdout,'mutation_tests':mutations,
            'source_sha256':{n:hashlib.sha256((SOURCE/n).read_bytes()).hexdigest() for n in [*sources,'include/uapi/linux/bpf.h','include/linux/bpf-cgroup.h']},
            'test_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),Path(__file__).parent/'tests/cgroup_query_cases.c']},
            'preserved_actual_functions':preserved,'limitations':['Mutex/refcount/usercopy primitives are controlled stubs; concurrency, actual user memory and cgroup lifecycle require device evidence.','Only existing ingress/egress single-program attachments; no multi-attach or new hook types.']}
    (ROOT/'reports/kernel-bpf-query-host-tests.json').write_text(json.dumps(report,indent=2)+'\n');print(result.stdout.strip())

if __name__=='__main__':main()
