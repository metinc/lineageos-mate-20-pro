static s64 run_helper(struct sk_buff *s,u64 growth,u64 flags) {
 return (s64)bpf_skb_change_head((u64)(uintptr_t)s,growth,flags,0,0);
}
static void success_case(u32 len,unsigned room,u32 growth,bool gso,u32 fragmented,bool clone) {
 struct sk_buff *s=make_skb(len,room,gso,fragmented),*other=clone?clone_skb(s):NULL;
 static struct net_device dev={1500,0}; s->dev=&dev;
 u32 linear=len-fragmented; u8 *payload=tracked_alloc(linear?linear:1); memcpy(payload,s->data,linear);
 struct skb_shared_info info=*skb_shinfo(s);
 unsigned old_network=s->network_header-(s->data-s->head),old_transport=s->transport_header-(s->data-s->head);
 unsigned old_csum=s->csum_start-(s->data-s->head),before_cow=cow_allocations;
 struct modeled_backing *old_backing=s->backing;
 CHECK(run_helper(s,growth,0)==0);
 CHECK(s->len==len+growth && s->data_len==fragmented);
 CHECK(s->users==1 && s->data>=s->head && s->data+linear+growth==s->tail);
 for(u32 i=0;i<growth;i++) CHECK(s->data[i]==0);
 CHECK(!memcmp(s->data+growth,payload,linear));
 CHECK(s->mac_header==(unsigned)(s->data-s->head));
 CHECK(s->mac_len==growth+old_network);
 CHECK(s->network_header-(s->data-s->head)==old_network+growth);
 CHECK(s->transport_header-(s->data-s->head)==old_transport+growth);
 CHECK(s->csum_start-(s->data-s->head)==old_csum+growth);
 CHECK(s->csum_offset==16 && s->csum==0x12345678 && s->ip_summed==3 && s->protocol==0x0008);
 CHECK(data_end(s)==s->tail);
 CHECK(skb_shinfo(s)->gso_size==info.gso_size && skb_shinfo(s)->gso_type==info.gso_type && skb_shinfo(s)->gso_segs==info.gso_segs);
 CHECK(skb_shinfo(s)->fragment==info.fragment && skb_shinfo(s)->fragment_len==info.fragment_len && skb_shinfo(s)->nr_frags==info.nr_frags);
 CHECK(cow_allocations-before_cow==(unsigned)(clone||growth>room));
 if(clone) {
  CHECK(s->backing!=old_backing && other->backing==old_backing);
  CHECK(!memcmp(other->data,payload,linear));
  CHECK(other->len==len && other->data_len==fragmented);
  CHECK(skb_shinfo(other)->dataref.counter==1 && skb_shinfo(s)->dataref.counter==1);
  if(linear) { s->data[growth]^=0xff; CHECK(other->data[0]==payload[0]); }
  free_skb(other);
 }
 tracked_free(payload); free_skb(s); CHECK(live_allocations==0);
}
static void failure_case(u32 actual_len,u32 reported_len,u32 growth,u64 flags,bool gso,bool clone,bool alloc_failure,int wanted) {
 struct sk_buff *s=make_skb(actual_len,0,gso,0),*other=clone?clone_skb(s):NULL;
 s->data_len=reported_len-actual_len; s->len=reported_len;
 /* A modeled huge skb length is used solely to hit the pre-allocation u32
  * overflow guard. Its fragment payload is not allocated or executed. */
 struct sk_buff saved=*s; struct skb_shared_info saved_info=*skb_shinfo(s);
 u8 *copy=tracked_alloc(actual_len?actual_len:1); memcpy(copy,s->data,actual_len);
 unsigned before=cow_allocations; fail_expand=alloc_failure;
 CHECK(run_helper(s,growth,flags)==wanted); fail_expand=false;
 CHECK(data_end(s)==s->data+actual_len);
 memcpy(saved.cb,s->cb,sizeof(saved.cb));
 CHECK(!memcmp(&saved,s,sizeof(saved)) && !memcmp(&saved_info,skb_shinfo(s),sizeof(saved_info)));
 CHECK(!memcmp(copy,s->data,actual_len));
 CHECK(cow_allocations-before==(unsigned)alloc_failure);
 tracked_free(copy); if(other)free_skb(other); free_skb(s); CHECK(live_allocations==0);
}
static void helper_cases(void) {
 const unsigned growths[]={0,1,14,32,33,256};
 const unsigned rooms[]={0,14,32,512};
 const u32 lengths[]={0,1,14,64,1500,1514};
 for(unsigned a=0;a<sizeof(lengths)/sizeof(*lengths);a++)
  for(unsigned b=0;b<sizeof(rooms)/sizeof(*rooms);b++)
   for(unsigned c=0;c<sizeof(growths)/sizeof(*growths);c++)
    for(unsigned clone=0;clone<2;clone++)
     success_case(lengths[a],rooms[b],growths[c],false,0,clone);
 for(unsigned clone=0;clone<2;clone++) {
  success_case(1500,0,14,false,0,clone); /* near-MTU raw-IP succeeds */
  success_case(BPF_SKB_MAX_LEN-14,0,14,false,0,clone);
  success_case(BPF_SKB_MAX_LEN,32,0,false,0,clone);
  success_case(65535,0,14,true,65000,clone);
  success_case(65535,0,BPF_SKB_MAX_LEN,true,65000,clone);
  success_case(1000,0,64,false,700,clone);
  failure_case(100,100,14,1,false,clone,false,-EINVAL);
  failure_case(100,100,14,1ULL<<63,false,clone,false,-EINVAL);
  failure_case(100,100,BPF_SKB_MAX_LEN+1,0,true,clone,false,-EINVAL);
  failure_case(100,100,0x80000000U,0,true,clone,false,-EINVAL);
  failure_case(100,UINT32_MAX-5,14,0,true,clone,false,-EINVAL);
  failure_case(BPF_SKB_MAX_LEN,BPF_SKB_MAX_LEN,1,0,false,clone,false,-EINVAL);
  failure_case(BPF_SKB_MAX_LEN+1,BPF_SKB_MAX_LEN+1,0,0,false,clone,false,-EINVAL);
  failure_case(100,100,14,0,false,clone,true,-ENOMEM);
 }
 /* Real BPF_CALL macro casts R2 to u32 but preserves all R3 flag bits. */
 struct sk_buff *s=make_skb(100,14,false,0);
 CHECK(run_helper(s,(1ULL<<32)+14,0)==0 && s->len==114); free_skb(s);
 CHECK(live_allocations==0);
}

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
 CHECK(BPF_FUNC_skb_change_head==43);
 CHECK(tc_cls_act_func_proto(43)==&bpf_skb_change_head_proto);
 CHECK(sk_filter_func_proto(43)==NULL && xdp_func_proto(43)==NULL && cg_skb_func_proto(43)==NULL);
 CHECK(bpf_skb_change_head_proto.func==bpf_skb_change_head && !bpf_skb_change_head_proto.gpl_only);
 CHECK(bpf_skb_change_head_proto.ret_type==RET_INTEGER && bpf_skb_change_head_proto.arg1_type==ARG_PTR_TO_CTX);
 CHECK(bpf_skb_change_head_proto.arg2_type==ARG_ANYTHING && bpf_skb_change_head_proto.arg3_type==ARG_ANYTHING);
 CHECK(bpf_helper_changes_skb_data(bpf_skb_change_head));
 CHECK(!bpf_helper_changes_skb_data(host_unrelated_helper));
 for(unsigned type=BPF_PROG_TYPE_SCHED_CLS;type<=BPF_PROG_TYPE_SCHED_ACT;type++) {
  struct bpf_verifier_env e; init_env(&e,tc_cls_act_func_proto,type);
  struct bpf_reg_state preserved=e.cur_state.regs[8];
  CHECK(check_call(&e,43,0)==0);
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
 for(unsigned i=0;i<3;i++) { struct bpf_verifier_env e; init_env(&e,denied[i],types[i]); struct bpf_verifier_state before=e.cur_state; CHECK(check_call(&e,43,0)==-EINVAL); CHECK(!memcmp(&before,&e.cur_state,sizeof(before))); }
 for(unsigned bad=0;bad<4;bad++) {
  struct bpf_verifier_env e;init_env(&e,tc_cls_act_func_proto,BPF_PROG_TYPE_SCHED_CLS);
  if(bad==0)e.cur_state.regs[1].type=CONST_IMM;
  if(bad==1)e.cur_state.regs[2].type=NOT_INIT;
  if(bad==2)e.cur_state.regs[3].type=NOT_INIT;
  if(bad==3)e.cur_state.regs[2].type=PTR_TO_PACKET;
  struct bpf_verifier_state before=e.cur_state;
  CHECK(check_call(&e,43,0)==-EACCES); CHECK(!memcmp(&before,&e.cur_state,sizeof(before)));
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
 CHECK(check_call(&e,43,0)==0);
 for(int off=-MAX_BPF_STACK;off<0;off+=BPF_REG_SIZE) {
  CHECK(check_mem_access(&e,10,off,BPF_DW,BPF_READ,9)==0);
  CHECK(e.cur_state.regs[9].type==UNKNOWN_VALUE && e.cur_state.regs[9].imm==0);
  CHECK(check_mem_access(&e,9,0,BPF_B,BPF_READ,-1)==-EACCES);
 }
}
int main(void) {
 helper_cases(); verifier_cases(); CHECK(live_allocations==0 && allocations==frees);
 printf("%lu assertions passed; %u tracked allocations released; %u controlled COW allocation attempts.\n",assertions,allocations,cow_allocations);
 return 0;
}
