/* SPDX-License-Identifier: GPL-2.0-only
 * Execute identical BPF vectors in interpreter/JIT/hardened-JIT modes.
 * The caller controls sysctls; this program changes none. It owns its maps,
 * AF_UNIX socketpairs and filters, never attaches to an interface or cgroup,
 * and never pins an object. Only use tail-call vectors with the fixed emitter.
 */
#define _start previous_probe_start
#include "bpf_runtime_probe.c"
#undef _start
#ifndef EXPECT_JIT
#error EXPECT_JIT must be selected by the builder
#endif
#if EXPECT_JIT != 0 && EXPECT_JIT != 1
#error EXPECT_JIT must be 0 or 1
#endif
#ifndef JIT_HOLD_SECONDS
#define JIT_HOLD_SECONDS 0
#endif

static struct bpf_insn code[4096];
static unsigned count,null_branch;
static int results=-1;
struct program_info {__u32 type,id;__u8 tag[8];__u32 jited_len,xlated_len;};
struct info_attr {__u32 fd,length;__u64 address;};
_Static_assert(sizeof(struct program_info)==24,"supported metadata prefix");
_Static_assert(sizeof(struct info_attr)==16,"metadata request ABI");

static long call5(long nr,long a,long b,long c,long d,long e)
{
    register long x8 __asm__("x8")=nr;register long x0 __asm__("x0")=a;
    register long x1 __asm__("x1")=b;register long x2 __asm__("x2")=c;
    register long x3 __asm__("x3")=d;register long x4 __asm__("x4")=e;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8),"r"(x1),"r"(x2),"r"(x3),"r"(x4) : "memory","cc");return x0;
}
static void close_fd(int fd) {require("close descriptor",syscall3(__NR_close,fd,0,0),0);}
static void emit(unsigned op,unsigned dst,unsigned src,int off,int imm)
{
    require("BPF vector instruction bound",count<4095,1);
    code[count++]=(struct bpf_insn)INS(op,dst,src,off,imm);
}
static void immediate(unsigned reg,__u64 value)
{
    emit(BPF_LD|BPF_DW|BPF_IMM,reg,0,0,(__u32)value);emit(0,0,0,0,(__u32)(value>>32));
}
static void load_map(unsigned reg,int fd)
{
    emit(BPF_LD|BPF_DW|BPF_IMM,reg,BPF_PSEUDO_MAP_FD,0,fd);emit(0,0,0,0,0);
}
static int create_map(unsigned type,unsigned value,unsigned entries)
{
    union bpf_attr a={0};a.map_type=type;a.key_size=4;a.value_size=value;a.max_entries=entries;
    long fd=bpf(BPF_MAP_CREATE,&a);if(fd<0)require("create JIT test map",fd,0);return fd;
}
static long map_operation(unsigned cmd,int fd,unsigned key,void *value)
{
    union bpf_attr a={0};a.map_fd=fd;a.key=(unsigned long)&key;a.value=(unsigned long)value;
    return bpf(cmd,&a);
}
static void begin_result(void)
{
    count=0;
    emit(BPF_ALU64|BPF_MOV|BPF_X,6,1,0,0); /* LD_ABS/IND also require ctx in R6. */
    emit(BPF_ST|BPF_MEM|BPF_W,10,0,-4,0);load_map(1,results);
    emit(BPF_ALU64|BPF_MOV|BPF_X,2,10,0,0);emit(BPF_ALU64|BPF_ADD|BPF_K,2,0,0,-4);
    emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_map_lookup_elem);
    null_branch=count;emit(BPF_JMP|BPF_JEQ|BPF_K,0,0,0,0);
    emit(BPF_ALU64|BPF_MOV|BPF_X,7,0,0,0);
}
static void store(unsigned word,unsigned reg)
{
    require("result word bound",word<32,1);emit(BPF_STX|BPF_MEM|BPF_DW,7,reg,word*8,0);
}
static void end_result(void)
{
    unsigned end=count;emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,64);emit(BPF_JMP|BPF_EXIT,0,0,0,0);
    code[null_branch].off=end-null_branch-1;
}
static struct program_info information(int fd)
{
    struct program_info p={0};struct info_attr a={fd,sizeof(p),(unsigned long)&p};
    require("read program metadata",syscall3(__NR_bpf,15,(long)&a,sizeof(a)),0);
    require("program info prefix",a.length,sizeof(p));require("socket filter type",p.type,BPF_PROG_TYPE_SOCKET_FILTER);
    require("program ID assigned",p.id>0,1);require("actual execution mode",p.jited_len>0,EXPECT_JIT);
    require("translated instruction length",p.xlated_len>=16 && p.xlated_len%8==0,1);return p;
}
static void hex_tag(const __u8 *tag)
{
    const char hex[]="0123456789abcdef";char text[17];
    for(unsigned i=0;i<8;i++){text[2*i]=hex[tag[i]>>4];text[2*i+1]=hex[tag[i]&15];}text[16]=0;print(text);
}
static void show_info(const char *name,struct program_info *p)
{
    print("JIT_PROGRAM name=");print(name);print(" id=");number(p->id);
    print(" jit=");number(p->jited_len);print(" xlat=");number(p->xlated_len);
    print(" tag=");hex_tag(p->tag);print("\n");
}
static int load_program(const char *name,struct program_info *info,int show)
{
    union bpf_attr a={0};memset(verifier_log,0,sizeof(verifier_log));
    a.prog_type=BPF_PROG_TYPE_SOCKET_FILTER;a.insns=(unsigned long)code;a.insn_cnt=count;a.license=(unsigned long)"GPL";
    /* Old verifier logs can fill a small buffer even for valid long vectors. */
    if(count<200){a.log_buf=(unsigned long)verifier_log;a.log_size=sizeof(verifier_log);a.log_level=1;}
    long fd=bpf(BPF_PROG_LOAD,&a);if(fd<0){print("Vector ");print(name);print(" instructions=");number(count);print("\n");require("load JIT vector",fd,0);}
    memset(verifier_log,0,sizeof(verifier_log));*info=information(fd);if(show)show_info(name,info);return fd;
}
static __u64 boot_clock(void)
{
    struct {long sec,nsec;} ts;require("read boottime",syscall3(__NR_clock_gettime,7,(long)&ts,0),0);
    return (__u64)ts.sec*1000000000ULL+ts.nsec;
}
static void execute(int fd,__u64 *values,__u64 *before,__u64 *after)
{
    __u64 clear[32]={0};require("clear result map",map_operation(BPF_MAP_UPDATE_ELEM,results,0,clear),0);
    int pair[2],program=fd;
    require("private packet socketpair",call5(__NR_socketpair,1,2,0,(long)pair,0),0);
    require("attach owned socket filter",call5(__NR_setsockopt,pair[0],1,50,(long)&program,sizeof(program)),0);
    require("nonblocking receive",syscall3(__NR_fcntl,pair[0],4,2048),0);
    unsigned char packet[32]={0x12,0x34,0x56,0x78,0x9a,0xbc,0xde,0xf0},received[32]={0};
    if(before)*before=boot_clock();
    require("send private test packet",syscall3(__NR_write,pair[1],(long)packet,sizeof(packet)),sizeof(packet));
    require("receive entire test packet",syscall3(__NR_read,pair[0],(long)received,sizeof(received)),sizeof(received));
    if(after)*after=boot_clock();
    for(unsigned i=0;i<sizeof(packet);i++)require("test packet unchanged",received[i],packet[i]);
    require("read execution results",map_operation(BPF_MAP_LOOKUP_ELEM,results,0,values),0);
    close_fd(pair[0]);close_fd(pair[1]);
}
static void maybe_hold(struct program_info *p)
{
#if JIT_HOLD_SECONDS > 0
    print("JIT_HOLD_BEGIN id=");number(p->id);print(" tag=");hex_tag(p->tag);print("\n");
    struct {long sec,nsec;} ts={JIT_HOLD_SECONDS,0};
    require("bounded live-program observation",syscall3(__NR_nanosleep,(long)&ts,0,0),0);
    print("JIT_HOLD_END id=");number(p->id);print("\n");
#else
    (void)p;
#endif
}
static void arithmetic(void)
{
    begin_result();
    immediate(8,0xffff0000ffffffffULL);emit(BPF_ALU|BPF_ADD|BPF_K,8,0,0,1);store(0,8);
    emit(BPF_ALU|BPF_MOV|BPF_K,8,0,0,-1);emit(BPF_ALU|BPF_RSH|BPF_K,8,0,0,31);store(1,8);
    immediate(8,0x8000000000000001ULL);emit(BPF_ALU64|BPF_ARSH|BPF_K,8,0,0,63);store(2,8);
    immediate(8,0x8000000000000001ULL);emit(BPF_ALU64|BPF_RSH|BPF_K,8,0,0,63);store(3,8);
    emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,1);emit(BPF_ALU64|BPF_MOV|BPF_K,9,0,0,63);
    emit(BPF_ALU64|BPF_LSH|BPF_X,8,9,0,0);store(4,8);
    immediate(8,0x123456789abcdef0ULL);immediate(9,0x100000001ULL);emit(BPF_ALU64|BPF_DIV|BPF_X,8,9,0,0);store(5,8);
    immediate(8,0x123456789abcdef0ULL);emit(BPF_ALU64|BPF_MOD|BPF_X,8,9,0,0);store(6,8);
    emit(BPF_ALU|BPF_MOV|BPF_K,8,0,0,0x12345678);emit(BPF_ALU|BPF_MUL|BPF_K,8,0,0,17);
    emit(BPF_ALU|BPF_XOR|BPF_K,8,0,0,0xa5a5a5a5U);store(7,8);
    emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,-1);emit(BPF_ALU64|BPF_MOV|BPF_K,9,0,0,1);
    emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,1);emit(BPF_JMP|BPF_JSGT|BPF_X,8,9,1,0);
    emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0);store(8,0);
    emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,1);emit(BPF_JMP|BPF_JGT|BPF_X,8,9,1,0);
    emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0);store(9,0);
    emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,0x11223344);emit(BPF_ALU|BPF_END|BPF_TO_BE,8,0,0,32);store(10,8);
    immediate(9,0xfedcba9887654321ULL);emit(BPF_ALU|BPF_MOV|BPF_X,8,9,0,0);store(11,8);
    emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,-128);emit(BPF_ALU64|BPF_MOV|BPF_K,9,0,0,7);
    emit(BPF_ALU64|BPF_ARSH|BPF_X,8,9,0,0);store(12,8);
    emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,-43);emit(BPF_ALU64|BPF_NEG,8,0,0,0);store(13,8);
    end_result();struct program_info p;int fd=load_program("arithmetic",&p,1);maybe_hold(&p);
    __u64 values[32];execute(fd,values,0,0);
    const __u64 expected[]={0,1,~0ULL,1,0x8000000000000000ULL,0x12345678,0x88888878,0x90dc185d,0,1,0x44332211,0x87654321,~0ULL,43};
    for(unsigned i=0;i<sizeof(expected)/sizeof(expected[0]);i++){
        if(values[i]!=expected[i]){print("Arithmetic result slot=");number(i);print("\n");}
        require("arithmetic/branch execution value",values[i]==expected[i],1);
    }
    close_fd(fd);
