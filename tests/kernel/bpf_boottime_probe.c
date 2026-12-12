/* SPDX-License-Identifier: GPL-2.0-only
 * Execute helper 125 on an AF_UNIX socket pair owned solely by this process.
 * No network interface, cgroup or persistent object is modified.
 */
#define _start previous_probe_start
#include "bpf_runtime_probe.c"
#undef _start

static long syscall5(long nr,long a,long b,long c,long d,long e)
{
    register long x8 __asm__("x8")=nr;
    register long x0 __asm__("x0")=a;
    register long x1 __asm__("x1")=b;
    register long x2 __asm__("x2")=c;
    register long x3 __asm__("x3")=d;
    register long x4 __asm__("x4")=e;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8),"r"(x1),"r"(x2),"r"(x3),"r"(x4) : "memory","cc");
    return x0;
}

static long load_clock_program(unsigned type,unsigned helper)
{
    struct bpf_insn insns[]={
        INS(BPF_JMP|BPF_CALL,0,0,0,helper),
        INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,1),
        INS(BPF_JMP|BPF_EXIT,0,0,0,0),
    };
    union bpf_attr attr={0};
    memset(verifier_log,0,sizeof(verifier_log));
    attr.prog_type=type;attr.insn_cnt=3;attr.insns=(unsigned long)insns;
    attr.license=(unsigned long)(type==BPF_PROG_TYPE_KPROBE ? "GPL" : "MIT");
    attr.kern_version=(4<<16)|(9<<8)|148;
    attr.log_buf=(unsigned long)verifier_log;attr.log_size=sizeof(verifier_log);attr.log_level=1;
    return bpf(BPF_PROG_LOAD,&attr);
}

static void check_clock_dispatch(void)
{
    unsigned types[]={BPF_PROG_TYPE_SOCKET_FILTER,BPF_PROG_TYPE_SCHED_CLS,
        BPF_PROG_TYPE_XDP,BPF_PROG_TYPE_CGROUP_SKB};
    for(unsigned i=0;i<sizeof(types)/sizeof(types[0]);i++) {
        print("Checking boottime program type ");number(types[i]);print("\n");
        long fd=load_clock_program(types[i],BPF_FUNC_ktime_get_boot_ns);
        if(fd<0)require("boottime helper load",fd,0);
        syscall3(__NR_close,fd,0,0);
    }
    for(unsigned id=69;id<=124;id+=55) {
        long fd=load_clock_program(BPF_PROG_TYPE_SOCKET_FILTER,id);
        if(fd>=0)syscall3(__NR_close,fd,0,0);
        require("reserved helper rejected",fd,-22);
        require("reserved helper unknown",contains(verifier_log,"unknown func"),1);
    }
    /* This device retains CONFIG_KPROBES=n; do not confuse an unavailable
     * program type with failure of the clock helper. */
    long unsupported=load_clock_program(BPF_PROG_TYPE_KPROBE,BPF_FUNC_ktime_get_boot_ns);
    if(unsupported>=0)syscall3(__NR_close,unsupported,0,0);
    require("configured-out kprobe program type",unsupported,-22);
    memset(verifier_log,0,sizeof(verifier_log));
    print("PASS boottime helper in four enabled program types; reserved IDs rejected\n");
    print("Kprobe program type unavailable as expected (CONFIG_KPROBES=n)\n");
}

static __u64 clock_boot_ns(void)
{
    struct {long sec;long nsec;} ts;
    require("clock_gettime BOOTTIME",syscall3(__NR_clock_gettime,7,(long)&ts,0),0);
    return (__u64)ts.sec*1000000000ULL+ts.nsec;
}

