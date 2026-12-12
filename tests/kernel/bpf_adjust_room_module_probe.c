/* SPDX-License-Identifier: GPL-2.0-only
 * Keep a verified TC program FD in this process while finit_module invokes
 * the one-shot signed SKB harness. No interface registration or attachment.
 */
#include "bpf_test_run_library.c"

__attribute__((noreturn)) void _start(void)
{
    print("BPF_ADJUST_ROOM_MODULE_PROBE_BEGIN\n");
    require("module probe root",syscall3(__NR_getuid,0,0,0),0);
    struct bpf_insn code[]={
        INS(BPF_ALU64|BPF_MOV|BPF_K,2,0,0,0),
        INS(BPF_ALU64|BPF_MOV|BPF_K,3,0,0,0),
        INS(BPF_ALU64|BPF_MOV|BPF_K,4,0,0,0),
        INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_skb_adjust_room),
        INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
    int prog=load(BPF_PROG_TYPE_SCHED_CLS,code,5);
    char params[40]="prog_fd=";unsigned n=8;unsigned value=prog,digits=0;char reverse[12];
    do {reverse[digits++]='0'+value%10;value/=10;}while(value);
    while(digits)params[n++]=reverse[--digits];params[n]=0;
#ifdef CHAIN_ONLY
    const char *extra=" chain_only=1";
    while(*extra)params[n++]=*extra++;
    params[n]=0;
#endif
    long module=syscall3(__NR_openat,-100,(long)"/data/local/tmp/lya-kernel-test/lya_skb_adjust_room_test.ko",0);
    if(module<0)require("open signed harness",module,0);
    long result=syscall3(__NR_finit_module,module,(long)params,0);
    close_fd(module);
    if(result) {close_fd(prog);require("signed real-SKB harness init",result,0);}
    char status[32]={0};long status_fd=syscall3(__NR_openat,-100,
        (long)"/sys/module/lya_skb_adjust_room_test/parameters/passed_tests",0);
    long count=status_fd<0?status_fd:syscall3(__NR_read,status_fd,(long)status,sizeof(status)-1);
    if(status_fd>=0)close_fd(status_fd);
    /* Always unload before reporting any status-reading failure. */
    long unloaded=syscall3(__NR_delete_module,(long)"lya_skb_adjust_room_test",2048,0);
    close_fd(prog);
    require("unload one-shot signed harness",unloaded,0);
    require("read harness count",count>1&&count<31,1);
    unsigned cases=0;
    for(long i=0;i<count-1;i++) {
        require("decimal harness count",status[i]>='0'&&status[i]<='9',1);
        cases=cases*10+status[i]-'0';
    }
    require("terminated harness count",status[count-1],'\n');
    require("positive bounded harness count",cases>0&&cases<=1000,1);
    long gone=syscall3(__NR_openat,-100,
        (long)"/sys/module/lya_skb_adjust_room_test/parameters/passed_tests",0);
    if(gone>=0)close_fd(gone);
    require("harness no longer loaded",gone,-2);
    print("BPF_ADJUST_ROOM_MODULE_PROBE_PASSED cases=");number(cases);print(" unloaded=1\n");finish(0);
}
