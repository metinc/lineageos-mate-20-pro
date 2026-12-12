static const struct bpf_verifier_ops good_ops={.test_run=bpf_prog_test_run_skb};
static const struct bpf_verifier_ops unsupported_ops={0};
static struct nsproxy test_nsproxy={&init_net};
static u8 input[PAGE_SIZE];
static struct {u8 before[16];u8 data[PAGE_SIZE+128];u8 after[16];} output;
static union bpf_attr attr,user_attr;
static void reset(u32 type){
 CHECK(live_allocations==0&&prog_refs==1&&rcu_depth==0&&preempt_depth==0);
 uaccess_call=fail_uaccess_at=allocation_call=fail_allocation_at=fd_error=0;
 runs=reschedules=gets=prog_puts=run_kind=warnings=signal_after_runs=0;
 privileged=true;capability_seen=signal_now=false;mock_clock=0;clock_step=100;
 security_result=sysctl_unprivileged_bpf_disabled=0;
 current_task.nsproxy=&test_nsproxy;
 fd_prog=(struct bpf_prog){type,&fd_aux};fd_aux.ops=&good_ops;
 for(unsigned i=0;i<PAGE_SIZE;i++)input[i]=(u8)i;
 input[12]=8;input[13]=0;memset(&output,0xa5,sizeof(output));
 memset(&attr,0,sizeof(attr));memset(&user_attr,0,sizeof(user_attr));
 attr.test.prog_fd=7;attr.test.data_in=(uintptr_t)input;attr.test.data_size_in=64;
 attr.test.data_out=(uintptr_t)output.data;attr.test.data_size_out=sizeof(output.data);attr.test.repeat=1;
}
static void balanced(void){CHECK(live_allocations==0&&prog_refs==1&&rcu_depth==0&&preempt_depth==0);CHECK(gets==prog_puts||gets==prog_puts+1);}
static int invoke(void){int e=bpf_prog_test_run(&attr,&user_attr);balanced();return e;}
static void canaries(void){for(unsigned i=0;i<16;i++){CHECK(output.before[i]==0xa5);CHECK(output.after[i]==0xa5);}}
static void test_contexts(void){
 const unsigned types[]={BPF_PROG_TYPE_SOCKET_FILTER,BPF_PROG_TYPE_SCHED_CLS,BPF_PROG_TYPE_SCHED_ACT};
 for(unsigned t=0;t<3;t++){
  reset(types[t]);CHECK(invoke()==0);CHECK(runs==1&&gets==1&&prog_puts==1);CHECK(user_attr.test.retval==mock_retval&&user_attr.test.duration==100&&user_attr.test.data_size_out==64);
  CHECK(seen_length==(t?64:50));for(unsigned i=0;i<64;i++)CHECK(output.data[i]==(t||i>=ETH_HLEN?input[i]:0));canaries();
 }
 puts("PASS three SKB contexts, socket L2 normalization, actual timing and cleanup");
}
static void test_bounds(void){
 const unsigned bad[]={0,1,ETH_HLEN-1,PAGE_SIZE+1,UINT32_MAX};
 for(unsigned i=0;i<sizeof(bad)/sizeof(*bad);i++){reset(3);attr.test.data_size_in=bad[i];CHECK(invoke()==-EINVAL);CHECK(runs==0&&allocation_call==0);}
 const unsigned sizes[]={ETH_HLEN,ETH_HLEN+1,PAGE_SIZE};
 for(unsigned i=0;i<3;i++){reset(3);attr.test.data_size_in=sizes[i];CHECK(invoke()==0);CHECK(user_attr.test.data_size_out==sizes[i]);canaries();}
 const unsigned counts[]={0,1,2,1024};
 for(unsigned i=0;i<4;i++){reset(3);run_kind=1;attr.test.repeat=counts[i];CHECK(invoke()==0);unsigned n=counts[i]?counts[i]:1;CHECK(runs==n&&reschedules==n);CHECK(output.data[0]==(u8)(input[0]+n));CHECK(user_attr.test.duration==100);}
 reset(3);attr.test.repeat=1025;CHECK(invoke()==-EINVAL);CHECK(!runs&&!allocation_call);
 reset(3);clock_step=(u64)UINT32_MAX+42;CHECK(invoke()==0);CHECK(user_attr.test.duration==UINT32_MAX);
 puts("PASS packet/repeat bounds, cumulative repeated execution and duration saturation");
}
static void test_outputs(void){
 const unsigned caps[]={0,1,13,14,31,63,64,65,128};
 for(unsigned i=0;i<sizeof(caps)/sizeof(*caps);i++){
  reset(3);attr.test.data_size_out=caps[i];CHECK(invoke()==(caps[i]<64?-ENOSPC:0));CHECK(user_attr.test.data_size_out==64&&user_attr.test.retval==mock_retval);
  for(unsigned n=0;n<sizeof(output.data);n++)CHECK(output.data[n]==(n<caps[i]&&n<64?input[n]:0xa5));canaries();
 }
 reset(3);attr.test.data_out=0;attr.test.data_size_out=0;CHECK(invoke()==0);CHECK(user_attr.test.data_size_out==64&&runs==1);for(unsigned i=0;i<sizeof(output.data);i++)CHECK(output.data[i]==0xa5);
 reset(3);attr.test.data_out=0;attr.test.data_size_out=1;CHECK(invoke()==-EINVAL);CHECK(!runs&&!allocation_call);
 reset(3);run_kind=2;CHECK(invoke()==0);CHECK(user_attr.test.data_size_out==68);for(unsigned i=0;i<4;i++)CHECK(output.data[i]==0x6b);CHECK(memcmp(output.data+4,input,64)==0);
 reset(1);run_kind=4;CHECK(invoke()==0);CHECK(user_attr.test.data_size_out==112);for(unsigned i=0;i<ETH_HLEN;i++)CHECK(output.data[i]==0);CHECK(output.data[ETH_HLEN]==0x6c);
 reset(3);run_kind=3;CHECK(invoke()==-EOPNOTSUPP);CHECK(warnings==1);
 puts("PASS bounded output and canaries, metadata query, resize and nonlinear rejection");
}
static void test_failures(void){
 for(int fail=1;fail<=3;fail++){reset(3);fail_allocation_at=fail;CHECK(invoke()==-ENOMEM);CHECK(!runs);}
 for(int fail=1;fail<=5;fail++){
  reset(3);fail_uaccess_at=fail;CHECK(invoke()==-EFAULT);CHECK(runs==(fail==1?0:1));
  CHECK(user_attr.test.data_size_out==(fail>=4?64:0));
  CHECK(user_attr.test.retval==(fail>=5?mock_retval:0));CHECK(user_attr.test.duration==0);
  CHECK(output.data[0]==(fail>=3?input[0]:0xa5));canaries();
 }
 reset(1);run_kind=4;fail_allocation_at=4;CHECK(invoke()==-ENOMEM);CHECK(runs==1);
 reset(3);signal_now=true;CHECK(invoke()==-EINTR);CHECK(runs==0);
 reset(3);signal_after_runs=2;attr.test.repeat=4;CHECK(invoke()==-EINTR);CHECK(runs==2&&reschedules==2);
 reset(3);privileged=false;CHECK(invoke()==-EPERM);CHECK(gets==0&&allocation_call==0);
 reset(3);fd_error=-EBADF;CHECK(invoke()==-EBADF);CHECK(gets==1&&prog_puts==0);
 reset(3);fd_error=-EBUSY;CHECK(invoke()==-EBUSY);CHECK(gets==1&&prog_puts==0);
 reset(6);fd_aux.ops=&unsupported_ops;CHECK(invoke()==-ENOTSUPP);CHECK(gets==1&&prog_puts==1&&!runs);
 for(unsigned off=offsetof(union bpf_attr,test.duration)+4;off<sizeof(attr);off++){reset(3);((u8*)&attr)[off]=1;CHECK(invoke()==-EINVAL);CHECK(gets==0&&!runs);}
 puts("PASS allocator/UACCESS failures, interruption, capability, FD references and unknown tails");
}
static void test_syscall_prefix(void){
 u8 buffer[sizeof(union bpf_attr)+24];
 for(unsigned off=sizeof(union bpf_attr);off<sizeof(buffer);off++){
  reset(3);memset(buffer,0,sizeof(buffer));memcpy(buffer,&attr,sizeof(attr));buffer[off]=1;CHECK(host_syscall_prefix(10,(void*)buffer,sizeof(buffer))==-E2BIG);balanced();CHECK(gets==0&&!runs);
 }
 reset(3);memset(buffer,0,sizeof(buffer));memcpy(buffer,&attr,sizeof(attr));CHECK(host_syscall_prefix(10,(void*)buffer,sizeof(buffer))==0);balanced();CHECK(runs==1);
 reset(3);security_result=-EACCES;memcpy(buffer,&attr,sizeof(attr));CHECK(host_syscall_prefix(10,(void*)buffer,sizeof(attr))==-EACCES);balanced();CHECK(gets==0);
 reset(3);CHECK(host_syscall_prefix(10,NULL,sizeof(attr))==-EFAULT);balanced();
 reset(3);CHECK(host_syscall_prefix(10,(void*)buffer,PAGE_SIZE+1)==-E2BIG);balanced();
 reset(3);fail_uaccess_at=1;memcpy(buffer,&attr,sizeof(attr));CHECK(host_syscall_prefix(10,(void*)buffer,sizeof(attr))==-EFAULT);balanced();
 puts("PASS actual syscall prefix: larger zero tails, nonzero tails, size/uaccess/LSM rejection");
}
int main(void){test_contexts();test_bounds();test_outputs();test_failures();test_syscall_prefix();printf("TEST_RUN_HOST_PASSED assertions=%u\n",assertions);return 0;}
