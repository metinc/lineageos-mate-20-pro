/* SPDX-License-Identifier: GPL-2.0-only
 * Query owned, empty cgroups only. Never migrate a task or send traffic.
 * Runner exclusively creates/removes BASE and restores all JIT sysctls.
 */
#include <linux/bpf.h>
#include <asm/unistd.h>
#define BASE "/dev/cg2_bpf/lya-query-test"
#define INS(c,d,s,o,i) ((struct bpf_insn){.code=(c),.dst_reg=(d),.src_reg=(s),.off=(o),.imm=(i)})
typedef __SIZE_TYPE__ usize;
static unsigned checks,queries;static int groups[4]={-1,-1,-1,-1},programs[2]={-1,-1};
static long child;static int owner=1;static char logbuf[8192];
void *memset(void *p,int v,usize n){volatile unsigned char *b=p;while(n--)*b++=v;return p;}
void *memcpy(void *d,const void *s,usize n){volatile unsigned char *a=d;const unsigned char *b=s;while(n--)*a++=*b++;return d;}
static long sc6(long nr,long a,long b,long c,long d,long e,long f) {
 register long x8 __asm__("x8")=nr,x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c;
 register long x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x8),"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5):"memory","cc");return x0;
}
static long sc3(long nr,long a,long b,long c){return sc6(nr,a,b,c,0,0,0);}
static void print(const char *s){usize n=0;while(s[n])n++;while(n){long k=sc3(__NR_write,1,(long)s,n);if(k==-4)continue;if(k<=0)break;s+=k;n-=k;}}
static void number(long n){char b[24];unsigned i=23;b[i]=0;unsigned long v=n<0?-(unsigned long)n:n;do{b[--i]='0'+v%10;v/=10;}while(v);if(n<0)b[--i]='-';print(b+i);}
static long bpf(unsigned cmd,void *a,unsigned size){return sc3(__NR_bpf,cmd,(long)a,size);}
static long detach(int fd,unsigned type){union bpf_attr a={0};a.target_fd=fd;a.attach_type=type;return bpf(9,&a,sizeof(a));}
__attribute__((noreturn)) static void finish(int status) {
 if(owner&&child>0){sc3(__NR_kill,child,9,0);int v;sc6(__NR_wait4,child,(long)&v,0,0,0,0);}
 if(owner)for(int g=3;g>=0;g--)if(groups[g]>=0)for(unsigned t=0;t<2;t++)detach(groups[g],t);
 for(unsigned i=0;i<2;i++)if(programs[i]>=0)sc3(__NR_close,programs[i],0,0);
 for(unsigned i=0;i<4;i++)if(groups[i]>=0)sc3(__NR_close,groups[i],0,0);
 sc3(__NR_exit,status,0,0);__builtin_unreachable();
}
static void require(const char *s,long got,long want){checks++;if(got==want)return;print("FAIL ");print(s);print(" got=");number(got);print(" want=");number(want);print("\n");if(logbuf[0])print(logbuf);finish(1);}
/* Independent modern wire layout: zero extension and explicit numerical ABI. */
union query_attr {struct {__u32 fd,type,flags,attached;__u64 ids;__u32 count;} q;__u64 zero[16];};
_Static_assert(__builtin_offsetof(union query_attr,q.ids)==16,"query pointer offset");
_Static_assert(__builtin_offsetof(union query_attr,q.count)==24,"query count offset");
struct prog_info {__u32 type,id;__u8 tag[8];__u32 jit_len,xlat_len;};
static unsigned query(int fd,unsigned type,unsigned flags,unsigned want_count,unsigned want_flags,unsigned want_id) {
 unsigned ids[3]={0x12345678,0xabcdef12,0x56781234};union query_attr a={0};a.q.fd=fd;a.q.type=type;a.q.flags=flags;a.q.ids=(unsigned long)&ids[1];a.q.count=1;a.q.attached=0xf0f0;
 require("query",bpf(16,&a,sizeof(a)),0);queries++;require("count",a.q.count,want_count);require("local attach flags",a.q.attached,want_flags);
 require("program ID",ids[1],want_count?want_id:0xabcdef12);require("before guard",ids[0],0x12345678);require("after guard",ids[2],0x56781234);return ids[1];
}
static void attach(int fd,int prog,unsigned type,unsigned flags){union bpf_attr a={0};a.target_fd=fd;a.attach_bpf_fd=prog;a.attach_type=type;a.attach_flags=flags;require("attach owned program",bpf(8,&a,sizeof(a)),0);}
static int open_group(const char *path){long fd=sc3(__NR_openat,-100,(long)path,QUERY_O_DIRECTORY);if(fd<0)require("open empty test group",fd,0);return fd;}
static unsigned load(unsigned index,unsigned value) {
 struct bpf_insn code[]={INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,value),INS(BPF_JMP|BPF_EXIT,0,0,0,0)};
 union bpf_attr a={0};a.prog_type=BPF_PROG_TYPE_CGROUP_SKB;a.insn_cnt=2;a.insns=(unsigned long)code;a.license=(unsigned long)"GPL";a.log_buf=(unsigned long)logbuf;a.log_size=sizeof(logbuf);a.log_level=1;
 long fd=bpf(5,&a,sizeof(a));require("load no-side-effect filter",fd>=0,1);programs[index]=fd;logbuf[0]=0;
 struct prog_info info={0};struct {__u32 fd,size;__u64 pointer;} q={fd,sizeof(info),(unsigned long)&info};require("program metadata",bpf(15,&q,sizeof(q)),0);require("program id",info.id>0,1);require("actual JIT mode",info.jit_len>0,EXPECT_JIT);
 print("QUERY_PROGRAM index=");number(index);print(" id=");number(info.id);print(" jit_bytes=");number(info.jit_len);print("\n");return info.id;
}
static void wait_child(void){int status=-1;long v;do{v=sc6(__NR_wait4,child,(long)&status,0,0,0,0);}while(v==-4);require("reap owned child",v,child);child=0;require("child exit status",status,0);}
static void errors(int fd,unsigned type,unsigned id) {
 union query_attr a={0};a.q.fd=fd;a.q.type=type;a.q.count=1;a.q.ids=(unsigned long)&id;
 a.q.flags=2;require("unknown query flags",bpf(16,&a,sizeof(a)),-22);a.q.flags=0;
 a.q.type=2;require("unsupported hook",bpf(16,&a,sizeof(a)),-22);a.q.type=type;
 a.q.fd=-1;require("bad descriptor",bpf(16,&a,sizeof(a)),-9);a.q.fd=fd;
 ((unsigned char *)&a)[28]=1;require("reserved bytes within kernel union",bpf(16,&a,sizeof(a)),-22);((unsigned char *)&a)[28]=0;
 ((unsigned char *)&a)[64]=1;require("unknown ABI extension",bpf(16,&a,sizeof(a)),-7);((unsigned char *)&a)[64]=0;
 a.q.ids=1;require("bad program array",bpf(16,&a,sizeof(a)),-14);
 a.q.count=0;require("count only ignores array",bpf(16,&a,sizeof(a)),0);require("count only value",a.q.count,1);
 a.q.ids=0;a.q.count=0xffffffff;require("null array count only",bpf(16,&a,sizeof(a)),0);require("null array count",a.q.count,1);
 a.q.ids=(unsigned long)&id;a.q.count=1;require("28 byte wire prefix",bpf(16,&a,28),0);
 long mem=sc6(__NR_mmap,0,4096,3,0x22,-1,0);require("map fault fixture",mem>0,1);memcpy((void *)mem,&a,sizeof(a));
 require("readonly fixture",sc3(__NR_mprotect,mem,4096,1),0);
 require("readonly query output",bpf(16,(void *)mem,sizeof(a)),-14);
 a.q.ids=mem;require("readonly ID output",bpf(16,&a,sizeof(a)),-14);require("unmap fixture",sc3(__NR_munmap,mem,4096,0),0);
}
__attribute__((noreturn)) void _start(void) {
 require("root",sc3(__NR_getuid,0,0,0),0);
 groups[0]=open_group(BASE);groups[1]=open_group(BASE "/child");groups[2]=open_group(BASE "/child/grandchild");
 unsigned ids[2]={load(0,1),load(1,1)};
 /* No processes are moved into these groups, and neither program sends traffic. */
 for(unsigned type=0;type<2;type++) {
  for(unsigned g=0;g<3;g++){query(groups[g],type,0,0,0,0);query(groups[g],type,1,0,0,0);}
  attach(groups[0],programs[0],type,1);query(groups[0],type,0,1,1,ids[0]);
  query(groups[1],type,0,0,0,0);query(groups[1],type,1,1,0,ids[0]);query(groups[2],type,1,1,0,ids[0]);
  errors(groups[0],type,ids[0]);
  attach(groups[1],programs[1],type,1);query(groups[1],type,0,1,1,ids[1]);query(groups[2],type,1,1,0,ids[1]);
  attach(groups[0],programs[1],type,1);query(groups[0],type,0,1,1,ids[1]);query(groups[2],type,1,1,0,ids[1]);
  require("detach child",detach(groups[1],type),0);query(groups[1],type,0,0,0,0);query(groups[2],type,1,1,0,ids[1]);
  require("detach parent",detach(groups[0],type),0);query(groups[2],type,1,0,0,0);
  attach(groups[0],programs[0],type,0);query(groups[0],type,0,1,0,ids[0]);query(groups[2],type,1,1,0,ids[0]);
  require("detach non-overridable",detach(groups[0],type),0);
 }
 attach(groups[0],programs[0],0,1);
 require("create descendant after attach",sc3(__NR_mkdirat,-100,(long)(BASE "/late"),0700),0);groups[3]=open_group(BASE "/late");query(groups[3],0,0,0,0,0);query(groups[3],0,1,1,0,ids[0]);
 child=sc6(__NR_clone,17,0,0,0,0,0);require("fork capability child",child>=0,1);
 if(!child){owner=0;struct {__u32 version;int pid;} h={0x20080522,0};struct {__u32 effective,permitted,inheritable;} c[2];require("capget",sc3(__NR_capget,(long)&h,(long)c,0),0);c[0].effective&=~(1U<<12);require("drop NET_ADMIN only",sc3(__NR_capset,(long)&h,(long)c,0),0);require("capget after",sc3(__NR_capget,(long)&h,(long)c,0),0);require("SYS_ADMIN retained",!!(c[0].effective&(1U<<21)),1);require("NET_ADMIN dropped",!!(c[0].effective&(1U<<12)),0);union query_attr q={0};q.q.fd=groups[0];require("query NET_ADMIN gate",bpf(16,&q,sizeof(q)),-1);finish(0);}
 wait_child();
 child=sc6(__NR_clone,17,0,0,0,0,0);require("fork replacement child",child>=0,1);
 if(!child){owner=0;for(unsigned i=0;i<256;i++)attach(groups[0],programs[i&1],0,1);finish(0);}
 for(unsigned i=0;i<256;i++){union query_attr a={0};unsigned id=0;a.q.fd=groups[3];a.q.flags=1;a.q.ids=(unsigned long)&id;a.q.count=1;require("query during replacement",bpf(16,&a,sizeof(a)),0);queries++;require("replacement count",a.q.count,1);require("replacement exact known ID",id==ids[0]||id==ids[1],1);require("inherited flags stay local",a.q.attached,0);}
 wait_child();
 require("detach final parent",detach(groups[0],0),0);query(groups[3],0,1,0,0,0);
 /* Attached reference survives closing the only userspace descriptor. */
 attach(groups[0],programs[0],0,1);require("close attached FD",sc3(__NR_close,programs[0],0,0),0);programs[0]=-1;query(groups[0],0,0,1,1,ids[0]);require("detach last reference",detach(groups[0],0),0);query(groups[3],0,1,0,0,0);
 union {struct {__u32 id,next,flags;} q;__u64 zero[16];} reopen={0};reopen.q.id=ids[0];long got=-1;
 for(unsigned i=0;i<100;i++){got=bpf(13,&reopen,sizeof(reopen));if(got==-2)break;require("ID reopen while draining",got>=0,1);sc3(__NR_close,got,0,0);struct {long sec,nsec;} delay={0,10000000};sc3(__NR_nanosleep,(long)&delay,0,0);}
 require("no leaked program reference",got,-2);
 for(unsigned g=0;g<4;g++)for(unsigned t=0;t<2;t++)query(groups[g],t,0,0,0,0);
 print("CGROUP_QUERY_PROBE_PASSED checks=");number(checks);print(" queries=");number(queries);print(" replacement_iterations=256 children_reaped=1 no_task_migration=1 no_traffic=1\n");finish(0);
}