#if JIT_HOLD_SECONDS > 0
    print("JIT_HOLD_CLOSED id=");number(p.id);print(" tag=");hex_tag(p.tag);print("\n");
#endif
    print("PASS 32/64-bit arithmetic, zero extension, signed/unsigned branches and endian conversion\n");
}
static void packet_and_helpers(void)
{
    begin_result();
    emit(BPF_LD|BPF_ABS|BPF_W,0,0,0,0);store(0,0);
    emit(BPF_LD|BPF_ABS|BPF_H,0,0,0,4);store(1,0);
    emit(BPF_LD|BPF_ABS|BPF_B,0,0,0,6);store(2,0);
    emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,4);emit(BPF_LD|BPF_IND|BPF_B,0,8,0,3);store(3,0);
    /* Huawei's old socket-filter dispatcher does not expose skb_load_bytes.
     * Exercise its existing u32 helper and a full-width stack spill instead. */
    emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_get_prandom_u32);store(4,0);
    immediate(8,0xf0debc9a78563412ULL);emit(BPF_STX|BPF_MEM|BPF_DW,10,8,-16,0);
    emit(BPF_LDX|BPF_MEM|BPF_DW,8,10,-16,0);store(5,8);
    emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_ktime_get_boot_ns);store(6,0);
    emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_get_smp_processor_id);store(7,0);
    end_result();struct program_info p;int fd=load_program("packet_helpers",&p,1);__u64 values[32],before,after;
    execute(fd,values,&before,&after);
    const __u64 expected[]={0x12345678,0x9abc,0xde,0xf0};
    for(unsigned i=0;i<sizeof(expected)/sizeof(expected[0]);i++)require("packet/helper result",values[i]==expected[i],1);
    require("u32 helper return is zero extended",values[4]<=0xffffffffULL,1);
    require("full-width stack spill and reload",values[5]==0xf0debc9a78563412ULL,1);
    require("actual 64-bit boottime helper",values[6]>0xffffffffULL && values[6]+1000000>=before && values[6]<=after+1000000,1);
    require("actual CPU helper",values[7]<64,1);close_fd(fd);
    print("PASS packet ABS/IND loads, stack spill, u32 random, 64-bit boottime and CPU helpers\n");
}
static void tail_calls(void)
{
    int array=create_map(BPF_MAP_TYPE_PROG_ARRAY,4,3);struct program_info p;
    begin_result();emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,0xcafe);store(0,8);end_result();
    int callee=load_program("tail_callee",&p,1);
    require("install tail entry zero",map_operation(BPF_MAP_UPDATE_ELEM,array,0,&callee),0);
    require("install tail entry max-minus-one",map_operation(BPF_MAP_UPDATE_ELEM,array,2,&callee),0);
    const __u64 indices[]={0,2,1,3,0x80000000ULL,0xffffffffULL,0x100000000ULL,0x100000002ULL,0x100000003ULL,0xffffffff00000000ULL};
    const char *names[]={"tail_0","tail_max_minus_1","tail_empty","tail_max","tail_sign_bit","tail_u32_max","tail_high32_low0","tail_high32_low2","tail_high32_low3","tail_high32_max_low0"};
    for(unsigned i=0;i<sizeof(indices)/sizeof(indices[0]);i++) {
        begin_result();emit(BPF_ALU64|BPF_MOV|BPF_X,1,6,0,0);load_map(2,array);immediate(3,indices[i]);
        emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_tail_call);
        emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,0xbad);store(0,8);end_result();
        int parent=load_program(names[i],&p,1);__u64 values[32];execute(parent,values,0,0);
        __u32 low=indices[i];__u64 expected=(low==0 || low==2)?0xcafe:0xbad;
        require("tail-call effective-u32 boundary result",values[0],expected);close_fd(parent);
    }
    require("delete tail entry zero",map_operation(BPF_MAP_DELETE_ELEM,array,0,0),0);
    require("delete tail entry last",map_operation(BPF_MAP_DELETE_ELEM,array,2,0),0);close_fd(callee);
    begin_result();emit(BPF_LDX|BPF_MEM|BPF_DW,8,7,0,0);emit(BPF_ALU64|BPF_ADD|BPF_K,8,0,0,1);store(0,8);
    emit(BPF_ALU64|BPF_MOV|BPF_X,1,6,0,0);load_map(2,array);emit(BPF_ALU64|BPF_MOV|BPF_K,3,0,0,0);
    emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_tail_call);end_result();
    int self=load_program("tail_depth",&p,1);require("install bounded self-tail program",map_operation(BPF_MAP_UPDATE_ELEM,array,0,&self),0);
    __u64 values[32];execute(self,values,0,0);
    /* Legacy code tests count > 32 before increment: 33 tails + initial entry. */
    require("legacy bounded tail-call depth",values[0],34);
    require("break self-tail map reference",map_operation(BPF_MAP_DELETE_ELEM,array,0,0),0);
    close_fd(self);close_fd(array);
    print("PASS tail-call indices including high32 values, empty slots and legacy depth34\n");
}
static void large_program_cycles(void)
{
    begin_result();emit(BPF_ALU64|BPF_MOV|BPF_K,8,0,0,0);
    for(unsigned i=0;i<1200;i++)emit(BPF_ALU64|BPF_ADD|BPF_K,8,0,0,1);
    store(0,8);end_result();__u8 first_tag[8]={0};unsigned min_bytes=~0U,max_bytes=0;
    for(unsigned i=0;i<32;i++) {
        struct program_info p;int fd=load_program("large_1200_adds",&p,i==0);
        if(i==0)memcpy(first_tag,p.tag,sizeof(first_tag));
        for(unsigned n=0;n<sizeof(first_tag);n++)require("repeat-load normalized tag",p.tag[n],first_tag[n]);
        if(EXPECT_JIT)require("JIT image spans multiple pages",p.jited_len>4096,1);
        if(p.jited_len<min_bytes)min_bytes=p.jited_len;if(p.jited_len>max_bytes)max_bytes=p.jited_len;
        __u64 values[32];execute(fd,values,0,0);require("large program arithmetic",values[0],1200);close_fd(fd);
    }
    print("PASS 32 large-program load/execute/close cycles; JIT byte range=");number(min_bytes);print("..");number(max_bytes);print("\n");
}
__attribute__((noreturn)) void _start(void)
{
    print("BPF JIT execution probe EXPECT_JIT=");number(EXPECT_JIT);print("\n");
    results=create_map(BPF_MAP_TYPE_ARRAY,32*sizeof(__u64),1);
    arithmetic();packet_and_helpers();tail_calls();large_program_cycles();close_fd(results);results=-1;
    print("BPF_JIT_PROBE_PASSED\n");finish(0);
}
