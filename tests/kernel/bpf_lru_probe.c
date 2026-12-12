/* SPDX-License-Identifier: GPL-2.0-only
 * Temporary LRU maps, private socket packets and forked writer processes.
 * No interface/cgroup attachment, pinning, or persistent kernel state.
 */
#define _start previous_probe_start
#include "bpf_runtime_probe.c"
#undef _start

static long call5(long nr,long a,long b,long c,long d,long e)
{
    register long x8 __asm__("x8")=nr;
    register long x0 __asm__("x0")=a;
    register long x1 __asm__("x1")=b;
    register long x2 __asm__("x2")=c;
    register long x3 __asm__("x3")=d;
    register long x4 __asm__("x4")=e;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8),"r"(x1),"r"(x2),"r"(x3),"r"(x4) : "memory","cc");
    return x0;
}
static long map_create(unsigned type,unsigned capacity,unsigned key,unsigned value,unsigned flags)
{
    union bpf_attr a={0};a.map_type=type;a.max_entries=capacity;
    a.key_size=key;a.value_size=value;a.map_flags=flags;return bpf(BPF_MAP_CREATE,&a);
}
static void create_lru(unsigned capacity,unsigned key,unsigned value)
{
    long fd=map_create(BPF_MAP_TYPE_LRU_HASH,capacity,key,value,0);
    if(fd<0)require("create LRU map",fd,0);
    map_fd=fd;
}
static long op(unsigned cmd,void *key,void *value,unsigned flags)
{
    union bpf_attr a={0};a.map_fd=map_fd;a.key=(unsigned long)key;
    a.value=(unsigned long)value;a.flags=flags;return bpf(cmd,&a);
}
static void close_map(void) {syscall3(__NR_close,map_fd,0,0);map_fd=-1;}

