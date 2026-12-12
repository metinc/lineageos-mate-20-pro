#!/usr/bin/env python3
"""Exercise the actual terminal EL0 helper with read-only/locking mocks."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[5]
SOURCE = ROOT/'work/kernel-ack-6.18/lya-kernel/arch/arm64/mm/fault.c'
BASE = ROOT/'work/kernel-ack-6.18/common/arch/arm64/mm/fault.c'
PATCH = ROOT/'patches/kernel-ack/0018-lya-fatal-el0-fault-diagnostics.patch'
BEGIN = '/* LYA_FATAL_EL0_DIAG_BEGIN: terminal PID1 faults only, no recovery changes. */'
END = '/* LYA_FATAL_EL0_DIAG_END */'

PREFIX = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
typedef unsigned long long u64;
typedef unsigned long vm_flags_t;
typedef unsigned int vm_fault_t;
typedef _Bool bool;
#define true 1
#define false 0
#define __force
#define IS_ENABLED(x) (x)
struct pt_regs { u64 regs[31], sp, pc; int user; };
struct mm_struct { unsigned long marker; };
struct vm_area_struct { unsigned long vm_start, vm_end, vm_pgoff; vm_flags_t vm_flags; };
struct task_struct { struct mm_struct *mm; int global_init; };
static struct task_struct task;
static struct task_struct *current = &task;
static struct mm_struct mm = { 0x12345678UL };
static struct vm_area_struct ranges[2];
static unsigned assertions, cases, guards;
static unsigned reads, tries, unlocks, lookups, walks, decodes;
static unsigned long walk_addr[2], decode_esr;
static int held, permit_lock, invalidate_on_unlock;
static char output[16384];
static size_t used;
#define CHECK(x) do { ++assertions; if (!(x)) { fprintf(stderr,"FAIL line%d: %s\n",__LINE__,#x); exit(1); } } while(0)
static int is_global_init(struct task_struct *t) { CHECK(t == &task); return t->global_init; }
static int user_mode(struct pt_regs *r) { return r->user; }
static unsigned long untagged_addr(unsigned long x) { return (unsigned long)((long)(x << 8) >> 8); }
static unsigned long long mock_sysreg(const char *name)
{
 CHECK(!held); ++reads;
 if (!strcmp(name,"sctlr_el1")) return 0x30d01805ULL;
 if (!strcmp(name,"tcr_el1")) return 0x32b5193519ULL;
 CHECK(!strcmp(name,"ttbr0_el1")); return 0x8000000123000ULL;
}
#define read_sysreg(reg) mock_sysreg(#reg)
static int mmap_read_trylock(struct mm_struct *p)
{
 CHECK(p == &mm && !held); ++tries; held = permit_lock; return held;
}
static struct vm_area_struct *vma_lookup(struct mm_struct *p, unsigned long address)
{
 CHECK(held && p == &mm && lookups < 2); ++lookups;
 for (unsigned i=0;i<2;i++) if (ranges[i].vm_start <= address && address < ranges[i].vm_end) return &ranges[i];
 return NULL;
}
static void mmap_read_unlock(struct mm_struct *p)
{
 CHECK(held && p == &mm); held=0; ++unlocks;
 if (invalidate_on_unlock) memset(ranges,0x5a,sizeof(ranges));
}
static void pr_alert(const char *fmt, ...)
{
 CHECK(!held); va_list args; va_start(args,fmt);
 int n=vsnprintf(output+used,sizeof(output)-used,fmt,args); va_end(args);
 CHECK(n >= 0 && (size_t)n < sizeof(output)-used); used+=(size_t)n;
}
static void mem_abort_decode(unsigned long esr)
{
 CHECK(!held && decodes == 0); ++decodes; decode_esr=esr;
}
static void show_pte(unsigned long address)
{
 CHECK(!held && walks < 2); walk_addr[walks++]=address;
}
'''

SUFFIX = r'''
static void run_case(const char *name, int global_init, int user, int has_mm,
                     int allow_lock, unsigned long far, unsigned long pc, int invalidate)
{
 struct pt_regs regs={0}, saved_regs;
 struct task_struct saved_task;
 struct mm_struct saved_mm=mm;
 struct vm_area_struct saved_ranges[2];
 regs.pc=pc; regs.sp=0x7fffffa0; regs.regs[30]=0x201788; regs.user=user;
 task.mm=has_mm?&mm:NULL; task.global_init=global_init;
 ranges[0]=(struct vm_area_struct){0x201000,0x203000,0x12,5};
 ranges[1]=(struct vm_area_struct){0x7fff0000,0x80000000,0x34,3};
 memcpy(saved_ranges,ranges,sizeof(ranges)); saved_task=task; saved_regs=regs;
 reads=tries=unlocks=lookups=walks=decodes=0; used=0; output[0]=0; held=0;
 permit_lock=allow_lock; invalidate_on_unlock=invalidate;
 lya_diag_fatal_el0(far,0x8200000f,&regs,"page_fault",2,0x40);
 ++cases;
 CHECK(!memcmp(&regs,&saved_regs,sizeof(regs)));
 CHECK(!memcmp(&task,&saved_task,sizeof(task)));
 CHECK(!memcmp(&mm,&saved_mm,sizeof(mm)));
 if (!invalidate || !unlocks) CHECK(!memcmp(ranges,saved_ranges,sizeof(ranges)));
 CHECK(!held);
 if (!CONFIG_HUAWEI_LYA_DIAG || !global_init || !user) {
  ++guards; CHECK(!reads && !tries && !unlocks && !lookups && !walks && !decodes && !used);
  printf("CASE %s guarded\n",name); return;
 }
 unsigned expected=untagged_addr(far)==pc?1:2;
 CHECK(reads==3 && decodes==1 && decode_esr==0x8200000f);
 CHECK(strstr(output,"LYA FATAL EL0 page_fault\n"));
 char value[80]; snprintf(value,sizeof(value),"LYA FAR %016lx\n",far); CHECK(strstr(output,value));
 CHECK(strstr(output,"LYA ESR 000000008200000f\n"));
 snprintf(value,sizeof(value),"LYA PC  %016llx\n",regs.pc); CHECK(strstr(output,value));
 CHECK(strstr(output,"LYA LR  0000000000201788\n"));
 CHECK(strstr(output,"LYA SP  000000007fffffa0\n"));
 CHECK(strstr(output,"LYA SI 2 VMFAULT 40\n"));
 CHECK(strstr(output,"LYA SCTLR 0000000030d01805\n"));
 CHECK(strstr(output,"LYA TCR   00000032b5193519\n"));
 CHECK(strstr(output,"LYA TTBR0 0008000000123000\n"));
 CHECK(tries==(unsigned)has_mm);
 CHECK(unlocks==(unsigned)(has_mm && allow_lock));
 CHECK(lookups==(has_mm && allow_lock?expected:0));
 CHECK(walks==(has_mm?expected:0));
 if (!has_mm) CHECK(strstr(output,"LYA VMA skipped: no mm\n"));
 else {
  CHECK(walk_addr[0]==untagged_addr(far));
  if(expected==2) CHECK(walk_addr[1]==pc);
  if(!allow_lock) CHECK(strstr(output,"LYA VMA skipped: mmap busy\n"));
  else {
   unsigned long addresses[2]={untagged_addr(far),pc};
   for(unsigned i=0;i<expected;i++) {
    struct vm_area_struct *v=NULL;
    for(unsigned j=0;j<2;j++) if(saved_ranges[j].vm_start<=addresses[i] && addresses[i]<saved_ranges[j].vm_end) v=&saved_ranges[j];
    if(!v) {snprintf(value,sizeof(value),"LYA V%u absent\n",i);CHECK(strstr(output,value));continue;}
    snprintf(value,sizeof(value),"LYA V%u start %016lx\n",i,v->vm_start);CHECK(strstr(output,value));
    snprintf(value,sizeof(value),"LYA V%u end   %016lx\n",i,v->vm_end);CHECK(strstr(output,value));
    snprintf(value,sizeof(value),"LYA V%u flags %016lx\n",i,v->vm_flags);CHECK(strstr(output,value));
    snprintf(value,sizeof(value),"LYA V%u pgoff %016lx\n",i,v->vm_pgoff);CHECK(strstr(output,value));
   }
  }
 }
 printf("CASE %s captured\n",name);
}
int main(void)
{
 for(int g=0;g<2;g++) for(int u=0;u<2;u++) {
  char name[40];snprintf(name,sizeof(name),"guard_global%d_user%d",g,u);
  run_case(name,g,u,1,1,0x201788,0x201788,0);
 }
 run_case("different_pc_far",1,1,1,1,0x7fffffa0,0x201788,0);
 run_case("no_user_mm",1,1,0,1,0x7fffffa0,0x201788,0);
 run_case("mmap_busy",1,1,1,0,0x7fffffa0,0x201788,0);
 run_case("both_vmas_absent",1,1,1,1,0x90000000,0x90000010,0);
 run_case("raw_tagged_far",1,1,1,1,0xab00000000201788UL,0x201788,0);
 run_case("kernel_pc_preserved",1,1,1,1,0xffffffc080001000UL,0xffffffc080001000UL,0);
 run_case("copied_vmas_survive_unlock",1,1,1,1,0x7fffffa0,0x201788,1);
 printf("RESULT cases=%u guards=%u assertions=%u\n",cases,guards,assertions);
 return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(argv, **kwargs):
    result = subprocess.run([str(x) for x in argv], capture_output=True, text=True,
                            timeout=60, **kwargs)
    if result.returncode:
        raise RuntimeError('Failed: '+' '.join(map(str, argv))+'\n'+result.stdout+result.stderr)
    return result.stdout+result.stderr


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT/'work/kernel-ack-6.18/usb2-fault/host-tests')
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    text = SOURCE.read_text()
    begin = text.index(BEGIN)
    end = text.index(END)+len(END)
    helper = text[begin:end]
    assert text[end:end+2] == '\n\n'
    remainder = text[:begin]+text[end+2:]
    hooks = [
        '\t\tlya_diag_fatal_el0(far, esr, regs, "bad_area", inf->code, 0);\n',
        '\tlya_diag_fatal_el0(far, esr, regs, "page_fault", si_code, fault);\n',
        '\tlya_diag_fatal_el0(far, esr, regs, "unhandled", inf->code, 0);\n']
    for hook in hooks:
        assert remainder.count(hook) == 1
        remainder = remainder.replace(hook, '')
    assert remainder == BASE.read_text(), 'Unexpected non-diagnostic source change'
    # These exact predecessor/successor checks locate each final fault path.
    assert hooks[0]+'\t\tset_thread_esr(addr, esr);' in text
    assert '\tinf = esr_to_fault_info(esr);\n'+hooks[1]+'\tset_thread_esr(addr, esr);' in text
    assert hooks[2]+'\tarm64_notify_die(inf->name, regs, inf->sig, inf->code, addr, esr);' in text
    assert text.index(hooks[1]) > text.index('pagefault_out_of_memory();')
    code = re.sub(r'/\*.*?\*/|"(?:\\.|[^"\\])*"', '', helper, flags=re.S)
    forbidden = r'\b(?:write_sysreg|set_thread_esr|force_sig\w*|arm64_notify_die|set_pte\w*|ptep_set\w*|copy_from_user|get_user|put_user|copy_to_user|mmap_read_lock|schedule|kmalloc)\s*\('
    assert not re.search(forbidden, code), 'Mutation, user read, allocation or blocking call in helper'
    allowed = {'lya_diag_fatal_el0', 'if', 'for', 'IS_ENABLED', 'is_global_init',
               'user_mode', 'untagged_addr', 'read_sysreg', 'mmap_read_trylock',
               'vma_lookup', 'mmap_read_unlock', 'pr_alert', 'mem_abort_decode', 'show_pte'}
    calls = set(re.findall(r'\b([A-Za-z_]\w*)\s*\(', code))
    assert calls <= allowed, calls-allowed
    series = json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
    prior = series['patches'][:17]
    assert len(prior) == 17
    for patch in prior:
        path = ROOT/patch['path']
        assert sha(path) == patch['sha256']
        assert 'arch/arm64/mm/fault.c' not in path.read_text()
    assert re.findall(r'^--- (.+)$', PATCH.read_text(), re.M) == ['a/arch/arm64/mm/fault.c']
    assert re.findall(r'^\+\+\+ (.+)$', PATCH.read_text(), re.M) == ['b/arch/arm64/mm/fault.c']
    with tempfile.TemporaryDirectory(prefix='apply-', dir=args.out) as temporary:
        target = Path(temporary)/'arch/arm64/mm/fault.c'
        target.parent.mkdir(parents=True)
        target.write_bytes(BASE.read_bytes())
        applied = run(['patch', '--batch', '--fuzz=0', '-p1', '-i', PATCH], cwd=temporary)
        assert target.read_bytes() == SOURCE.read_bytes()
    (args.out/'patch-apply.log').write_text(applied)
    fixture = args.out/'actual-helper.c'
    fixture.write_text(PREFIX+'\n'+helper+'\n'+SUFFIX)
    results=[]
    for enabled in (0, 1):
        binary = args.out/f'mock-{enabled}'
        command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-O1', '-g',
                   '-fsanitize=address,undefined', '-fno-omit-frame-pointer', '-no-pie',
                   '-DCONFIG_HUAWEI_LYA_DIAG='+str(enabled), fixture, '-o', binary]
        run(command)
        output = run([binary], env={**os.environ, 'ASAN_OPTIONS':'detect_leaks=0',
                                   'UBSAN_OPTIONS':'halt_on_error=1'})
        log = args.out/f'mock-{enabled}.log'
        log.write_text(output)
        match = re.search(r'RESULT cases=(\d+) guards=(\d+) assertions=(\d+)', output)
        assert match
        results.append({'config_enabled': bool(enabled), 'cases': int(match[1]),
                        'guard_cases': int(match[2]), 'assertions': int(match[3]),
                        'log': str(log.relative_to(ROOT)), 'log_sha256': sha(log),
                        'compile_command': [str(x) for x in command]})
    style = run([ROOT/'work/kernel-ack-6.18/common/scripts/checkpatch.pl', '--no-tree',
                 '--no-signoff', '--ignore', 'COMMIT_MESSAGE', PATCH])
    (args.out/'checkpatch.log').write_text(style)
    report={'status':'passed_actual_helper_mock_and_terminal_hook_validation',
            'source':str(SOURCE.relative_to(ROOT)), 'source_sha256':sha(SOURCE),
            'base_source':str(BASE.relative_to(ROOT)), 'base_source_sha256':sha(BASE),
            'patch':str(PATCH.relative_to(ROOT)), 'patch_sha256':sha(PATCH),
            'test_script':str(Path(__file__).resolve().relative_to(ROOT)),
            'test_script_sha256':sha(Path(__file__)),
            'extracted_helper_sha256':hashlib.sha256(helper.encode()).hexdigest(),
            'fixture_sha256':sha(fixture), 'cases':sum(r['cases'] for r in results),
            'guard_cases':sum(r['guard_cases'] for r in results),
            'mock_assertions':sum(r['assertions'] for r in results),
            'mock_sanitizers':['address','undefined'], 'runs':results,
            'leak_sanitizer_disabled_for_ptrace_sandbox':True,
            'vma_locking_checked':True, 'no_user_memory_reads':True,
            'no_input_mutation':True, 'only_terminal_hooks':True,
            'prior17_patch_scope_verified':True,
            'prior17_patches':prior, 'fuzz_free_patch_application_matches_source':True,
            'checkpatch_errors':0, 'checkpatch_warnings':0,
            'build_performed':False, 'device_contacted':False,
            'limits':['Host mocks exercise the exact extracted helper and guard/locking control flow, not real page-table hardware.',
                      'Existing mem_abort_decode and show_pte are mocked; their unchanged kernel implementations are not retested here.',
                      'PTE walks are diagnostic snapshots and may race other threads; no MMU, signal, PTE or user-memory writes are introduced.',
                      'One fixture invalidates the mock VMA storage during unlock to verify printing uses copied values; normal fixtures require all inputs unchanged.',
                      'Patch18 applies exactly to the pristine fault.c that patches1–17 leave untouched; parent owns full-series and compiled-kernel validation.']}
    path=args.out/'report.json'
    path.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'cases':report['cases'],
                      'guard_cases':report['guard_cases'],'assertions':report['mock_assertions'],
                      'report':str(path)},indent=2))


if __name__=='__main__':
    main()
