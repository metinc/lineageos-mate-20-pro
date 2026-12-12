/* SPDX-License-Identifier: GPL-2.0-only
 * Execute owned programs on synthetic packets through BPF_PROG_TEST_RUN.
 * No interface/cgroup attachment, persistent object or sysctl writes.
 */
#define _start previous_probe_start
#include "bpf_runtime_probe.c"
#undef _start
#ifndef EXPECT_JIT
#error EXPECT_JIT is required
#endif

struct run_attr {
    __u32 fd, retval, size_in, size_out;
    __u64 data_in, data_out;
    __u32 repeat, duration;
};
struct program_prefix { __u32 type,id; __u8 tag[8]; __u32 jit_len,xlat_len; };
_Static_assert(sizeof(struct run_attr)==40,"canonical test-run prefix");
_Static_assert(__builtin_offsetof(struct run_attr,data_in)==16,"data input ABI");
static unsigned char packet[4096], output[8192];
static unsigned groups;

static long call5(long nr,long a,long b,long c,long d,long e)
{
    register long x8 __asm__("x8")=nr; register long x0 __asm__("x0")=a;
    register long x1 __asm__("x1")=b; register long x2 __asm__("x2")=c;
    register long x3 __asm__("x3")=d; register long x4 __asm__("x4")=e;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8),"r"(x1),"r"(x2),"r"(x3),"r"(x4) : "memory","cc");
    return x0;
}
static void passed(const char *s) { print("PASS ");print(s);print("\n");groups++; }
static void close_fd(int fd) { require("close owned fd",syscall3(__NR_close,fd,0,0),0); }
static long run(struct run_attr *a) { return syscall3(__NR_bpf,10,(long)a,sizeof(*a)); }
static struct run_attr request(int fd,unsigned size)
{
    struct run_attr a={0};a.fd=fd;a.size_in=size;a.size_out=sizeof(output);
    a.data_in=(unsigned long)packet;a.data_out=(unsigned long)output;
    memset(output,0xa5,sizeof(output));return a;
}
static int load(unsigned type,struct bpf_insn *code,unsigned count)
{
    union bpf_attr a={0};memset(verifier_log,0,sizeof(verifier_log));
    a.prog_type=type;a.insn_cnt=count;a.insns=(unsigned long)code;
    a.license=(unsigned long)"GPL";a.log_buf=(unsigned long)verifier_log;
    a.log_size=sizeof(verifier_log);a.log_level=1;
    long fd=bpf(BPF_PROG_LOAD,&a);if(fd<0)require("load test-run program",fd,0);
    memset(verifier_log,0,sizeof(verifier_log));
    struct program_prefix p={0};
    struct {__u32 fd,len;__u64 ptr;} info={fd,sizeof(p),(unsigned long)&p};
    require("read actual program mode",syscall3(__NR_bpf,15,(long)&info,sizeof(info)),0);
    require("actual JIT status",p.jit_len>0,EXPECT_JIT);require("program type",p.type,type);
    return fd;
}
static int constant(unsigned type)
{
    struct bpf_insn code[]={INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0x1234),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    return load(type,code,2);
}
static void bytes(unsigned size,int socket)
{
    for(unsigned i=0;i<size;i++)require("output packet bytes",output[i],socket&&i<14?0:packet[i]);
    for(unsigned i=size;i<sizeof(output);i++)require("output canary",output[i],0xa5);
}
static void basics(void)
{
    unsigned types[]={BPF_PROG_TYPE_SOCKET_FILTER,BPF_PROG_TYPE_SCHED_CLS,BPF_PROG_TYPE_SCHED_ACT};
    for(unsigned t=0;t<3;t++) {
        int fd=constant(types[t]);
        for(unsigned n=0;n<4;n++) {
            unsigned sizes[]={14,64,1514,4096};struct run_attr a=request(fd,sizes[n]);
            require("execute synthetic packet",run(&a),0);require("real BPF return",a.retval,0x1234);
            require("output length",a.size_out,sizes[n]);bytes(sizes[n],t==0);
        }
        close_fd(fd);
    }
    passed("SOCKET_FILTER/SCHED_CLS/SCHED_ACT execution, four sizes, byte output and canaries");
}
static void packet_reader(void)
{
    struct bpf_insn tc[]={
        INS(BPF_LDX|BPF_MEM|BPF_W,2,1,__builtin_offsetof(struct __sk_buff,data),0),
        INS(BPF_LDX|BPF_MEM|BPF_W,3,1,__builtin_offsetof(struct __sk_buff,data_end),0),
        INS(BPF_ALU64|BPF_MOV|BPF_X,4,2,0,0),INS(BPF_ALU64|BPF_ADD|BPF_K,4,0,0,1),
        INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0),INS(BPF_JMP|BPF_JGT|BPF_X,4,3,1,0),
        INS(BPF_LDX|BPF_MEM|BPF_B,0,2,0,0),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    int fd=load(BPF_PROG_TYPE_SCHED_CLS,tc,sizeof(tc)/sizeof(tc[0]));
    struct run_attr a=request(fd,64);require("TC direct packet execution",run(&a),0);
    require("TC starts at Ethernet header",a.retval,packet[0]);bytes(64,0);close_fd(fd);
    struct bpf_insn socket[]={INS(BPF_ALU64|BPF_MOV|BPF_X,6,1,0,0),INS(BPF_LD|BPF_ABS|BPF_B,0,0,0,0),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    fd=load(BPF_PROG_TYPE_SOCKET_FILTER,socket,3);a=request(fd,64);
    require("socket absolute load execution",run(&a),0);require("socket starts at network header",a.retval,0x45);
    bytes(64,1);close_fd(fd);passed("real TC direct-access and socket LD_ABS packet reads");
}
static void mutation_and_relative(void)
{
    struct bpf_insn code[]={
        INS(BPF_ST|BPF_MEM|BPF_B,10,0,-1,0x46),INS(BPF_ALU64|BPF_MOV|BPF_K,2,0,0,14),
        INS(BPF_ALU64|BPF_MOV|BPF_X,3,10,0,0),INS(BPF_ALU64|BPF_ADD|BPF_K,3,0,0,-1),
        INS(BPF_ALU64|BPF_MOV|BPF_K,4,0,0,1),INS(BPF_ALU64|BPF_MOV|BPF_K,5,0,0,0),
        INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_skb_store_bytes),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    int fd=load(BPF_PROG_TYPE_SCHED_CLS,code,8);struct run_attr a=request(fd,64);
    require("packet mutation execution",run(&a),0);require("store helper return",a.retval,0);
    require("real mutated byte",output[14],0x46);output[14]=packet[14];bytes(64,0);close_fd(fd);
    for(unsigned origin=0;origin<2;origin++) {
        struct bpf_insn relative[]={
            INS(BPF_ALU64|BPF_MOV|BPF_K,2,0,0,0),INS(BPF_ALU64|BPF_MOV|BPF_X,3,10,0,0),
            INS(BPF_ALU64|BPF_ADD|BPF_K,3,0,0,-8),INS(BPF_ALU64|BPF_MOV|BPF_K,4,0,0,1),
            INS(BPF_ALU64|BPF_MOV|BPF_K,5,0,0,origin),INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_skb_load_bytes_relative),
            INS(BPF_JMP|BPF_JNE|BPF_K,0,0,1,0),INS(BPF_LDX|BPF_MEM|BPF_B,0,10,-8,0),
            INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
        fd=load(BPF_PROG_TYPE_SCHED_CLS,relative,9);a=request(fd,64);
        require("relative helper actual execution",run(&a),0);
        require("relative MAC/NET data",a.retval,origin?packet[14]:packet[0]);bytes(64,0);close_fd(fd);
    }
    passed("packet mutation and helper68 MAC/NET runtime output");
}
static void repetitions(void)
{
    union bpf_attr m={0};m.map_type=BPF_MAP_TYPE_ARRAY;m.key_size=4;m.value_size=8;m.max_entries=1;
    long fd=bpf(BPF_MAP_CREATE,&m);if(fd<0)require("create counter map",fd,0);map_fd=fd;
    struct bpf_insn code[]={
        INS(BPF_ST|BPF_MEM|BPF_W,10,0,-4,0),INS(BPF_LD|BPF_DW|BPF_IMM,1,BPF_PSEUDO_MAP_FD,0,fd),INS(0,0,0,0,0),
        INS(BPF_ALU64|BPF_MOV|BPF_X,2,10,0,0),INS(BPF_ALU64|BPF_ADD|BPF_K,2,0,0,-4),
        INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_map_lookup_elem),INS(BPF_JMP|BPF_JEQ|BPF_K,0,0,4,0),
        INS(BPF_LDX|BPF_MEM|BPF_DW,1,0,0,0),INS(BPF_ALU64|BPF_ADD|BPF_K,1,0,0,1),
        INS(BPF_STX|BPF_MEM|BPF_DW,0,1,0,0),INS(BPF_ALU64|BPF_MOV|BPF_X,0,1,0,0),
        INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    int prog=load(BPF_PROG_TYPE_SCHED_CLS,code,12);unsigned repeats[]={0,1,8,128,1024};__u64 total=0;
    for(unsigned i=0;i<5;i++) {
        struct run_attr a=request(prog,64);a.repeat=repeats[i];require("repeat execution",run(&a),0);
        total+=repeats[i]?repeats[i]:1;require("last iteration retval",a.retval,total);
        __u32 key=0;__u64 got=0;union bpf_attr q={0};q.map_fd=fd;q.key=(unsigned long)&key;q.value=(unsigned long)&got;
        require("read counter map",bpf(BPF_MAP_LOOKUP_ELEM,&q),0);require("exact side effect count",got,total);
        print("RUN_TIMING repeat=");number(repeats[i]);print(" ns=");number(a.duration);print("\n");bytes(64,0);
    }
    close_fd(prog);close_fd(fd);map_fd=-1;passed("repeat0/1/8/128/1024 execute exact map side effects");
}
static void boundaries(void)
{
    int fd=constant(BPF_PROG_TYPE_SCHED_CLS);struct run_attr a=request(fd,64);
    a.size_out=8;require("bounded short output",run(&a),-28);require("required output size",a.size_out,64);
    require("retval retained with short output",a.retval,0x1234);
    for(unsigned i=0;i<sizeof(output);i++)require("truncated output canary",output[i],i<8?packet[i]:0xa5);
    a=request(fd,64);a.size_out=0;require("zero capacity rejects copy",run(&a),-28);
    require("zero capacity reports real size",a.size_out,64);
    for(unsigned i=0;i<sizeof(output);i++)require("zero capacity canary",output[i],0xa5);
    a=request(fd,64);a.data_out=0;a.size_out=0;require("size-only output",run(&a),0);require("size query",a.size_out,64);
    a=request(fd,64);a.data_in=1;require("invalid input pointer",run(&a),-14);
    a=request(fd,64);a.data_out=1;require("invalid output pointer",run(&a),-14);
    a=request(fd,13);require("short Ethernet frame",run(&a),-22);
    a=request(fd,0);require("empty input",run(&a),-22);
    a=request(fd,4097);require("oversized input",run(&a),-22);
    a=request(fd,64);a.repeat=0xffffffffU;require("bounded repetition count",run(&a),-22);
    a=request(-1,64);require("bad program FD",run(&a),-9);
    struct {struct run_attr a;unsigned char extension[40];} extended={request(fd,64),{0}};
    require("zero future fields",syscall3(__NR_bpf,10,(long)&extended,sizeof(extended)),0);
    for(unsigned i=0;i<sizeof(extended.extension);i+=4) {
        extended.a=request(fd,64);extended.extension[i]=1;
        long rc=syscall3(__NR_bpf,10,(long)&extended,sizeof(extended));
        require("unknown nonzero extension rejected",rc==-22||rc==-7,1);extended.extension[i]=0;
    }
    close_fd(fd);fd=constant(BPF_PROG_TYPE_CGROUP_SKB);a=request(fd,64);
    require("unsupported program type",run(&a),-524);close_fd(fd);
    passed("capacity, user faults, invalid sizes/FD, bounded repeat and unknown extensions");
}
static void privileges(void)
{
    int fd=constant(BPF_PROG_TYPE_SCHED_CLS);long pid=call5(__NR_clone,17,0,0,0,0);
    if(pid<0)require("fork privilege check",pid,0);
    if(!pid) {
        require("drop group",syscall3(__NR_setresgid,65534,65534,65534),0);
        require("drop user",syscall3(__NR_setresuid,65534,65534,65534),0);
        struct {__u32 version,pid;} hdr={0x20080522,0};struct {__u32 effective,permitted,inheritable;} caps[2]={{0}};
        require("read dropped capabilities",syscall3(__NR_capget,(long)&hdr,(long)caps,0),0);
        require("no effective caps",caps[0].effective|caps[1].effective,0);
        struct run_attr a=request(fd,64);require("unprivileged owned FD test denied",run(&a),-1);finish(0);
    }
    int status=0;require("wait privilege child",call5(__NR_wait4,pid,(long)&status,0,0,0),pid);
    require("privilege child passed",status,0);close_fd(fd);passed("CAP_SYS_ADMIN required even with inherited valid program FD");
}
__attribute__((noreturn)) void _start(void)
{
    print("BPF_TEST_RUN_PROBE_BEGIN\n");
    for(unsigned i=0;i<sizeof(packet);i++)packet[i]=(i*13+7)&255;
    packet[12]=8;packet[13]=0;packet[14]=0x45;
    basics();packet_reader();mutation_and_relative();repetitions();boundaries();privileges();
    print("BPF_TEST_RUN_PROBE_PASSED groups=");number(groups);print("\n");finish(0);
}
