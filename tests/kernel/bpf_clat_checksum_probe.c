/* SPDX-License-Identifier: GPL-2.0-only
 * Execute the signed one-shot CLAT harness with owned program/map descriptors.
 * Original BPF instruction streams receive only standard map-FD relocations.
 */
#include "bpf_test_run_library.c"
#if PROGRAM_MODE
#include "clat_checksum_vectors.c"
#endif

struct ingress_key { __u32 iif; __u8 prefix[16],local6[16]; };
struct ingress_value { __u32 oif; __u8 local4[4]; __u64 packets,bytes; };
_Static_assert(sizeof(struct ingress_key)==36,"CLAT key ABI");
_Static_assert(sizeof(struct ingress_value)==24,"CLAT value ABI");
static char params[192];
static unsigned params_used;
static void parameter(const char *name,unsigned value)
{
    if(params_used)params[params_used++]=' ';
    while(*name)params[params_used++]=*name++;
    params[params_used++]='=';
    char digits[12];unsigned n=0;
    do { digits[n++]='0'+value%10;value/=10; } while(value);
    while(n)params[params_used++]=digits[--n];
    params[params_used]=0;
}

static long read_parameter(const char *name,__u64 *result)
{
    char path[128]="/sys/module/lya_clat_checksum_test/parameters/";unsigned n=0;
    while(path[n])n++;
    while(*name)path[n++]=*name++;
    path[n]=0;
    long fd=syscall3(__NR_openat,-100,(long)path,0);
    if(fd<0)return fd;
    char text[32];long size=syscall3(__NR_read,fd,(long)text,sizeof(text));
    long closed=syscall3(__NR_close,fd,0,0);
    if(closed)return closed;
    if(size<2||size>=32||text[size-1]!='\n')return -22;
    __u64 number=0;
    for(long i=0;i<size-1;i++) {
        if(text[i]<'0'||text[i]>'9'||number>(~(__u64)0-(text[i]-'0'))/10)return -22;
        number=number*10+text[i]-'0';
    }
    *result=number;return 0;
}

#if PROGRAM_MODE
static char clat_log[1048576];
static int load_clat(struct clat_vector *v,int map)
{
    struct bpf_insn *rel=&v->code[v->relocation];
    require("map relocation opcode",rel->code,BPF_LD|BPF_DW|BPF_IMM);
    require("map relocation original source",rel->src_reg,0);
    require("map relocation zero upper",rel[1].code,0);
    rel->src_reg=BPF_PSEUDO_MAP_FD;rel->imm=map;rel[1].imm=0;
    union bpf_attr a={0};memset(clat_log,0,sizeof(clat_log));
    a.prog_type=BPF_PROG_TYPE_SCHED_CLS;a.insn_cnt=v->count;
    a.insns=(unsigned long)v->code;a.license=(unsigned long)clat_license;
    a.log_buf=(unsigned long)clat_log;a.log_size=sizeof(clat_log);a.log_level=1;
    long fd=bpf(BPF_PROG_LOAD,&a);
    print("CLAT_LOAD ");print(v->section);print(" result=");number(fd<0?fd:0);print("\n");
    if(fd<0) { clat_log[sizeof(clat_log)-1]=0;print(clat_log);require("load compiled CLAT",fd,0); }
    struct program_prefix info={0};
    struct { __u32 fd,len;__u64 pointer; } q={fd,sizeof(info),(unsigned long)&info};
    require("read CLAT mode",syscall3(__NR_bpf,15,(long)&q,sizeof(q)),0);
    require("CLAT program type",info.type,BPF_PROG_TYPE_SCHED_CLS);
    print("CLAT_ACTUAL_JIT ");print(v->section);print(" bytes=");number(info.jit_len);print("\n");
    return fd;
}
#endif