static void execute_clock(void)
{
    union bpf_attr attr={0};
    attr.map_type=BPF_MAP_TYPE_ARRAY;attr.key_size=4;attr.value_size=8;attr.max_entries=1;
    long fd=bpf(BPF_MAP_CREATE,&attr);
    if(fd<0)require("create timestamp map",fd,0);
    map_fd=fd;
    struct bpf_insn insns[]={
        INS(BPF_ST|BPF_MEM|BPF_W,10,0,-4,0),
        INS(BPF_LD|BPF_DW|BPF_IMM,1,BPF_PSEUDO_MAP_FD,0,map_fd),
        INS(0,0,0,0,0),
        INS(BPF_ALU64|BPF_MOV|BPF_X,2,10,0,0),
        INS(BPF_ALU64|BPF_ADD|BPF_K,2,0,0,-4),
        INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_map_lookup_elem),
        INS(BPF_JMP|BPF_JEQ|BPF_K,0,0,3,0),
        INS(BPF_ALU64|BPF_MOV|BPF_X,6,0,0,0),
        INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_ktime_get_boot_ns),
        INS(BPF_STX|BPF_MEM|BPF_DW,6,0,0,0),
        INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,64),
        INS(BPF_JMP|BPF_EXIT,0,0,0,0),
    };
    memset(&attr,0,sizeof(attr));
    attr.prog_type=BPF_PROG_TYPE_SOCKET_FILTER;attr.insn_cnt=sizeof(insns)/sizeof(insns[0]);
    attr.insns=(unsigned long)insns;attr.license=(unsigned long)"MIT";
    attr.log_buf=(unsigned long)verifier_log;attr.log_size=sizeof(verifier_log);attr.log_level=1;
    long program=bpf(BPF_PROG_LOAD,&attr);
    if(program<0)require("timestamp writer program",program,0);
    int sockets[2], prog_fd=program;
    /* AF_UNIX=1, SOCK_DGRAM=2; SOL_SOCKET=1, SO_ATTACH_BPF=50. */
    require("local socketpair",syscall5(__NR_socketpair,1,2,0,(long)sockets,0),0);
    require("attach private socket filter",syscall5(__NR_setsockopt,sockets[0],1,50,(long)&prog_fd,sizeof(prog_fd)),0);
    require("nonblocking socket",syscall3(__NR_fcntl,sockets[0],4,2048),0);
    __u64 previous=0;
    for(unsigned i=0;i<3;i++) {
        unsigned char packet=0x5a, received=0;
        __u64 before=clock_boot_ns();
        require("send private datagram",syscall3(__NR_write,sockets[1],(long)&packet,1),1);
        require("receive private datagram",syscall3(__NR_read,sockets[0],(long)&received,1),1);
        __u64 after=clock_boot_ns(),stamp=0;__u32 key=0;
        require("packet preserved",received,packet);
        memset(&attr,0,sizeof(attr));attr.map_fd=map_fd;attr.key=(unsigned long)&key;attr.value=(unsigned long)&stamp;
        require("read executed helper timestamp",bpf(BPF_MAP_LOOKUP_ELEM,&attr),0);
        require("full 64-bit timestamp",stamp>0xffffffffULL,1);
        require("timestamp progresses",stamp>=previous,1);
        /* Fast clock and syscall snapshots may straddle a timekeeper update. */
        require("timestamp within BOOTTIME interval",stamp+1000000>=before && stamp<=after+1000000,1);
        previous=stamp;
        print("CLOCK before=");number(before);print(" helper=");number(stamp);print(" after=");number(after);print("\n");
    }
    syscall3(__NR_close,sockets[0],0,0);syscall3(__NR_close,sockets[1],0,0);
    syscall3(__NR_close,program,0,0);syscall3(__NR_close,map_fd,0,0);map_fd=-1;
    print("PASS actual helper execution on three private datagrams\n");
}

__attribute__((noreturn)) void _start(void)
{
    print("BPF boottime probe: temporary maps and process-local socket filter\n");
    check_map();
    check_program(BPF_PROG_TYPE_CGROUP_SKB,1);
    check_program(BPF_PROG_TYPE_SCHED_CLS,1);
    check_program(BPF_PROG_TYPE_SOCKET_FILTER,0);
    check_program(BPF_PROG_TYPE_XDP,0);
    check_clock_dispatch();
    execute_clock();
    print("Suspend/resume and concurrent execution are not tested.\n");
    finish(0);
}
