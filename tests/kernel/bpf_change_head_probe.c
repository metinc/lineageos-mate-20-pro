/* SPDX-License-Identifier: GPL-2.0-only
 * Actual helper43 execution and verifier boundaries on synthetic TC packets.
 * The generated library is the retained TEST_RUN probe with only its entry
 * point renamed; neither prior source nor prior artifacts are changed.
 */
#include "bpf_test_run_library.c"

static struct bpf_insn vector[96];
static unsigned used;
static void emit(unsigned op,unsigned dst,unsigned src,int off,int imm)
{
    require("instruction vector capacity",used<96,1);
    vector[used++]=(struct bpf_insn)INS(op,dst,src,off,imm);
}
static void imm64(unsigned reg,__u64 value)
{
    emit(BPF_LD|BPF_DW|BPF_IMM,reg,0,0,(__u32)value);
    emit(0,0,0,0,(__u32)(value>>32));
}
static void call_head(unsigned head,__u64 flags)
{
    emit(BPF_ALU64|BPF_MOV|BPF_K,2,0,0,head);imm64(3,flags);
    emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_skb_change_head);
}
static int program(unsigned type,unsigned head,__u64 flags,unsigned input,int verify)
{
    used=0;emit(BPF_ALU64|BPF_MOV|BPF_X,6,1,0,0);call_head(head,flags);
    if(verify) {
        unsigned error=used;emit(BPF_JMP|BPF_JNE|BPF_K,0,0,0,0);
        emit(BPF_LDX|BPF_MEM|BPF_W,2,6,__builtin_offsetof(struct __sk_buff,len),0);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0xbad1);
        unsigned bad_len=used;emit(BPF_JMP|BPF_JNE|BPF_K,2,0,0,input+head);
        emit(BPF_LDX|BPF_MEM|BPF_W,7,6,__builtin_offsetof(struct __sk_buff,data),0);
        emit(BPF_LDX|BPF_MEM|BPF_W,8,6,__builtin_offsetof(struct __sk_buff,data_end),0);
        emit(BPF_ALU64|BPF_MOV|BPF_X,9,7,0,0);emit(BPF_ALU64|BPF_ADD|BPF_K,9,0,0,head+1);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0xbad2);
        unsigned bad_bound=used;emit(BPF_JMP|BPF_JGT|BPF_X,9,8,0,0);
        emit(BPF_LDX|BPF_MEM|BPF_B,2,7,head,0);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0xbad3);
        unsigned bad_payload=used;emit(BPF_JMP|BPF_JNE|BPF_K,2,0,0,7);
        emit(BPF_LDX|BPF_MEM|BPF_B,2,7,0,0);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0xbad4);
        unsigned bad_prefix=used;emit(BPF_JMP|BPF_JNE|BPF_K,2,0,0,head?0:7);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0);
        for(unsigned i=0;i<5;i++) {
            unsigned at=((unsigned[]){error,bad_len,bad_bound,bad_payload,bad_prefix})[i];
            vector[at].off=used-at-1;
        }
    }
    emit(BPF_JMP|BPF_EXIT,0,0,0,0);return load(type,vector,used);
}
static void grown_bytes(unsigned input,unsigned head,unsigned capacity)
{
    unsigned size=input+head;require("test output fits local buffer",size<=sizeof(output),1);
    for(unsigned i=0;i<sizeof(output);i++) {
        unsigned expected=i<capacity&&i<size?(i<head?0:packet[i-head]):0xa5;
        require("zero prefix, preserved payload and output canaries",output[i],expected);
    }
    require("input packet not modified",packet[14],0x45);
}
static void growth(void)
{
    unsigned types[]={BPF_PROG_TYPE_SCHED_CLS,BPF_PROG_TYPE_SCHED_ACT};
    unsigned inputs[]={14,64,1500,1514,4096},heads[]={0,1,14,64,4096};
    for(unsigned t=0;t<2;t++)for(unsigned i=0;i<5;i++)for(unsigned h=0;h<5;h++) {
        int fd=program(types[t],heads[h],0,inputs[i],1);struct run_attr a=request(fd,inputs[i]);
        require("execute head growth",run(&a),0);require("helper and reloaded pointer checks",a.retval,0);
        require("new output length",a.size_out,inputs[i]+heads[h]);grown_bytes(inputs[i],heads[h],sizeof(output));close_fd(fd);
    }
    passed("50 TC vectors: zero/1/14/64/4096 growth, five input lengths, fresh packet pointers");
}
static void rejection(void)
{
    struct {__u32 head;__u64 flags;} cases[]={{14,1},{14,1ULL<<32},{0,~0ULL},{0xffffffffU,0},{0x80000000U,0},{65536,0}};
    for(unsigned i=0;i<sizeof(cases)/sizeof(cases[0]);i++) {
        int fd=program(BPF_PROG_TYPE_SCHED_CLS,cases[i].head,cases[i].flags,64,0);
        struct run_attr a=request(fd,64);require("execute rejected helper request",run(&a),0);
        require("actual helper EINVAL",(__s32)a.retval,-22);require("error preserves length",a.size_out,64);
        grown_bytes(64,0,sizeof(output));close_fd(fd);
    }
    passed("nonzero flags including high32, overflow and oversized growth preserve input/output");
}
static void repeated_and_truncated(void)
{
    int fd=program(BPF_PROG_TYPE_SCHED_CLS,14,0,64,0);struct run_attr a=request(fd,64);a.repeat=3;
    require("repeated real header growth",run(&a),0);require("last helper return",a.retval,0);
    require("repeat accumulates three headers",a.size_out,106);grown_bytes(64,42,sizeof(output));close_fd(fd);
    fd=program(BPF_PROG_TYPE_SCHED_CLS,14,0,64,1);a=request(fd,64);a.size_out=13;
    require("short output after growth",run(&a),-28);require("grown required capacity",a.size_out,78);
    require("successful helper with truncated copy",a.retval,0);grown_bytes(64,14,13);
    a=request(fd,64);a.data_out=0;a.size_out=0;require("grown output size query",run(&a),0);
    require("size query measures growth",a.size_out,78);require("size query helper result",a.retval,0);
    close_fd(fd);passed("repeated growth and bounded output report actual resulting size");
}
static long verifier(unsigned type)
{
    union bpf_attr a={0};a.prog_type=type;a.insn_cnt=used;a.insns=(unsigned long)vector;
    a.license=(unsigned long)"GPL";memset(verifier_log,0,sizeof(verifier_log));
    a.log_buf=(unsigned long)verifier_log;a.log_size=sizeof(verifier_log);a.log_level=1;
    return bpf(BPF_PROG_LOAD,&a);
}
static void wrong_contexts(void)
{
    unsigned types[]={BPF_PROG_TYPE_SOCKET_FILTER,BPF_PROG_TYPE_XDP,BPF_PROG_TYPE_CGROUP_SKB};
    for(unsigned i=0;i<3;i++) {
        used=0;call_head(14,0);emit(BPF_JMP|BPF_EXIT,0,0,0,0);
        long fd=verifier(types[i]);if(fd>=0)close_fd(fd);
        require("non-TC helper rejection",fd,-22);
        require("helper43 unavailable in wrong context",contains(verifier_log,"unknown func 43"),1);
        memset(verifier_log,0,sizeof(verifier_log));
    }
    passed("SOCKET_FILTER/XDP/CGROUP_SKB reject helper43");
}
static void stale_pointers(void)
{
    for(unsigned spill=0;spill<2;spill++)for(unsigned flags=0;flags<2;flags++) {
        used=0;emit(BPF_ALU64|BPF_MOV|BPF_X,6,1,0,0);
        emit(BPF_LDX|BPF_MEM|BPF_W,7,1,__builtin_offsetof(struct __sk_buff,data),0);
        emit(BPF_LDX|BPF_MEM|BPF_W,8,1,__builtin_offsetof(struct __sk_buff,data_end),0);
        emit(BPF_ALU64|BPF_MOV|BPF_X,9,7,0,0);emit(BPF_ALU64|BPF_ADD|BPF_K,9,0,0,1);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0);unsigned bounds=used;emit(BPF_JMP|BPF_JGT|BPF_X,9,8,0,0);
        if(spill)emit(BPF_STX|BPF_MEM|BPF_DW,10,7,-8,0);
        call_head(14,flags);
        if(spill)emit(BPF_LDX|BPF_MEM|BPF_DW,7,10,-8,0);
        emit(BPF_LDX|BPF_MEM|BPF_B,0,7,0,0);
        vector[bounds].off=used-bounds-1;emit(BPF_JMP|BPF_EXIT,0,0,0,0);
        long fd=verifier(BPF_PROG_TYPE_SCHED_CLS);if(fd>=0)close_fd(fd);
        require("stale packet pointer denied",fd<0,1);
        require("rejection is memory proof failure",contains(verifier_log,"invalid") && !contains(verifier_log,"unknown func"),1);
        print("VERIFIER_STALE_REJECT spill=");number(spill);print(" flags=");number(flags);print(" errno=");number(fd);print("\n");
        memset(verifier_log,0,sizeof(verifier_log));
    }
    passed("register and spilled packet pointers invalidated even on helper error paths");
}
__attribute__((noreturn)) void _start(void)
{
    print("BPF_CHANGE_HEAD_PROBE_BEGIN\n");
    for(unsigned i=0;i<sizeof(packet);i++)packet[i]=(i*13+7)&255;
    packet[12]=8;packet[13]=0;packet[14]=0x45;
    growth();rejection();repeated_and_truncated();wrong_contexts();stale_pointers();
    print("BPF_CHANGE_HEAD_PROBE_PASSED groups=");number(groups);print("\n");finish(0);
}
