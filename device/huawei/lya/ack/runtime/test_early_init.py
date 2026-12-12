#!/usr/bin/env python3
"""Build/audit early PID1; execute only mocked host logic and QEMU-user refusal."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from elftools.elf.elffile import ELFFile


MOCK = r'''
#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define LYA_EARLY_INIT_TEST
#include "early-init.c"

enum { EMPTY, KMSG, NULLDEV, PROC_DIR, PROC_FILE, ORIGINAL };
enum { FAIL_NONE, FAIL_KMSG, FAIL_RESERVE, FAIL_NULL, FAIL_DUP, FAIL_CLOCK, FAIL_CLONE, FAIL_EXEC };
struct descriptor { int kind, cloexec; const char *name; };
static struct descriptor fds[32];
static jmp_buf escape;
static long mock_pid, mock_uid, random_result;
static int failure, proc_available, deny_stack, sleep_interrupts, write_interrupts;
static unsigned calls[300], sleep_count, reads, opened, case_count, checked;
static long sleeps[32];
static char logs[65536];
static size_t logs_used;
static int exec_validated;
#define CHECK(x) do { ++checked; assert(x); } while (0)
static int allocate(int first, int kind, int cloexec, const char *name) {
    for (int i=first;i<32;++i) if (!fds[i].kind) {
        fds[i]=(struct descriptor){kind,cloexec,name}; return i;
    }
    return -24;
}
static void reset(unsigned mask) {
    memset(fds,0,sizeof(fds)); memset(calls,0,sizeof(calls));
    for (unsigned i=0;i<3;++i) if (mask&(1u<<i)) fds[i].kind=ORIGINAL;
    mock_pid=1; mock_uid=0; random_result=-11; failure=FAIL_NONE;
    proc_available=deny_stack=sleep_interrupts=write_interrupts=0;
    sleep_count=reads=opened=0; logs_used=0; logs[0]=0; exec_validated=0; lya_logfd=-1;
}
long lya_test_syscall(long nr,long a,long b,long c,long d,long e,long f) {
    CHECK(nr>=0 && nr<300); ++calls[nr];
    switch(nr) {
    case LYA_NR_GETPID: return mock_pid;
    case LYA_NR_GETUID: return mock_uid;
    case LYA_NR_EXIT_GROUP: longjmp(escape,100+(int)a);
    case LYA_NR_OPENAT: {
        ++opened; const char *name=(const char *)b;
        if (a==LYA_AT_FDCWD) {
            if (!strcmp(name,"/dev/kmsg")) {
                CHECK(c==(LYA_O_WRONLY|LYA_O_CLOEXEC|LYA_O_NOFOLLOW));
                return failure==FAIL_KMSG ? -2 : allocate(0,KMSG,1,name);
            }
            if (!strcmp(name,"/dev/null")) {
                CHECK(c==(LYA_O_RDONLY|LYA_O_CLOEXEC|LYA_O_NOFOLLOW));
                return failure==FAIL_NULL ? -2 : allocate(0,NULLDEV,1,name);
            }
            CHECK(!strcmp(name,"/proc/1"));
            CHECK(c==(LYA_O_RDONLY|LYA_O_DIRECTORY|LYA_O_CLOEXEC|LYA_O_NOFOLLOW));
            return proc_available ? allocate(0,PROC_DIR,1,name) : -2;
        }
        CHECK(a>=0 && a<32 && fds[a].kind==PROC_DIR);
        CHECK(!strcmp(name,"wchan") || !strcmp(name,"syscall") || !strcmp(name,"stack"));
        char begin[128]; snprintf(begin,sizeof(begin),"watch begin /proc/1/%s\n",name);
        CHECK(strstr(logs,begin));
        CHECK(c==(LYA_O_RDONLY|LYA_O_CLOEXEC|LYA_O_NOFOLLOW|LYA_O_NONBLOCK));
        if (deny_stack && !strcmp(name,"stack")) return -13;
        return allocate(0,PROC_FILE,1,name);
    }
    case LYA_NR_FCNTL:
        CHECK(a>=0 && a<32 && fds[a].kind);
        if (b==LYA_F_DUPFD_CLOEXEC) {
            CHECK(c==3 && fds[a].kind==KMSG);
            return failure==FAIL_RESERVE ? -24 : allocate(3,fds[a].kind,1,fds[a].name);
        }
        CHECK(b==LYA_F_SETFD && c==0 && a==0 && fds[a].kind==NULLDEV);
        fds[a].cloexec=0; return 0;
    case LYA_NR_DUP3:
        CHECK(a>=3 || fds[a].kind==NULLDEV); CHECK(a>=0 && a<32 && b>=0 && b<=2);
        CHECK(a!=b && fds[a].kind && c==0);
        if (failure==FAIL_DUP) return -24;
        fds[b]=fds[a]; fds[b].cloexec=0; return b;
    case LYA_NR_CLOSE:
        CHECK(a>=0 && a<32 && fds[a].kind); fds[a]=(struct descriptor){0}; return 0;
    case LYA_NR_WRITE:
        if (a<0 || a>=32 || !fds[a].kind) return -9;
        CHECK(fds[a].kind==KMSG || fds[a].kind==ORIGINAL);
        if (write_interrupts>0) { --write_interrupts; return -4; }
        CHECK(c>=0 && c<=1024 && logs_used+(size_t)c<sizeof(logs));
        memcpy(logs+logs_used,(const void *)b,(size_t)c); logs_used+=(size_t)c; logs[logs_used]=0;
        return c;
    case LYA_NR_READ:
        CHECK(a>=0 && a<32 && fds[a].kind==PROC_FILE && c==512); ++reads;
        if (!strcmp(fds[a].name,"stack")) { memset((void *)b,'S',(size_t)c); return c; }
        memcpy((void *)b,"example\n",8); return 8;
    case LYA_NR_GETRANDOM:
        CHECK(a==0 && b==0 && c==LYA_GRND_NONBLOCK); return random_result;
    case LYA_NR_CLOCK_GETTIME:
        CHECK(a==LYA_CLOCK_MONOTONIC);
        if (failure==FAIL_CLOCK) return -5;
        ((struct lya_timespec *)b)->sec=100; ((struct lya_timespec *)b)->nsec=55; return 0;
    case LYA_NR_CLOCK_NANOSLEEP: {
        const struct lya_timespec *t=(const struct lya_timespec *)c;
        CHECK(a==LYA_CLOCK_MONOTONIC && b==LYA_TIMER_ABSTIME && d==0 && t->nsec==55);
        CHECK(sleep_count<32); sleeps[sleep_count++]=t->sec;
        if (sleep_interrupts>0) { --sleep_interrupts; return -4; }
        return 0;
    }
    case LYA_NR_CLONE:
        CHECK(a==LYA_SIGCHLD && b==0 && c==0 && d==0 && e==0 && f==0);
        return failure==FAIL_CLONE ? -11 : 42;
    case LYA_NR_EXECVE: {
        const char *const *argv=(const char *const *)b, *const *env=(const char *const *)c;
        CHECK(!strcmp((const char *)a,"/sbin/lya-usb-init"));
        CHECK(!strcmp(argv[0],"/sbin/lya-usb-init") && !argv[1]);
        const char *expected[]={"HOME=/","PATH=/system/bin","LD_LIBRARY_PATH=/system/lib64","TERM=linux","TMPDIR=/tmp"};
        for (unsigned i=0;i<5;++i) CHECK(!strcmp(env[i],expected[i])); CHECK(!env[5]);
        CHECK(fds[0].kind==NULLDEV && !fds[0].cloexec);
        CHECK(fds[1].kind==KMSG && !fds[1].cloexec && fds[2].kind==KMSG && !fds[2].cloexec);
        for (int i=3;i<32;++i) if (fds[i].kind) CHECK(fds[i].kind==KMSG && fds[i].cloexec);
        CHECK(strstr(logs,"entered pid rc=1") && strstr(logs,"stdio ready rc=0") &&
              strstr(logs,"exec /sbin/lya-usb-init rc=0"));
        exec_validated=1;
        if (failure==FAIL_EXEC) return -2;
        longjmp(escape,1000);
    }
    case LYA_NR_WAIT4: CHECK(a==-1 && b==0 && c==LYA_WNOHANG); return -10;
    case LYA_NR_PPOLL: CHECK(a==0 && b==0 && c==0 && d==0 && e==8); longjmp(escape,2000);
    default: CHECK(!"Unexpected syscall: mounts, storage, reboot, MMIO or RNG injection forbidden");
    }
    return -38;
}
static int invoke(void) {
    int result=setjmp(escape); if (!result) lya_early_main(); return result;
}
static int invoke_watch(void) {
    const struct lya_timespec start={100,55};
    int result=setjmp(escape); if (!result) lya_watchdog(&start); return result;
}
static void deadlines(void) {
    CHECK(sleep_count==4); CHECK(sleeps[0]==105 && sleeps[1]==115 && sleeps[2]==130 && sleeps[3]==160);
}
int main(void) {
    for (unsigned mask=0;mask<8;++mask) for (unsigned entropy=0;entropy<2;++entropy) {
        reset(mask); random_result=entropy ? 0 : -11; CHECK(invoke()==1000); CHECK(exec_validated);
        CHECK(calls[LYA_NR_GETRANDOM]==1 && calls[LYA_NR_CLONE]==1); ++case_count;
    }
    reset(0); mock_pid=4321; CHECK(invoke()==177); CHECK(!opened && !calls[LYA_NR_GETUID]); ++case_count;
    reset(0); mock_uid=1000; CHECK(invoke()==178); CHECK(!opened); ++case_count;
    for (int mode=FAIL_KMSG;mode<=FAIL_EXEC;++mode) {
        reset(7); failure=mode; int result=invoke();
        if (mode==FAIL_CLOCK || mode==FAIL_CLONE) CHECK(result==1000 && exec_validated);
        else { CHECK(result==2000); CHECK(!calls[LYA_NR_EXIT_GROUP]); deadlines(); }
        if (mode==FAIL_EXEC) CHECK(strstr(logs,"execve returned rc=-2"));
        ++case_count;
    }
    reset(0); write_interrupts=2; CHECK(invoke()==1000 && exec_validated); ++case_count;
    for (unsigned available=0;available<2;++available) for (unsigned denied=0;denied<2;++denied) {
        reset(0); fds[3].kind=KMSG; lya_logfd=3; mock_pid=42; proc_available=available; deny_stack=denied;
        CHECK(invoke_watch()==100); deadlines(); CHECK(reads==(available ? (denied ? 8 : 12) : 0));
        CHECK(lya_logfd!=3 && fds[lya_logfd].kind==KMSG && fds[lya_logfd].cloexec && !fds[3].kind);
        CHECK(!calls[LYA_NR_EXECVE] && !calls[LYA_NR_CLONE] && !calls[LYA_NR_GETRANDOM]);
        for (unsigned fd=0;fd<32;++fd) CHECK((long)fd==lya_logfd || !fds[fd].kind);
        CHECK(strstr(logs,"watchdog complete rc=0")); ++case_count;
    }
    reset(7); fds[3].kind=KMSG; lya_logfd=3; failure=FAIL_KMSG;
    CHECK(invoke_watch()==100); deadlines(); CHECK(lya_logfd==3 && fds[3].kind==KMSG);
    CHECK(strstr(logs,"watchdog private kmsg unavailable rc=-2")); ++case_count;
    reset(7); fds[3].kind=KMSG; lya_logfd=3;
    CHECK(invoke_watch()==100); CHECK(lya_logfd>=4 && !fds[3].kind);
    for (unsigned fd=0;fd<3;++fd) CHECK(fds[fd].kind==ORIGINAL);
    CHECK(!calls[LYA_NR_DUP3] && !calls[LYA_NR_FCNTL]); ++case_count;
    reset(0); fds[3].kind=KMSG; lya_logfd=3; sleep_interrupts=2;
    CHECK(invoke_watch()==100 && sleep_count==6); CHECK(sleeps[0]==105 && sleeps[1]==105 && sleeps[2]==105); ++case_count;
    reset(0); fds[3].kind=KMSG; lya_logfd=3; sleep_interrupts=20;
    CHECK(invoke_watch()==101 && sleep_count==8 && opened==1); ++case_count;
    printf("LYA_EARLY_INIT_MOCK_PASS cases=%u assertions=%u\n",case_count,checked);
    return 0;
}
'''


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(argv, timeout=30):
    result = subprocess.run([str(a) for a in argv], capture_output=True, text=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError('Failed: '+' '.join(str(a) for a in argv)+'\n'+result.stdout+result.stderr)
    return result


def main():
    root = Path(__file__).resolve().parents[5]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=root/'work/kernel-ack-6.18/usb-userspace/early-init-tests')
    args = parser.parse_args()
    out = args.out.resolve()
    if not out.is_relative_to(root/'work'):
        raise ValueError('Test outputs must remain in ignored work/')
    out.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).with_name('early-init.c')
    tools = root/'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin'
    binary = out/'early-init'
    command = [tools/'clang', '--target=aarch64-linux-gnu', '-march=armv8-a', '-mgeneral-regs-only',
        '-Os', '-g', '-Wall', '-Wextra', '-Werror', '-ffreestanding', '-fno-builtin',
        '-fno-stack-protector', '-nostdlib', '-static', '-fuse-ld=lld',
        '-Wl,-e,_start,--build-id=none,-z,noexecstack,-z,max-page-size=4096', source, '-o', binary]
    run(command)
    with binary.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_type']=='ET_EXEC' and elf['e_machine']=='EM_AARCH64' and elf.elfclass==64
        segments=list(elf.iter_segments())
        assert not any(p['p_type'] in ['PT_INTERP','PT_DYNAMIC','PT_TLS'] for p in segments)
        assert not any(p['p_type']=='PT_LOAD' and p['p_flags'] & 3 == 3 for p in segments)
        assert any(p['p_type']=='PT_GNU_STACK' and p['p_flags']==6 for p in segments)
        symbols={s.name:s for s in elf.get_section_by_name('.symtab').iter_symbols() if s.name}
        assert all(s['st_shndx']!='SHN_UNDEF' for s in symbols.values())
        assert elf['e_entry']==symbols['_start']['st_value']
        assert not any(s['sh_type'] in ['SHT_RELA','SHT_REL'] and s['sh_size'] for s in elf.iter_sections())
        entry=elf['e_entry']
    disassembly=run([tools/'llvm-objdump','-d','--no-show-raw-insn',binary]).stdout
    (out/'disassembly.txt').write_text(disassembly)
    assert not re.search(r'\b(?:[bhsdqv][0-9]+|fpcr|fpsr|tpidr_el0)\b',disassembly.lower()), 'FP/SIMD/TLS instruction'
    assert not any(name in symbols for name in ['memset','memcpy','__stack_chk_fail','__stack_chk_guard'])
    start=disassembly.split('<_start>:',1)[1].split('\n\n',1)[0]
    assert 'mov\tx29, xzr' in start and 'mov\tx30, xzr' in start and '<lya_early_main>' in start
    # Match literal syscall numbers against this kernel's AArch64 generic UAPI.
    uapi=(root/'work/kernel-ack-6.18/common/include/uapi/asm-generic/unistd.h').read_text()
    declarations=dict(re.findall(r'LYA_NR_([A-Z0-9_]+)\s*=\s*(\d+)',source.read_text()))
    for name,value in declarations.items():
        macro='__NR_'+name.lower()
        match=re.search(r'^#define\s+'+re.escape(macro)+r'\s+(\d+)\b',uapi,re.M)
        if name=='FCNTL': match=re.search(r'^#define\s+__NR3264_fcntl\s+(\d+)\b',uapi,re.M)
        assert match and int(match[1])==int(value), name
    # AArch64 has architecture-specific open flag bits. A generic-header-only
    # oracle misses O_DIRECTORY/NOFOLLOW and can silently set O_DIRECT instead.
    kernel=root/'work/kernel-ack-6.18/common'
    flag_headers=[kernel/'arch/arm64/include/uapi/asm/fcntl.h',
                  kernel/'include/uapi/asm-generic/fcntl.h',
                  kernel/'include/uapi/linux/fcntl.h']
    flag_text=[p.read_text() for p in flag_headers]
    constants=dict(re.findall(r'LYA_((?:O_|F_|AT_)[A-Z0-9_]+)\s*=\s*(-?\d+)',source.read_text()))
    def c_integer(value):
        return int(value,8 if value.startswith('0') and len(value)>1 else 10)
    flag_values={}
    for name,value in constants.items():
        definition=next((m[1] for text in flag_text if
            (m:=re.search(r'^#define\s+'+re.escape(name)+r'\s+(-?(?:0x[0-9a-fA-F]+|[0-9]+))\b',text,re.M))),None)
        if name=='F_DUPFD_CLOEXEC':
            base=re.search(r'^#define\s+F_LINUX_SPECIFIC_BASE\s+(\d+)\b',flag_text[1],re.M)
            offset=re.search(r'^#define\s+F_DUPFD_CLOEXEC\s+\(F_LINUX_SPECIFIC_BASE\s*\+\s*(\d+)\)',flag_text[2],re.M)
            assert base and offset
            actual=int(base[1])+int(offset[1])
        else:
            assert definition is not None,name
            actual=int(definition,16) if definition.startswith('0x') else c_integer(definition)
        assert actual==int(value),f'AArch64 UAPI {name}: actual {actual}, wrapper {value}'
        flag_values[name]=actual
    harness=out/'mock.c'; harness.write_text(MOCK)
    native=out/'mock'
    native_command=['clang','-std=c11','-O1','-g','-Wall','-Wextra','-Werror',
        '-fsanitize=address,undefined','-fno-omit-frame-pointer','-I'+str(source.parent),harness,'-o',native]
    run(native_command)
    mocked=run([native])
    (out/'mock.log').write_text(mocked.stdout+mocked.stderr)
    match=re.fullmatch(r'LYA_EARLY_INIT_MOCK_PASS cases=(\d+) assertions=(\d+)\n',mocked.stdout)
    assert match and int(match[1])>=30
    # Production binary refuses non-PID1 before any file access. Trace proves it.
    refusal=subprocess.run(['qemu-aarch64','-strace',str(binary)],capture_output=True,text=True,timeout=10)
    assert refusal.returncode==77 and not refusal.stdout
    calls=re.findall(r'^\d+\s+(\w+)\(',refusal.stderr,re.M)
    assert calls==['getpid','exit_group'],refusal.stderr
    (out/'qemu-user-refusal.log').write_text(refusal.stderr)
    report={'status':'passed_static_elf_and_sanitized_mock_and_qemu_user_refusal',
        'source':str(source.relative_to(root)),'source_sha256':digest(source),
        'test_script_sha256':digest(Path(__file__)),'elf':str(binary.relative_to(root)),
        'elf_sha256':digest(binary),'elf_bytes':binary.stat().st_size,'entry':hex(entry),
        'build_command':[str(a) for a in command],
        'compiler':run([tools/'clang','--version']).stdout.splitlines()[0],
        'no_libc_interpreter_tls_undefined_symbols_or_fp_simd':True,
        'no_writable_executable_segment':True,'nonexecutable_stack':True,
        'syscall_numbers_match_kernel_uapi':True,'static_entry_preserves_kernel_stack_alignment':True,
        'open_and_fcntl_constants_match_arm64_uapi':True,'arm64_open_fcntl_values':flag_values,
        'arm64_flag_header_hashes':{str(p.relative_to(root)):digest(p) for p in flag_headers},
        'mock_cases':int(match[1]),'mock_assertions':int(match[2]),'mock_sanitizers':['address','undefined'],
        'mock_evidence':{'path':str((out/'mock.log').relative_to(root)),'sha256':digest(out/'mock.log')},
        'qemu_user_refusal':{'exit_code':77,'syscalls':calls,'path':str((out/'qemu-user-refusal.log').relative_to(root)),
                             'sha256':digest(out/'qemu-user-refusal.log')},
        'fd_masks_checked':list(range(8)),'rng_probe_bytes':0,'rng_probe_nonblocking':True,
        'observer_seconds':[5,15,30,60],'proc_read_maximum_bytes_per_file':512,
        'observer_uses_independently_opened_kmsg':True,
        'proc_paths':['/proc/1/wchan','/proc/1/syscall','/proc/1/stack'],
        'mounts_storage_reboot_mmio_or_entropy_injection':False,
        'exec_target':'/sbin/lya-usb-init','device_contacted':False,
        'limits':['Host mock checks execute the actual C control flow with mocked syscalls, not a Linux PID1.',
                  'QEMU-user executes only the production non-PID1 refusal branch.',
                  'Proc syscall/stack reads can block on exec_update_lock despite O_NONBLOCK; sample sizes and retries are bounded, not read latency. Pre-read markers preserve attribution.',
                  'A full QEMU-system startup/authentication test is a separate packaging gate.']}
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
