/* SPDX-License-Identifier: GPL-2.0-only
 * Actual TC helper50 execution and verifier tests. No interface attachment.
 * The builder supplies the unchanged TEST_RUN support with renamed entry.
 */
#include "bpf_test_run_library.c"
_Static_assert(BPF_FUNC_skb_adjust_room==50,"canonical helper number");
static struct bpf_insn vector[96];
static unsigned used;
static void emit(unsigned op,unsigned dst,unsigned src,int off,int imm)
{
    require("instruction vector capacity",used<96,1);
    vector[used++]=(struct bpf_insn)INS(op,dst,src,off,imm);
}
static void imm64(unsigned reg,__u64 value)
{
    emit(BPF_LD|BPF_DW|BPF_IMM,reg,0,0,(__u32)value);emit(0,0,0,0,(__u32)(value>>32));
}
static void call_room(int delta,unsigned mode,__u64 flags,int zero_extended)
{
    emit((zero_extended?BPF_ALU:BPF_ALU64)|BPF_MOV|BPF_K,2,0,0,delta);
    emit(BPF_ALU64|BPF_MOV|BPF_K,3,0,0,mode);imm64(4,flags);
    emit(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_skb_adjust_room);
}
static unsigned adjusted_byte(unsigned pos,unsigned offset,int delta)
{
    if(pos<offset)return packet[pos];
    if(delta>0&&pos<offset+(unsigned)delta)return 0;
    return packet[pos-delta];
}
static void make_packet(unsigned version,unsigned length)
{
    for(unsigned i=0;i<sizeof(packet);i++)packet[i]=(i*13+7)&255;
    packet[12]=version==6?0x86:8;packet[13]=version==6?0xdd:0;
    packet[14]=version==6?0x60:0x45;
    /* Set base-header lengths, without claiming a transmitted packet. */
    unsigned total=length-14;
    if(version==6){packet[18]=(total-40)>>8;packet[19]=total-40;}
    else {packet[16]=total>>8;packet[17]=total;}
}
static int program(unsigned type,int delta,unsigned mode,__u64 flags,unsigned input,
                   unsigned offset,int verify,int zero_extended)
{
    used=0;emit(BPF_ALU64|BPF_MOV|BPF_X,6,1,0,0);call_room(delta,mode,flags,zero_extended);
    if(verify) {
        unsigned size=input+delta;
        unsigned error=used;emit(BPF_JMP|BPF_JNE|BPF_K,0,0,0,0);
        emit(BPF_LDX|BPF_MEM|BPF_W,2,6,__builtin_offsetof(struct __sk_buff,len),0);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0xbad1);
        unsigned bad_len=used;emit(BPF_JMP|BPF_JNE|BPF_K,2,0,0,size);
        emit(BPF_LDX|BPF_MEM|BPF_W,7,6,__builtin_offsetof(struct __sk_buff,data),0);
        emit(BPF_LDX|BPF_MEM|BPF_W,8,6,__builtin_offsetof(struct __sk_buff,data_end),0);
        emit(BPF_ALU64|BPF_MOV|BPF_X,9,7,0,0);emit(BPF_ALU64|BPF_ADD|BPF_K,9,0,0,size);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0xbad2);
        unsigned bad_bound=used;emit(BPF_JMP|BPF_JGT|BPF_X,9,8,0,0);
        emit(BPF_LDX|BPF_MEM|BPF_B,2,7,size-1,0);
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0xbad3);
        unsigned bad_payload=used;emit(BPF_JMP|BPF_JNE|BPF_K,2,0,0,adjusted_byte(size-1,offset,delta));
        emit(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0);
        unsigned branches[]={error,bad_len,bad_bound,bad_payload};
        for(unsigned i=0;i<4;i++)vector[branches[i]].off=used-branches[i]-1;
    }
    emit(BPF_JMP|BPF_EXIT,0,0,0,0);return load(type,vector,used);
}
static void check_bytes(unsigned input,unsigned offset,int delta,unsigned capacity)
{
    unsigned size=input+delta;require("output fits local storage",size<=sizeof(output),1);
    for(unsigned i=0;i<sizeof(output);i++)
        require("prefix, insertion/removal, payload and canary",output[i],
            i<size&&i<capacity?adjusted_byte(i,offset,delta):0xa5);
}
static void positive(void)
{
    unsigned cases=0;unsigned types[]={BPF_PROG_TYPE_SCHED_CLS,BPF_PROG_TYPE_SCHED_ACT};
    int deltas[]={-8,-2,0,2,8,20,4094};
    for(unsigned v=4;v<=6;v+=2)for(unsigned t=0;t<2;t++) {
        unsigned off=14+(v==4?20:40),lengths[]={off,off+8,128,1514,4096};
        for(unsigned n=0;n<5;n++)for(unsigned h=0;h<7;h++) {
            int delta=deltas[h];unsigned size=lengths[n];
            if(delta<0&&(unsigned)(-delta)>size-off)continue;
            make_packet(v,size);
            int fd=program(types[t],delta,0,0,size,off,1,0);
            struct run_attr a=request(fd,size);require("execute NET room change",run(&a),0);
            require("helper and fresh-pointer proof",a.retval,0);require("actual adjusted length",a.size_out,size+delta);
            check_bytes(size,off,delta,sizeof(output));close_fd(fd);cases++;
        }
    }
    print("ADJUST_POSITIVE_CASES ");number(cases);print("\n");
    passed("IPv4/IPv6 NET growth/shrink/zero, two TC types, fresh pointers and full byte oracle");
}
static void clat_argument_and_fixed_base(void)
{
    for(unsigned width=0;width<2;width++) {
        make_packet(4,128);packet[14]=0x60; /* Metadata is IPv4 after helper31; bytes not rewritten yet. */
        int fd=program(BPF_PROG_TYPE_SCHED_CLS,-8,0,0,128,34,1,width);
        struct run_attr a=request(fd,128);require("CLAT signed/zero-extended delta",run(&a),0);
        require("CLAT uses metadata protocol base",a.retval,0);require("CLAT output length",a.size_out,120);
        check_bytes(128,34,-8,sizeof(output));close_fd(fd);
    }
    passed("actual CLAT r2=00000000fffffff8 and fixed IPv4 metadata base despite old IPv6 bytes");
}
static void rejected(void)
{
    struct {int delta;unsigned mode;__u64 flags;int error;} cases[]={
        {8,0,1,-22},{8,0,1ULL<<32,-22},{8,1,0,-524},{0,1,0,-524},
        {1,0,0,-22},{-1,0,0,-22},{4095,0,0,-22},{-4095,0,0,-22},
        {4096,0,0,-14},{-4096,0,0,-14},{(-2147483647-1),0,0,-14},{2147483647,0,0,-14},
        {-96,0,0,-524}};
    for(unsigned i=0;i<sizeof(cases)/sizeof(cases[0]);i++) {
        make_packet(4,128);int fd=program(BPF_PROG_TYPE_SCHED_CLS,cases[i].delta,cases[i].mode,cases[i].flags,128,34,0,0);
        struct run_attr a=request(fd,128);require("execute invalid helper request",run(&a),0);
        require("precise helper error",(__s32)a.retval,cases[i].error);require("prevalidation length unchanged",a.size_out,128);
        check_bytes(128,34,0,sizeof(output));close_fd(fd);
    }
    unsigned lengths[]={14,32,52};unsigned versions[]={4,4,6};
    for(unsigned i=0;i<3;i++) {
        make_packet(versions[i],lengths[i]);int fd=program(BPF_PROG_TYPE_SCHED_CLS,0,0,0,lengths[i],0,0,0);
        struct run_attr a=request(fd,lengths[i]);require("short base header execution",run(&a),0);
        require("short base header rejected",(__s32)a.retval,-524);check_bytes(lengths[i],0,0,sizeof(output));close_fd(fd);
    }
    make_packet(4,128);packet[12]=8;packet[13]=6;
    int fd=program(BPF_PROG_TYPE_SCHED_CLS,8,0,0,128,0,0,0);struct run_attr a=request(fd,128);
    require("unsupported EtherType execution",run(&a),0);require("unsupported protocol rejected",(__s32)a.retval,-524);
    check_bytes(128,0,0,sizeof(output));close_fd(fd);
    passed("flags/mode/odd/range/INT_MIN/protocol/header/shrink errors preserve prevalidation bytes");
}
static void bounded_output(void)
{
    make_packet(6,128);int fd=program(BPF_PROG_TYPE_SCHED_CLS,8,0,0,128,54,0,0);
    struct run_attr a=request(fd,128);a.repeat=3;require("repeat inserts three gaps",run(&a),0);
    require("repeated helper result",a.retval,0);require("repeated output size",a.size_out,152);
    check_bytes(128,54,24,sizeof(output));close_fd(fd);
    make_packet(4,128);fd=program(BPF_PROG_TYPE_SCHED_CLS,-8,0,0,128,34,1,1);a=request(fd,128);a.size_out=40;
    require("truncated modified output",run(&a),-28);require("required shrunken size",a.size_out,120);
    require("helper succeeded before ENOSPC",a.retval,0);check_bytes(128,34,-8,40);
    a=request(fd,128);a.data_out=0;a.size_out=0;require("adjusted size query",run(&a),0);require("query real size",a.size_out,120);
    close_fd(fd);passed("repeated mutation and output capacity use actual resulting packet");
}

/* Actual negative verifier vectors, shared with the retained helper43 probe. */
#include "adjust_room_verifier_vectors.c"

__attribute__((noreturn)) void _start(void)
{
    print("BPF_ADJUST_ROOM_PROBE_BEGIN\n");
    positive();clat_argument_and_fixed_base();rejected();bounded_output();wrong_contexts();stale_pointers();
    print("BPF_ADJUST_ROOM_PROBE_PASSED groups=");number(groups);print("\n");finish(0);
}
