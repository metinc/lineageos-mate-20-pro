static struct bpf_verifier_env fresh(void)
{
 struct bpf_verifier_env env={0};env.allow_ptr_leaks=true;
 env.cur_state.regs[1].type=CONST_IMM;
 env.cur_state.regs[2].type=PTR_TO_MAP_VALUE_ADJ;
 reads=writes=read_error=write_error=0;
 return env;
}
static struct bpf_insn atomic_insn(int width,int off)
{
 return (struct bpf_insn){.code=BPF_STX|BPF_XADD|width,.dst_reg=2,.src_reg=1,.off=off};
}
int main(void)
{
 for(int dw=0;dw<2;dw++) {
  int width=dw?BPF_DW:BPF_W,bytes=dw?8:4;
  for(int base=0;base<=128;base++)for(int off=-128;off<=128;off++) {
   struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(width,off);
   env.cur_state.regs[2].min_value=env.cur_state.regs[2].max_value=base;
   int expected=(base+off)%bytes ? -EACCES : 0;
   CHECK(check_xadd(&env,&insn)==expected);
   CHECK(reads==(expected==0));CHECK(writes==(expected==0));
  }
  for(int base=0;base<64;base+=bytes) {
   struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(width,0);
   env.cur_state.regs[2].min_value=base;env.cur_state.regs[2].max_value=base+bytes;
   CHECK(check_xadd(&env,&insn)==-EACCES);CHECK(reads==0&&writes==0);
  }
  const s64 invalid[]={-1, BPF_REGISTER_MAX_RANGE, INT64_MAX};
  for(unsigned i=0;i<sizeof(invalid)/sizeof(invalid[0]);i++) {
   struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(width,0);
   env.cur_state.regs[2].min_value=invalid[i];env.cur_state.regs[2].max_value=(u64)invalid[i];
   CHECK(check_xadd(&env,&insn)==-EACCES);CHECK(reads==0&&writes==0);
  }
  for(int kind=0;kind<2;kind++)for(int off=0;off<16;off++) {
   struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(width,off);
   env.cur_state.regs[2].type=kind?PTR_TO_PACKET_END:PTR_TO_PACKET;
   CHECK(check_xadd(&env,&insn)==-EACCES);CHECK(reads==0&&writes==0);
   if(!kind&&CONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS)
    CHECK(check_ptr_alignment(&env,&env.cur_state.regs[2],off,bytes)==0);
  }
  for(int type=0;type<3;type++)for(int off=-32;off<=32;off++) {
   struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(width,off);
   env.cur_state.regs[2].type=type==0?PTR_TO_MAP_VALUE:type==1?FRAME_PTR:PTR_TO_STACK;
   env.cur_state.regs[2].imm=type==2?-16:0;
   CHECK(check_xadd(&env,&insn)==(off%bytes?-EACCES:0));
  }
  for(int fail=0;fail<2;fail++) {
   struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(width,0);
   if(fail)write_error=-EFAULT;else read_error=-EPERM;
   CHECK(check_xadd(&env,&insn)==(fail?-EFAULT:-EPERM));CHECK(reads==1);CHECK(writes==fail);
  }
 }
 for(int imm=-1;imm<=1;imm+=2) {
  struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(BPF_W,0);insn.imm=imm;
  CHECK(check_xadd(&env,&insn)==-EINVAL);CHECK(!reads&&!writes);
 }
 for(int width=0;width<2;width++) {
  struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(width?BPF_H:BPF_B,0);
  CHECK(check_xadd(&env,&insn)==-EINVAL);
 }
 for(int src=0;src<2;src++) {
  struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(BPF_DW,0);
  env.cur_state.regs[src?1:2].type=NOT_INIT;
  CHECK(check_xadd(&env,&insn)==-EINVAL);CHECK(!reads&&!writes);
 }
 struct bpf_verifier_env env=fresh();struct bpf_insn insn=atomic_insn(BPF_DW,0);
 env.cur_state.regs[2].type=PTR_TO_CTX;CHECK(check_xadd(&env,&insn)==-EACCES);
 env=fresh();env.allow_ptr_leaks=false;env.cur_state.regs[1].type=PTR_TO_MAP_VALUE;
 CHECK(check_xadd(&env,&insn)==-EACCES);
 printf("ATOMIC_ALIGNMENT_HOST_PASSED checks=%u efficient_unaligned=%d\n",checks,CONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS);
 return 0;
}
