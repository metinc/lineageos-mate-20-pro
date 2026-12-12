static s64 run_helper(struct sk_buff *s,s64 delta,u64 mode,u64 flags) {
 return (s64)bpf_skb_adjust_room((u64)(uintptr_t)s,(u64)delta,mode,flags,0);
}
static void success_case(bool ipv6,unsigned mac,s32 delta,unsigned checksum,bool cloned,bool nonlinear,bool gso,bool frag_list,unsigned room,bool trans_same) {
 unsigned base=ipv6?40:20,off=mac+base,amount=delta<0?-delta:delta;
 u32 oldlen=off+amount+100,linear=nonlinear?off-2:oldlen,newlen=oldlen+delta;
 struct sk_buff *s=make_skb(oldlen,linear,room,mac,ipv6,checksum,gso,frag_list),*other=cloned?clone_skb(s):NULL;
 static struct net_device dev={1500,0};s->dev=&dev;
 if(trans_same)s->transport_header=s->network_header;
 u8 *old=tracked_alloc(oldlen),*expected=tracked_alloc(newlen),*actual=tracked_alloc(newlen>oldlen?newlen:oldlen);
 packet_copy(s,old);
 if(delta>=0) { memcpy(expected,old,off);memset(expected+off,0,amount);memcpy(expected+off+amount,old+off,oldlen-off); }
 else { memcpy(expected,old,off);memcpy(expected+off,old+off+amount,oldlen-off-amount); }
 unsigned old_transport=s->transport_header-(s->data-s->head),old_csum=s->csum_start-(s->data-s->head);
 CHECK(run_helper(s,delta,BPF_ADJ_ROOM_NET,0)==0);
 CHECK(s->len==newlen && s->users.counter==1);
 packet_copy(s,actual);CHECK(!memcmp(actual,expected,newlen));
 CHECK(s->mac_header==(unsigned)(s->data-s->head) && s->mac_len==mac);
 CHECK(s->network_header-(s->data-s->head)==mac);
 CHECK(s->transport_header-(s->data-s->head)==(trans_same?(s64)mac:(s64)old_transport+delta));
 CHECK(s->protocol==htons(ipv6?ETH_P_IPV6:ETH_P_IP));
 CHECK(data_end(s)==s->data+s->len-s->data_len);
 if(checksum==CHECKSUM_UNNECESSARY)CHECK(s->ip_summed==CHECKSUM_NONE && s->csum_level==0);
 else CHECK(s->ip_summed==checksum);
 if(checksum==CHECKSUM_COMPLETE)CHECK(fold_sum(s->csum)==oracle_checksum(expected,newlen));
 if(checksum==CHECKSUM_PARTIAL)CHECK(s->csum_start-(s->data-s->head)==(s64)old_csum+delta && s->csum_offset==16);
 if(gso) {
  CHECK(skb_shinfo(s)->gso_size==1460-delta && skb_shinfo(s)->gso_segs==0);
  CHECK(skb_shinfo(s)->gso_type==((ipv6?SKB_GSO_TCPV6:SKB_GSO_TCPV4)|SKB_GSO_DODGY));
  if(frag_list && delta>=0)CHECK(!s->data_len && !skb_shinfo(s)->frag_list);
 } else CHECK(!skb_shinfo(s)->gso_size && !skb_shinfo(s)->gso_type);
 if(other) {
  CHECK(other->len==oldlen && other->data_len==oldlen-linear);
  packet_copy(other,actual);CHECK(!memcmp(actual,old,oldlen));
  CHECK(other->protocol==htons(ipv6?ETH_P_IPV6:ETH_P_IP) && other->ip_summed==checksum);
  CHECK(skb_shinfo(other)->gso_size==(gso?1460:0));
  free_skb(other);
 }
 tracked_free(actual);tracked_free(expected);tracked_free(old);free_skb(s);CHECK(!live_allocations);
}
/* Precondition errors must preserve bytes and backing ownership. Runtime
 * allocation/pull errors may relocate storage but must still expose a current
 * data_end and release every modeled allocation/fragment reference. */