__attribute__((noreturn)) void _start(void)
{
    print("CLAT_CHECKSUM_PROBE_BEGIN program_mode=");number(PROGRAM_MODE);
    print(" fragments=");number(ALLOW_FRAGMENTS);print("\n");
    require("root",syscall3(__NR_getuid,0,0,0),0);
    struct bpf_insn constant[]={INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    /* This descriptor supplies verifier ops only; the native helper path does
     * not run it. Do not use load(), which asserts a requested JIT mode. */
    union bpf_attr a={0};a.prog_type=BPF_PROG_TYPE_SCHED_CLS;a.insn_cnt=2;
    a.insns=(unsigned long)constant;a.license=(unsigned long)"GPL";
    long provider=bpf(BPF_PROG_LOAD,&a);
    if(provider<0)require("load helper provider",provider,0);
    parameter("prog_fd",provider);
#if PROGRAM_MODE
    struct ingress_key key={.iif=4242,.prefix={0,0x64,0xff,0x9b},
        .local6={0,0x64,0xff,0x9b,0,0,0,0,0,0,0,0,192,0,2,2}};
    struct ingress_value value={.local4={192,0,2,2}};
    memset(&a,0,sizeof(a));a.map_type=BPF_MAP_TYPE_HASH;a.key_size=sizeof(key);
    a.value_size=sizeof(value);a.max_entries=16;
    long map=bpf(BPF_MAP_CREATE,&a);if(map<0)require("private CLAT map",map,0);map_fd=map;
    memset(&a,0,sizeof(a));a.map_fd=map;a.key=(unsigned long)&key;a.value=(unsigned long)&value;
    a.flags=BPF_NOEXIST;require("initialize no-redirect map",bpf(BPF_MAP_UPDATE_ELEM,&a),0);
    int raw=load_clat(&clat_vectors[ALLOW_FRAGMENTS*2],map);
    int ether=load_clat(&clat_vectors[ALLOW_FRAGMENTS*2+1],map);
    parameter("program_mode",1);parameter("raw_fd",raw);parameter("ether_fd",ether);
    parameter("test_ifindex",4242);parameter("allow_fragments",ALLOW_FRAGMENTS);
#endif
    long module=syscall3(__NR_openat,-100,(long)"/data/local/tmp/lya-kernel-test/lya_clat_checksum_test.ko",0);
    if(module<0)require("open signed CLAT harness",module,0);
    long result=syscall3(__NR_finit_module,module,(long)params,0);
    long module_closed=syscall3(__NR_close,module,0,0);
    if(result)require("signed CLAT harness init",result,0);
    const char *names[]={"passed_tests","observed_packets","observed_bytes","raw_packets","raw_bytes","ether_packets","ether_bytes"};
    __u64 values[7]={0};long read_errors[7];
    for(unsigned i=0;i<7;i++)read_errors[i]=read_parameter(names[i],&values[i]);
    /* Always unload before asserting parameters or map counters. */
    long unload=syscall3(__NR_delete_module,(long)"lya_clat_checksum_test",2048,0);
    require("unload CLAT harness",unload,0);
    require("close harness file",module_closed,0);
    for(unsigned i=0;i<7;i++) { require("read harness parameter",read_errors[i],0);print(names[i]);print("=");number(values[i]);print("\n"); }
    require("exact harness case count",values[0],EXPECTED_CASES);
#if PROGRAM_MODE
    memset(&a,0,sizeof(a));memset(&value,0,sizeof(value));a.map_fd=map;
    a.key=(unsigned long)&key;a.value=(unsigned long)&value;
    require("read actual CLAT counters",bpf(BPF_MAP_LOOKUP_ELEM,&a),0);
    require("CLAT oif remains zero",value.oif,0);
    const __u8 local4[]={192,0,2,2};
    for(unsigned i=0;i<4;i++)require("CLAT destination unchanged",value.local4[i],local4[i]);
    require("actual packet counter",value.packets,values[1]);
    require("actual byte counter",value.bytes,values[2]);
    require("per-layout packet totals",values[1],values[3]+values[5]);
    require("per-layout byte totals",values[2],values[4]+values[6]);
    require("actual programs processed cases",value.packets,EXPECTED_CASES);
    print("CLAT_MAP_COUNTERS packets=");number(value.packets);print(" bytes=");number(value.bytes);print("\n");
    close_fd(raw);close_fd(ether);close_fd(map);map_fd=-1;
#endif
    close_fd(provider);
    long gone=syscall3(__NR_openat,-100,(long)"/sys/module/lya_clat_checksum_test/parameters/passed_tests",0);
    if(gone>=0)close_fd(gone);
    require("CLAT harness absent",gone,-2);
    print("CLAT_CHECKSUM_PROBE_PASSED cases=");number(EXPECTED_CASES);print(" unloaded=1\n");finish(0);
}