/* The BPF lookup, unlike a syscall lookup, must mark the LRU reference bit. */
static void touch_with_packet(unsigned key)
{
    struct bpf_insn insns[]={
        INS(BPF_ST|BPF_MEM|BPF_W,10,0,-4,key),
        INS(BPF_LD|BPF_DW|BPF_IMM,1,BPF_PSEUDO_MAP_FD,0,map_fd),
        INS(0,0,0,0,0),
        INS(BPF_ALU64|BPF_MOV|BPF_X,2,10,0,0),
        INS(BPF_ALU64|BPF_ADD|BPF_K,2,0,0,-4),
        INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_map_lookup_elem),
        INS(BPF_JMP|BPF_JEQ|BPF_K,0,0,2,0),
        INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,64),
        INS(BPF_JMP|BPF_EXIT,0,0,0,0),
        INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0),
        INS(BPF_JMP|BPF_EXIT,0,0,0,0),
    };
    union bpf_attr a={0};a.prog_type=BPF_PROG_TYPE_SOCKET_FILTER;
    a.insn_cnt=sizeof(insns)/sizeof(insns[0]);a.insns=(unsigned long)insns;a.license=(unsigned long)"GPL";
    a.log_buf=(unsigned long)verifier_log;a.log_size=sizeof(verifier_log);a.log_level=1;
    long fd=bpf(BPF_PROG_LOAD,&a);if(fd<0)require("load LRU socket lookup",fd,0);
    int sockets[2],prog=fd;
    require("private socketpair",call5(__NR_socketpair,1,2,0,(long)sockets,0),0);
    require("attach local filter",call5(__NR_setsockopt,sockets[0],1,50,(long)&prog,sizeof(prog)),0);
    require("nonblocking receive",syscall3(__NR_fcntl,sockets[0],4,2048),0);
    unsigned char packet=0x5a,got=0;
    require("send local packet",syscall3(__NR_write,sockets[1],(long)&packet,1),1);
    require("LRU lookup accepted packet",syscall3(__NR_read,sockets[0],(long)&got,1),1);
    require("packet intact",got,packet);
    syscall3(__NR_close,sockets[0],0,0);syscall3(__NR_close,sockets[1],0,0);syscall3(__NR_close,fd,0,0);
    memset(verifier_log,0,sizeof(verifier_log));
}
static void attributes(void)
{
    require("zero capacity",map_create(9,0,4,4,0),-22);
    require("unsupported LRU_PERCPU_HASH",map_create(10,2,4,4,0),-22);
    require("unsupported NO_COMMON_LRU",map_create(9,2,4,4,2),-22);
    require("no dynamic allocation",map_create(9,2,4,4,BPF_F_NO_PREALLOC),-524);
    require("bad key size",map_create(9,2,513,4,0),-7);
    require("bad flags",map_create(9,2,4,4,0x80000000U),-22);
    print("PASS LRU attributes and unimplemented type/flags rejected\n");
}
static void refbit_eviction(void)
{
    __u32 one=1,two=2,three=3,v=1234,got=0,next=0,first;
    create_lru(2,4,4);
    require("empty iteration",op(BPF_MAP_GET_NEXT_KEY,0,&next,0),-2);
    require("first insert",op(BPF_MAP_UPDATE_ELEM,&one,&v,BPF_NOEXIST),0);
    require("existing insert",op(BPF_MAP_UPDATE_ELEM,&one,&v,BPF_NOEXIST),-17);
    require("missing update",op(BPF_MAP_UPDATE_ELEM,&two,&v,BPF_EXIST),-2);
    require("second insert",op(BPF_MAP_UPDATE_ELEM,&two,&v,BPF_NOEXIST),0);
    touch_with_packet(one);
    /* Repeated syscall reads must not protect the cold entry from eviction. */
    for(unsigned i=0;i<10;i++)require("cold syscall lookup",op(BPF_MAP_LOOKUP_ELEM,&two,&got,0),0);
    require("third insert",op(BPF_MAP_UPDATE_ELEM,&three,&v,BPF_NOEXIST),0);
    require("hot retained",op(BPF_MAP_LOOKUP_ELEM,&one,&got,0),0);require("hot value",got,v);
    require("cold evicted",op(BPF_MAP_LOOKUP_ELEM,&two,&got,0),-2);
    require("new present",op(BPF_MAP_LOOKUP_ELEM,&three,&got,0),0);
    require("iterate first",op(BPF_MAP_GET_NEXT_KEY,0,&next,0),0);first=next;
    require("iterate second",op(BPF_MAP_GET_NEXT_KEY,&first,&next,0),0);require("distinct keys",next!=first,1);
    first=next;require("iteration end",op(BPF_MAP_GET_NEXT_KEY,&first,&next,0),-2);
    require("delete hot",op(BPF_MAP_DELETE_ELEM,&one,0,0),0);
    require("delete absent",op(BPF_MAP_DELETE_ELEM,&one,0,0),-2);
    require("delete new",op(BPF_MAP_DELETE_ELEM,&three,0,0),0);close_map();
    print("PASS LRU packet reference, syscall non-touch, eviction, values and iteration\n");
    create_lru(1,4,4);require("single insert",op(BPF_MAP_UPDATE_ELEM,&one,&v,BPF_ANY),0);
    require("upstream full BPF_EXIST limitation",op(BPF_MAP_UPDATE_ELEM,&one,&v,BPF_EXIST),-2);
    close_map();print("Observed pinned stable Linux capacity-one BPF_EXIST eviction limitation\n");
}
static void bounded_churn(unsigned key_bytes,unsigned value_bytes)
{
    create_lru(100,key_bytes,value_bytes);
    __u8 key[16]={0},value[8]={0},got[8]={0};
    for(unsigned i=0;i<3000;i++) {
        memset(key,0,sizeof(key));memcpy(key,&i,4);memset(value,i&255,sizeof(value));
        require("cache insert",op(BPF_MAP_UPDATE_ELEM,key,value,BPF_ANY),0);
        require("cache lookup",op(BPF_MAP_LOOKUP_ELEM,key,got,0),0);
        for(unsigned j=0;j<value_bytes;j++)require("cache value",got[j],value[j]);
    }
    unsigned count=0;__u8 next[16]={0};long ret=op(BPF_MAP_GET_NEXT_KEY,0,next,0);
    while(ret==0) {
        require("bounded entry count",++count<=100,1);memcpy(key,next,key_bytes);
        ret=op(BPF_MAP_GET_NEXT_KEY,key,next,0);
    }
    require("churn iteration end",ret,-2);require("not empty",count>0,1);close_map();
    print("PASS 3000 replacements with Android cache layout ");number(key_bytes);print("/");number(value_bytes);print("\n");
}
static void concurrent_writers(unsigned long allowed)
{
    create_lru(100,4,4);long pids[4];unsigned children=0;
    for(unsigned cpu=0;cpu<64&&children<4;cpu++) {
        if(!(allowed&(1UL<<cpu)))continue;
        /* ARM64 clone(SIGCHLD, NULL, NULL, 0, NULL): separate address space. */
        long pid=call5(__NR_clone,17,0,0,0,0);
        if(pid<0)require("fork writer",pid,0);
        if(pid==0) {
            unsigned long mask=1UL<<cpu;
            require("pin child CPU",syscall3(__NR_sched_setaffinity,0,sizeof(mask),(long)&mask),0);
            for(unsigned i=0;i<5000;i++) {
                __u32 k=(i*33+cpu)%1000,v=i;long ret;
                if(i%5==0) {ret=op(BPF_MAP_DELETE_ELEM,&k,0,0);require("concurrent delete",ret==0||ret==-2,1);}
                else {ret=op(BPF_MAP_UPDATE_ELEM,&k,&v,BPF_ANY);require("concurrent update",ret==0||ret==-12,1);}
            }
            finish(0);
        }
        pids[children++]=pid;
    }
    require("multiple writer CPUs available",children>=2,1);
    for(unsigned i=0;i<children;i++) {
        int status=0;require("wait child",call5(__NR_wait4,pids[i],(long)&status,0,0,0),pids[i]);
        require("writer status",status,0);
    }
    unsigned count=0;__u32 key,next;long ret=op(BPF_MAP_GET_NEXT_KEY,0,&next,0);
    while(ret==0) {require("post-stress count",++count<=100,1);key=next;ret=op(BPF_MAP_GET_NEXT_KEY,&key,&next,0);}
    require("post-stress iteration end",ret,-2);close_map();
    print("PASS ");number(children*5000);print(" operations by ");number(children);print(" separate CPU-pinned processes\n");
}
__attribute__((noreturn)) void _start(void)
{
    unsigned long allowed=0;
    long bytes=syscall3(__NR_sched_getaffinity,0,sizeof(allowed),(long)&allowed);
    require("read CPU affinity",bytes>0&&allowed!=0,1);
    unsigned long first=allowed&-allowed;
    require("pin serial tests",syscall3(__NR_sched_setaffinity,0,sizeof(first),(long)&first),0);
    attributes();refbit_eviction();bounded_churn(4,4);bounded_churn(12,8);
    require("restore CPU mask",syscall3(__NR_sched_setaffinity,0,sizeof(allowed),(long)&allowed),0);
    concurrent_writers(allowed);
    check_map();
    print("LRU_PROBE_PASSED\n");finish(0);
}
