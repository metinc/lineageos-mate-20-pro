static struct bpf_verifier_ops current_ops;
static struct bpf_prog_aux current_aux={&current_ops};
static struct bpf_prog current_prog={&current_aux,false,BPF_PROG_TYPE_SCHED_CLS};
static struct bpf_insn_aux_data aux_data[1];
static void init_env(struct bpf_verifier_env *e,const struct bpf_func_proto *(*dispatch)(enum bpf_func_id),unsigned type) {
 memset(e,0,sizeof(*e)); current_ops.get_func_proto=dispatch; current_prog.type=type; current_prog.gpl_compatible=false;
 e->prog=&current_prog; e->insn_aux_data=aux_data;
 for(unsigned i=0;i<MAX_BPF_REG;i++) { e->cur_state.regs[i].type=CONST_IMM; e->cur_state.regs[i].imm=23; }
 e->cur_state.regs[1].type=PTR_TO_CTX;
 e->cur_state.regs[10].type=FRAME_PTR;
 e->cur_state.regs[6]=(struct bpf_reg_state){.type=PTR_TO_PACKET,.off=0,.range=64,.id=7};
 e->cur_state.regs[7]=(struct bpf_reg_state){.type=PTR_TO_PACKET_END,.off=0,.range=64,.id=8};
 e->cur_state.regs[8]=(struct bpf_reg_state){.type=PTR_TO_MAP_VALUE,.map_ptr=(void*)0x1234,.id=9};
 /* Actually run production spill handling instead of directly fabricating
  * its STACK_SPILL representation. */
 CHECK(check_mem_access(e,10,-8,BPF_DW,BPF_WRITE,6)==0);
 CHECK(check_mem_access(e,10,-16,BPF_DW,BPF_WRITE,7)==0);
 CHECK(check_mem_access(e,10,-24,BPF_DW,BPF_WRITE,8)==0);
 CHECK(check_mem_access(e,6,0,BPF_B,BPF_READ,-1)==0);
}
static void verifier_cases(void) {
 CHECK(BPF_FUNC_skb_adjust_room==50 && BPF_ADJ_ROOM_NET==0);
 CHECK(tc_cls_act_func_proto(50)==&bpf_skb_adjust_room_proto);
 CHECK(sk_filter_func_proto(50)==NULL && xdp_func_proto(50)==NULL && cg_skb_func_proto(50)==NULL);
 CHECK(bpf_skb_adjust_room_proto.func==bpf_skb_adjust_room && !bpf_skb_adjust_room_proto.gpl_only);
 CHECK(bpf_skb_adjust_room_proto.ret_type==RET_INTEGER && bpf_skb_adjust_room_proto.arg1_type==ARG_PTR_TO_CTX);
 CHECK(bpf_skb_adjust_room_proto.arg2_type==ARG_ANYTHING && bpf_skb_adjust_room_proto.arg3_type==ARG_ANYTHING);
 CHECK(bpf_skb_adjust_room_proto.arg4_type==ARG_ANYTHING);
 CHECK(bpf_helper_changes_skb_data(bpf_skb_adjust_room));
 CHECK(!bpf_helper_changes_skb_data(host_unrelated_helper));
 for(unsigned type=BPF_PROG_TYPE_SCHED_CLS;type<=BPF_PROG_TYPE_SCHED_ACT;type++) {
  struct bpf_verifier_env e; init_env(&e,tc_cls_act_func_proto,type);
  struct bpf_reg_state preserved=e.cur_state.regs[8];
  CHECK(check_call(&e,50,0)==0);
  CHECK(e.cur_state.regs[0].type==UNKNOWN_VALUE);
  for(unsigned r=1;r<=5;r++)CHECK(e.cur_state.regs[r].type==NOT_INIT);
  CHECK(e.cur_state.regs[6].type==UNKNOWN_VALUE && e.cur_state.regs[6].id==0 && e.cur_state.regs[6].imm==0);
  CHECK(e.cur_state.regs[7].type==UNKNOWN_VALUE && e.cur_state.regs[7].id==0 && e.cur_state.regs[7].imm==0);
  CHECK(!memcmp(&preserved,&e.cur_state.regs[8],sizeof(preserved)));
  /* Actual production memory-access decision rejects stale register. */
  CHECK(check_mem_access(&e,6,0,BPF_B,BPF_READ,-1)==-EACCES);
  CHECK(check_mem_access(&e,10,-8,BPF_DW,BPF_READ,9)==0);
  CHECK(e.cur_state.regs[9].type==UNKNOWN_VALUE);
  CHECK(check_mem_access(&e,9,0,BPF_B,BPF_READ,-1)==-EACCES);
  CHECK(check_mem_access(&e,10,-16,BPF_DW,BPF_READ,9)==0 && e.cur_state.regs[9].type==UNKNOWN_VALUE);
  CHECK(check_mem_access(&e,10,-24,BPF_DW,BPF_READ,9)==0);
  CHECK(!memcmp(&preserved,&e.cur_state.regs[9],sizeof(preserved)));
  /* Model a new data reload with a new successful bounds proof. Full BPF
   * instruction/branch analysis that creates this state is not executed. */
  e.cur_state.regs[6]=(struct bpf_reg_state){.type=PTR_TO_PACKET,.off=0,.range=14,.id=99};
  CHECK(check_mem_access(&e,6,13,BPF_B,BPF_READ,-1)==0);
  CHECK(check_mem_access(&e,6,14,BPF_B,BPF_READ,-1)==-EACCES);
 }
 const struct bpf_func_proto *(*denied[])(enum bpf_func_id)={sk_filter_func_proto,xdp_func_proto,cg_skb_func_proto};
 const unsigned types[]={BPF_PROG_TYPE_SOCKET_FILTER,BPF_PROG_TYPE_XDP,BPF_PROG_TYPE_CGROUP_SKB};
 for(unsigned i=0;i<3;i++) { struct bpf_verifier_env e; init_env(&e,denied[i],types[i]); struct bpf_verifier_state before=e.cur_state; CHECK(check_call(&e,50,0)==-EINVAL); CHECK(!memcmp(&before,&e.cur_state,sizeof(before))); }
 for(unsigned bad=0;bad<6;bad++) {
  struct bpf_verifier_env e;init_env(&e,tc_cls_act_func_proto,BPF_PROG_TYPE_SCHED_CLS);
  if(bad==0)e.cur_state.regs[1].type=CONST_IMM;
  if(bad==1)e.cur_state.regs[2].type=NOT_INIT;
  if(bad==2)e.cur_state.regs[3].type=NOT_INIT;
  if(bad==3)e.cur_state.regs[2].type=PTR_TO_PACKET;
  if(bad==4)e.cur_state.regs[4].type=NOT_INIT;
  if(bad==5)e.cur_state.regs[4].type=PTR_TO_PACKET;
  struct bpf_verifier_state before=e.cur_state;
  CHECK(check_call(&e,50,0)==-EACCES); CHECK(!memcmp(&before,&e.cur_state,sizeof(before)));
 }
 struct bpf_verifier_env e;init_env(&e,tc_cls_act_func_proto,BPF_PROG_TYPE_SCHED_CLS);
 CHECK(check_call(&e,-1,0)==-EINVAL && check_call(&e,__BPF_FUNC_MAX_ID,0)==-EINVAL);
 /* Unrelated helper does not invalidate packet registers/spills. */
 CHECK(check_call(&e,BPF_FUNC_ktime_get_ns,0)==0);
 CHECK(e.cur_state.regs[6].type==PTR_TO_PACKET);
 CHECK(check_mem_access(&e,10,-8,BPF_DW,BPF_READ,9)==0 && e.cur_state.regs[9].type==PTR_TO_PACKET);
 CHECK(check_mem_access(&e,9,0,BPF_B,BPF_READ,-1)==0);
 /* Cover every possible spill slot through the actual call path, not only
  * the three slots used by the readable examples above. */
 init_env(&e,tc_cls_act_func_proto,BPF_PROG_TYPE_SCHED_CLS);
 for(int off=-MAX_BPF_STACK;off<0;off+=BPF_REG_SIZE)
  CHECK(check_mem_access(&e,10,off,BPF_DW,BPF_WRITE,(off/BPF_REG_SIZE)&1?6:7)==0);
 CHECK(check_call(&e,50,0)==0);
 for(int off=-MAX_BPF_STACK;off<0;off+=BPF_REG_SIZE) {
  CHECK(check_mem_access(&e,10,off,BPF_DW,BPF_READ,9)==0);
  CHECK(e.cur_state.regs[9].type==UNKNOWN_VALUE && e.cur_state.regs[9].imm==0);
  CHECK(check_mem_access(&e,9,0,BPF_B,BPF_READ,-1)==-EACCES);
 }
}

int main(void) {
 helper_cases(); verifier_cases(); CHECK(live_allocations==0 && allocations==frees);
 printf("%lu assertions passed; %u tracked allocations released; %u controlled expand calls; %u controlled pull calls.\n",assertions,allocations,expand_calls,pull_calls);
 return 0;
}
