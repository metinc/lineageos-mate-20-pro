/* SPDX-License-Identifier: GPL-2.0-only */
static void reset(void) { CHECK(!locked&&!refs);get_calls=put_calls=copies=fail_copy=0;admin=1;memset(&group,0,sizeof(group)); }
int main(void)
{
 struct bpf_prog_aux ax={71},ay={83};struct bpf_prog x={&ax},y={&ay};
 unsigned counts[]={0,1,2,0xffffffffU};
 for(unsigned type=0;type<2;type++)for(unsigned local=0;local<2;local++)
 for(unsigned effective=0;effective<3;effective++)for(unsigned override=0;override<2;override++)
 for(unsigned flags=0;flags<2;flags++)for(unsigned ci=0;ci<4;ci++)for(unsigned ptr=0;ptr<2;ptr++) {
  reset();group.bpf.prog[type]=local?&x:NULL;group.bpf.effective[type]=effective==2?&y:effective==1?&x:NULL;
  group.bpf.disallow_override[type]=!override;
  union bpf_attr in={0},out;memset(&out,0xa5,sizeof(out));
  u32 ids[3]={0x12345678,0xabcdef12,0x56781234};
  in.query.target_fd=10;in.query.attach_type=type;in.query.query_flags=flags;
  in.query.attach_flags=0xf0f0;in.query.prog_cnt=counts[ci];in.query.prog_ids=ptr?(uintptr_t)&ids[1]:0;
  CHECK(bpf_prog_query(&in,&out)==0);unsigned cnt=flags?effective>0:local;
  CHECK(out.query.prog_cnt==cnt);CHECK(out.query.attach_flags==(local&&override?1U:0U));
  CHECK(out.query.target_fd==0xa5a5a5a5&&out.query.attach_type==0xa5a5a5a5&&out.query.query_flags==0xa5a5a5a5);
  CHECK(out.query.prog_ids==0xa5a5a5a5a5a5a5a5ULL);
  CHECK(ids[0]==0x12345678&&ids[2]==0x56781234);
  CHECK(ids[1]==(ptr&&counts[ci]&&cnt?(flags&&effective==2?83U:71U):0xabcdef12));
  CHECK(copies==2+(ptr&&counts[ci]&&cnt));CHECK(get_calls==1&&put_calls==1&&!locked&&!refs);
 }
 for(unsigned fault=1;fault<=3;fault++) {
  reset();group.bpf.prog[0]=&x;u32 id=0;union bpf_attr in={0},out={0};
  in.query.target_fd=10;in.query.prog_cnt=1;in.query.prog_ids=(uintptr_t)&id;fail_copy=fault;
  CHECK(bpf_prog_query(&in,&out)==-EFAULT);CHECK(copies==(int)fault);CHECK(!locked&&!refs&&put_calls==1);
 }
 for(unsigned kind=0;kind<6;kind++) {
  reset();union bpf_attr in={0},out={0};in.query.target_fd=10;
  int want=-EINVAL;
  if(kind==0){admin=0;want=-EPERM;}
  if(kind==1)in.query.attach_type=2;
  if(kind==2)in.query.attach_type=0xffffffffU;
  if(kind==3)in.query.query_flags=2;
  if(kind==4)((unsigned char *)&in)[28]=1;
  if(kind==5){in.query.target_fd=99;want=-EBADF;}
  CHECK(bpf_prog_query(&in,&out)==want);CHECK(get_calls==(kind==5));CHECK(!put_calls&&!copies&&!locked&&!refs);
 }
 printf("CGROUP_QUERY_HOST_PASSED checks=%u matrix_cases=384 usercopy_faults=3 guard_cases=6\n",checks);
 return 0;
}