static void rejection(struct sk_buff *s,s32 delta,u32 mode,u64 flags,int error,bool pristine) {
 u32 len=s->len;u8 *old=tracked_alloc(len),*now=tracked_alloc(len);packet_copy(s,old);
 struct sk_buff before=*s;struct skb_shared_info info=*skb_shinfo(s);
 CHECK(run_helper(s,delta,mode,flags)==error);
 CHECK(s->len==len);packet_copy(s,now);CHECK(!memcmp(old,now,len));
 CHECK(data_end(s)==s->data+s->len-s->data_len);
 if(pristine) { memcpy(before.cb,s->cb,sizeof(before.cb));CHECK(!memcmp(&before,s,sizeof(before)));CHECK(!memcmp(&info,skb_shinfo(s),sizeof(info))); }
 tracked_free(old);tracked_free(now);free_skb(s);CHECK(!live_allocations);
}
static struct sk_buff *plain(bool gso) { return make_skb(120,120,0,14,false,CHECKSUM_COMPLETE,gso,false); }
static void rejection_cases(void) {
 const s32 large[]={4096,-4096,INT32_MIN,INT32_MAX};
 for(unsigned i=0;i<4;i++)rejection(plain(false),large[i],0,0,-EFAULT,true);
 const s32 odd[]={1,-1,4095,-4095};
 for(unsigned i=0;i<4;i++)rejection(plain(false),odd[i],0,0,-EINVAL,true);
 rejection(plain(false),8,0,1,-EINVAL,true);
 rejection(plain(false),8,0,1ULL<<63,-EINVAL,true);
 rejection(plain(false),8,1,0,-ENOTSUPP,true);
 rejection(plain(false),8,UINT32_MAX,0,-ENOTSUPP,true);
 struct sk_buff *s=plain(false);s->protocol=htons(0x0806);rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(false);s->len=30;s->tail=s->data+30;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(false);rejection(s,-88,0,0,-ENOTSUPP,true); /* less than base IP header remains */
 s=make_skb(BPF_SKB_MAX_LEN,BPF_SKB_MAX_LEN,0,14,false,CHECKSUM_NONE,false,false);rejection(s,2,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_type=SKB_GSO_UDP;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_type=SKB_GSO_TCPV6;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_type|=SKB_GSO_GRE;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_size=8;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_size=7;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_size=GSO_BY_FRAGS;rejection(s,0,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_size=GSO_BY_FRAGS-8;rejection(s,-8,0,0,-ENOTSUPP,true);
 s=plain(true);skb_shinfo(s)->gso_size=GSO_BY_FRAGS-4;rejection(s,-8,0,0,-ENOTSUPP,true);
 s=plain(false);fail_expand=true;rejection(s,8,0,0,-ENOMEM,true);fail_expand=false;
 s=make_skb(120,20,0,14,false,CHECKSUM_COMPLETE,false,false);fail_pull=true;rejection(s,8,0,0,-ENOMEM,true);fail_pull=false;
 s=make_skb(120,20,0,14,false,CHECKSUM_COMPLETE,false,false);fail_pull=true;rejection(s,-8,0,0,-ENOMEM,true);fail_pull=false;
 s=make_skb(120,40,0,14,false,CHECKSUM_PARTIAL,true,true);fail_pull=true;rejection(s,8,0,0,-ENOMEM,true);fail_pull=false;
 /* Header pull first succeeds, then COW growth allocation fails. This is
  * intentionally not asserted to retain the old backing or fragment shape. */
 s=make_skb(120,20,0,14,false,CHECKSUM_COMPLETE,false,false);
 fail_expand_at=expand_calls+1;rejection(s,8,0,0,-ENOMEM,false);fail_expand_at=0;
 s=plain(false);s->encapsulation=true;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(false);s->users.counter=2;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(false);s->mac_header=U16_MAX;rejection(s,8,0,0,-ENOTSUPP,true);
 s=plain(false);s->mac_header++;rejection(s,8,0,0,-ENOTSUPP,true);
 s=make_skb(120,120,64,14,false,CHECKSUM_COMPLETE,false,false);s->network_header=63;rejection(s,8,0,0,-ENOTSUPP,true);
 s=make_skb(120,120,65520,14,false,CHECKSUM_COMPLETE,false,false);s->transport_header=s->network_header;rejection(s,-2,0,0,-ENOTSUPP,true);
 /* Valid original u16 header positions can overflow only the rounded COW
  * expansion; geometry below uses the actual extracted ARM64 NET_SKB_PAD. */
 s=make_skb(65628,65628,0,65500,false,CHECKSUM_PARTIAL,true,false);
 rejection(s,8,0,0,-ENOTSUPP,true);
 /* Exact transport sentinel must be rejected, not merely values above it. */
 unsigned boundary_mac=U16_MAX-NET_SKB_PAD-28;
 s=make_skb(boundary_mac+128,boundary_mac+128,0,boundary_mac,false,CHECKSUM_PARTIAL,true,false);
 rejection(s,8,0,0,-ENOTSUPP,true);
 s=make_skb(65600,65600,0,14,false,CHECKSUM_PARTIAL,true,false);s->csum_start=65520;
 rejection(s,8,0,0,-ENOTSUPP,true);
}
static void special_cases(void) {
 struct sk_buff *s=plain(false);u8 prefix[34];memcpy(prefix,s->data,sizeof(prefix));
 CHECK(run_helper(s,-86,0,0)==0 && s->len==sizeof(prefix));
 CHECK(!memcmp(s->data,prefix,sizeof(prefix)) && fold_sum(s->csum)==oracle_checksum(prefix,sizeof(prefix)));
 free_skb(s);
 s=plain(true);skb_shinfo(s)->gso_type|=SKB_GSO_TCP_ECN|SKB_GSO_TCP_FIXEDID;
 CHECK(run_helper(s,8,0,0)==0);
 CHECK(skb_shinfo(s)->gso_type==(SKB_GSO_TCPV4|SKB_GSO_TCP_ECN|SKB_GSO_TCP_FIXEDID|SKB_GSO_DODGY));free_skb(s);
 /* Only header arithmetic is exercised; no multi-gigabyte payload exists. */
 s=plain(true);s->len=U32_MAX-1;s->data_len=s->len-120;
 CHECK(run_helper(s,8,0,0)==-ENOTSUPP && data_end(s)==s->data+120);
 s->len=120;s->data_len=0;free_skb(s);
 /* Post-pull position must invalidate PARTIAL when its start becomes
  * negative. Deliberately adversarial checksum metadata, never transmitted. */
 s=plain(false);s->ip_summed=CHECKSUM_PARTIAL;s->csum_start=3;
 CHECK(run_helper(s,-8,0,0)==0 && s->ip_summed==CHECKSUM_NONE);free_skb(s);
 s=plain(false);struct sk_buff *clone=clone_skb(s);u8 before[120],after[120];packet_copy(s,before);
 fail_expand=true;CHECK(run_helper(clone,-8,0,0)==-ENOMEM);fail_expand=false;
 packet_copy(s,after);CHECK(!memcmp(before,after,sizeof(before)) && skb_shinfo(s)->dataref.counter==2);
 CHECK(data_end(clone)==clone->data+120);free_skb(clone);free_skb(s);
 /* Header pull succeeds, then frag_list linearization fails: current data_end
  * must reflect the pulled prefix even though logical bytes are unchanged. */
 s=make_skb(160,20,0,14,false,CHECKSUM_COMPLETE,true,true);
 fail_pull_at=pull_calls+2;rejection(s,8,0,0,-ENOMEM,false);fail_pull_at=0;
 s=plain(false);s->transport_header=U16_MAX;
 CHECK(run_helper(s,8,0,0)==0 && s->transport_header==U16_MAX);free_skb(s);
 s=make_skb(160,20,0,14,false,CHECKSUM_COMPLETE,false,false);s->transport_header=U16_MAX;
 fail_expand_at=expand_calls+1;
 CHECK(run_helper(s,8,0,0)==-ENOMEM && s->transport_header==U16_MAX);
 CHECK(data_end(s)==s->data+s->len-s->data_len && s->len==160);
 fail_expand_at=0;free_skb(s);
 CHECK(!live_allocations);
}
static void helper_cases(void) {
 const s32 diffs[]={-20,-8,0,8,20};const unsigned macs[]={0,14,15};
 for(unsigned ip6=0;ip6<2;ip6++)for(unsigned m=0;m<3;m++)for(unsigned d=0;d<5;d++)
  for(unsigned sum=0;sum<4;sum++)for(unsigned clone=0;clone<2;clone++)
   success_case(ip6,macs[m],diffs[d],sum,clone,false,false,false,0,false);
 for(unsigned ip6=0;ip6<2;ip6++)for(unsigned sum=0;sum<4;sum++)for(unsigned clone=0;clone<2;clone++) {
  success_case(ip6,14,-8,sum,clone,true,false,false,0,false);
  success_case(ip6,14,8,sum,clone,true,false,false,0,false);
  success_case(ip6,14,-8,sum,clone,true,true,false,0,false);
  success_case(ip6,14,8,sum,clone,true,true,true,0,false);
  success_case(ip6,14,0,sum,clone,true,true,true,0,true);
 }
 success_case(false,14,4094,CHECKSUM_COMPLETE,false,false,false,false,0,false);
 success_case(true,0,-4094,CHECKSUM_COMPLETE,true,true,false,false,32,false);
 success_case(false,14,20,CHECKSUM_PARTIAL,true,false,false,false,64,true);
 rejection_cases();
 special_cases();
}
