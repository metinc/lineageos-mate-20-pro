/* SPDX-License-Identifier: GPL-2.0-only
 * Admission-only regression: load/inspect/close private BPF programs.
 * No test program is executed, attached, pinned or sent any packet.
 */
#include "bpf_xadd_probe_library.c"
static unsigned admitted,rejected;

static int contains(const char *text,const char *needle)
{
 for(;*text;text++) { const char *a=text,*b=needle;while(*a&&*b&&*a==*b){a++;b++;}if(!*b)return 1; }
 return 0;
}
static void check_admission(const char *name,int accept,const char *reason)
{
 union bpf_attr attr={0};memset(verifier_log,0,sizeof(verifier_log));
 attr.prog_type=BPF_PROG_TYPE_SCHED_CLS;attr.insn_cnt=count;attr.insns=(unsigned long)code;
 attr.license=(unsigned long)"GPL";attr.log_buf=(unsigned long)verifier_log;
 attr.log_size=sizeof(verifier_log);attr.log_level=1;
 long fd=bpf(BPF_PROG_LOAD,&attr);verifier_log[sizeof(verifier_log)-1]=0;
 if(fd>=0) {
  keep(fd);
  struct program_prefix info={0};struct {__u32 fd,len;__u64 ptr;} query={fd,sizeof(info),(unsigned long)&info};
  long rc=sc3(__NR_bpf,15,(long)&query,sizeof(query));close_owned(fd);
  require("program metadata",rc,0);require("actual admission JIT mode",info.jit_len>0,EXPECT_JIT);
  require(name,accept,1);admitted++;
 } else {
  require(name,accept,0);require("expected verifier error",fd==-13||fd==-22,1);
  require("specific verifier rejection",contains(verifier_log,reason),1);rejected++;
 }
 memset(verifier_log,0,sizeof(verifier_log));
 print("ALIGNMENT_CASE name=");print(name);print(" accepted=");number(fd>=0);
 print(" expected=");number(accept);print(" executed=0\n");
}
static void map_case(int map,int width,int adjustment,int off,int adjusted,int ordinary,int accept,const char *reason)
{
 unsigned jump=begin_program(map);
 if(adjusted)emit(INS(BPF_ALU64|BPF_ADD|BPF_K,6,0,0,adjustment));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,1,0,0,1));
 if(ordinary)emit(INS(BPF_LDX|BPF_MEM|width,0,6,off,0));
 else emit(INS(BPF_STX|BPF_XADD|width,6,1,off,0));
 end_program(jump);check_admission(ordinary?"ordinary-adjusted-map":"map-atomic",accept,reason);
}
static void variable_map(int map,int width,int shifted,int ordinary)
{
 unsigned jump=begin_program(map);
 emit(INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_get_prandom_u32));
 emit(INS(BPF_ALU64|BPF_AND|BPF_K,0,0,0,7));
 if(shifted)emit(INS(BPF_ALU64|BPF_LSH|BPF_K,0,0,0,3));
 emit(INS(BPF_ALU64|BPF_ADD|BPF_X,6,0,0,0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,1,0,0,1));
 if(ordinary)emit(INS(BPF_LDX|BPF_MEM|width,0,6,0,0));
 else emit(INS(BPF_STX|BPF_XADD|width,6,1,0,0));
 end_program(jump);
 check_admission(ordinary?"ordinary-variable-map":shifted?"variable-aligned-map-conservative":"variable-map-atomic",
                 ordinary,"BPF_XADD adjusted map alignment is not known");
}
static void packet_case(int width,int off,int ordinary,int end)
{
 count=0;
 emit(INS(BPF_LDX|BPF_MEM|BPF_W,2,1,__builtin_offsetof(struct __sk_buff,data),0));
 emit(INS(BPF_LDX|BPF_MEM|BPF_W,3,1,__builtin_offsetof(struct __sk_buff,data_end),0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_X,4,2,0,0));emit(INS(BPF_ALU64|BPF_ADD|BPF_K,4,0,0,64));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0));unsigned branch=count;
 emit(INS(BPF_JMP|BPF_JGT|BPF_X,4,3,0,0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,5,0,0,1));
 if(ordinary)emit(INS(BPF_LDX|BPF_MEM|width,0,2,off,0));
 else emit(INS(BPF_STX|BPF_XADD|width,end?3:2,5,off,0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0));
 code[branch].off=count-branch-1;emit(INS(BPF_JMP|BPF_EXIT,0,0,0,0));
 check_admission(ordinary?"ordinary-packet":"packet-atomic",ordinary,"BPF_XADD packet access is not allowed");
}
static void stack_case(int width,int derived,int off,int initialize,int accept,const char *reason)
{
 count=0;
 if(initialize)emit(INS(BPF_ST|BPF_MEM|BPF_DW,10,0,-16,0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,1,0,0,1));
 if(derived){emit(INS(BPF_ALU64|BPF_MOV|BPF_X,6,10,0,0));emit(INS(BPF_ALU64|BPF_ADD|BPF_K,6,0,0,-16));}
 emit(INS(BPF_STX|BPF_XADD|width,derived?6:10,1,derived?off:-16+off,0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0));emit(INS(BPF_JMP|BPF_EXIT,0,0,0,0));
 check_admission("stack-atomic",accept,reason);
}
__attribute__((noreturn)) void _start(void)
{
 require("root",sc3(__NR_getuid,0,0,0),0);
 require("requested JIT",read_setting("/proc/sys/net/core/bpf_jit_enable"),EXPECT_JIT);
 require("requested hardening",read_setting("/proc/sys/net/core/bpf_jit_harden"),EXPECT_HARDEN);
 union bpf_attr attr={0};attr.map_type=BPF_MAP_TYPE_ARRAY;attr.key_size=4;attr.value_size=128;attr.max_entries=1;
 int map=keep(bpf(BPF_MAP_CREATE,&attr));
 const int bases[]={0,1,3,4,8,16,40,64},offsets[]={-8,-4,-1,0,1,3,4,7,8};
 for(int dw=0;dw<2;dw++) {
  int width=dw?BPF_DW:BPF_W,bytes=dw?8:4;
  for(unsigned b=0;b<sizeof(bases)/sizeof(bases[0]);b++)for(unsigned o=0;o<sizeof(offsets)/sizeof(offsets[0]);o++) {
   int target=bases[b]+offsets[o];if(target<0||target+bytes>128)continue;
   map_case(map,width,bases[b],offsets[o],1,0,target%bytes==0,"BPF_XADD misaligned adjusted map access");
  }
  for(int off=0;off<8;off++)map_case(map,width,0,off,0,0,off%bytes==0,"misaligned access");
  map_case(map,width,1,0,1,1,1,"");
  map_case(map,width,128,0,1,0,0,"invalid access to map value");
  map_case(map,width,0,128,0,0,0,"invalid access to map value");
  for(int shifted=0;shifted<2;shifted++){variable_map(map,width,shifted,0);variable_map(map,width,shifted,1);}
  for(int off=0;off<8;off++){packet_case(width,off,0,0);packet_case(width,off,1,0);}
  packet_case(width,0,0,1);
  for(int derived=0;derived<2;derived++) {
   stack_case(width,derived,0,1,1,"");stack_case(width,derived,1,1,0,"misaligned access");
   stack_case(width,derived,0,0,0,"invalid read from stack");
  }
 }
 for(int variant=0;variant<3;variant++) {
  unsigned jump=begin_program(map);emit(INS(BPF_ALU64|BPF_MOV|BPF_K,1,0,0,1));
  emit(INS(BPF_STX|BPF_XADD|(variant==0?BPF_B:variant==1?BPF_H:BPF_W),6,1,0,variant==2?1:0));
  /* Nonzero imm is rejected by do_check's outer STX guard first. */
  end_program(jump);check_admission("reserved-atomic-fields",0,
    variant==2?"BPF_STX uses reserved fields":"BPF_XADD uses reserved fields");
 }
 close_owned(map);require("all descriptors closed",owned_count,0);
 print("ATOMIC_ALIGNMENT_ADMISSION_PASSED total=");number(admitted+rejected);
 print(" accepted=");number(admitted);print(" rejected=");number(rejected);
 print(" executed=0 owned_fds_closed=1\n");finish(0);
}
