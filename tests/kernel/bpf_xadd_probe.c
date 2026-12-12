/* SPDX-License-Identifier: GPL-2.0-only
 * Freestanding AArch64 XADD32/64 execution test. Private ARRAY map and owned
 * SCHED_CLS programs only; TEST_RUN never attaches or dispatches traffic.
 */
#include <linux/bpf.h>
#include <asm/unistd.h>
#ifndef EXPECT_JIT
#error EXPECT_JIT must be defined
#endif
#ifndef EXPECT_HARDEN
#error EXPECT_HARDEN must be defined
#endif
#define MAP_BYTES 65536U
#define TARGET 32768U
#define WORKER_LIMIT 4U
#define WORKER_LOOPS 64U
#define REPEAT 128U
#define INS(c,d,s,o,i) ((struct bpf_insn){.code=(c),.dst_reg=(d),.src_reg=(s),.off=(o),.imm=(i)})
typedef __SIZE_TYPE__ usize;
static int owned[16], owned_count;
static long children[WORKER_LIMIT];
static unsigned child_count, programs_loaded, serial_cases;
static unsigned long invocations;
static char verifier_log[32768];
static __u8 initial[MAP_BYTES], expected[MAP_BYTES], actual[MAP_BYTES];
static __u8 packet[64], packet_out[96];
static struct bpf_insn code[128];
static unsigned count;
struct run_attr { __u32 fd,retval,size_in,size_out; __u64 data_in,data_out; __u32 repeat,duration; };
struct program_prefix { __u32 type,id; __u8 tag[8]; __u32 jit_len,xlat_len; };
_Static_assert(sizeof(struct run_attr)==40,"TEST_RUN prefix");

void *memset(void *p,int v,usize n) { volatile __u8 *b=p;while(n--)*b++=v;return p; }
void *memcpy(void *d,const void *s,usize n) { volatile __u8 *a=d;const __u8 *b=s;while(n--)*a++=*b++;return d; }
static long sc5(long nr,long a,long b,long c,long d,long e)
{
 register long x8 __asm__("x8")=nr,x0 __asm__("x0")=a,x1 __asm__("x1")=b;
 register long x2 __asm__("x2")=c,x3 __asm__("x3")=d,x4 __asm__("x4")=e;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x8),"r"(x1),"r"(x2),"r"(x3),"r"(x4):"memory","cc");return x0;
}
static long sc3(long nr,long a,long b,long c) { return sc5(nr,a,b,c,0,0); }
static void print(const char *s)
{
 usize n=0;while(s[n])n++;
 while(n) { long r=sc3(__NR_write,1,(long)s,n);if(r==-4)continue;if(r<=0)break;s+=r;n-=r; }
}
static void number(__u64 n) { char b[24];unsigned i=23;b[i]=0;do {b[--i]='0'+n%10;n/=10;}while(n);print(b+i); }
static void hex(__u64 n) { char b[19]="0x0000000000000000";for(unsigned i=0;i<16;i++){b[17-i]="0123456789abcdef"[n&15];n>>=4;}print(b); }
__attribute__((noreturn)) static void finish(int status)
{
 /* Only unreaped children of this probe are signalled. No unrelated process
  * or shared application descriptor is ever touched. */
 for(unsigned i=0;i<child_count;i++)if(children[i]>0)sc3(__NR_kill,children[i],9,0);
 for(unsigned i=0;i<child_count;i++)if(children[i]>0) {
  int value;long r;do {r=sc5(__NR_wait4,children[i],(long)&value,0,0,0);}while(r==-4);
  children[i]=0;
 }
 while(owned_count)sc3(__NR_close,owned[--owned_count],0,0);
 sc3(__NR_exit,status,0,0);__builtin_unreachable();
}
static void require(const char *s,__u64 a,__u64 b)
{
 if(a==b)return;print("FAIL ");print(s);print(" actual=");hex(a);print(" expected=");hex(b);print("\n");
 if(verifier_log[0])print(verifier_log);finish(1);
}
static int keep(long fd)
{
 if(fd<0)require("owned descriptor creation",fd,0);
 require("descriptor capacity",owned_count<16,1);owned[owned_count++]=fd;return fd;
}
static void close_owned(int fd)
{
 int found=0;for(int i=0;i<owned_count;i++)if(owned[i]==fd){owned[i]=owned[--owned_count];found=1;break;}
 require("close only owned descriptor",found,1);require("close descriptor",sc3(__NR_close,fd,0,0),0);
}
static long bpf(unsigned cmd,union bpf_attr *a) { return sc3(__NR_bpf,cmd,(long)a,sizeof(*a)); }
static __u64 now_ns(void)
{
 struct {long sec,nsec;} t;require("monotonic clock",sc3(__NR_clock_gettime,1,(long)&t,0),0);
 return (__u64)t.sec*1000000000+t.nsec;
}
static void brief_wait(void)
{
 struct {long sec,nsec;} t={0,1000000};long r=sc3(__NR_nanosleep,(long)&t,0,0);require("poll sleep",r==0||r==-4,1);
}
static unsigned read_setting(const char *path)
{
 int fd=keep(sc3(__NR_openat,-100,(long)path,0));char s[32];long n=sc3(__NR_read,fd,(long)s,sizeof(s));close_owned(fd);
 require("read sysctl",n>0&&n<32,1);unsigned v=0;for(long i=0;i<n&&s[i]!='\n';i++){require("numeric sysctl",s[i]>='0'&&s[i]<='9',1);v=v*10+s[i]-'0';}return v;
}
static void emit(struct bpf_insn i) { require("instruction bound",count<128,1);code[count++]=i; }
static void imm64(unsigned reg,__u64 value)
{
 emit(INS(BPF_LD|BPF_DW|BPF_IMM,reg,0,0,(__u32)value));emit(INS(0,0,0,0,(__u32)(value>>32)));
}
static unsigned begin_program(int map)
{
 count=0;emit(INS(BPF_ST|BPF_MEM|BPF_W,10,0,-4,0));
 emit(INS(BPF_LD|BPF_DW|BPF_IMM,1,BPF_PSEUDO_MAP_FD,0,map));emit(INS(0,0,0,0,0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_X,2,10,0,0));emit(INS(BPF_ALU64|BPF_ADD|BPF_K,2,0,0,-4));
 emit(INS(BPF_JMP|BPF_CALL,0,0,0,BPF_FUNC_map_lookup_elem));
 unsigned jump=count;emit(INS(BPF_JMP|BPF_JEQ|BPF_K,0,0,0,0));
 emit(INS(BPF_ALU64|BPF_MOV|BPF_X,6,0,0,0));return jump;
}
static void end_program(unsigned jump)
{
 emit(INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0x1234));emit(INS(BPF_JMP|BPF_EXIT,0,0,0,0));
 code[jump].off=count-jump-1;emit(INS(BPF_ALU64|BPF_MOV|BPF_K,0,0,0,0));emit(INS(BPF_JMP|BPF_EXIT,0,0,0,0));
}
static int load_program(void)
{
 union bpf_attr a={0};memset(verifier_log,0,sizeof(verifier_log));
 a.prog_type=BPF_PROG_TYPE_SCHED_CLS;a.insn_cnt=count;a.insns=(unsigned long)code;
 a.license=(unsigned long)"GPL";a.log_buf=(unsigned long)verifier_log;a.log_size=sizeof(verifier_log);a.log_level=1;
 int fd=keep(bpf(BPF_PROG_LOAD,&a));memset(verifier_log,0,sizeof(verifier_log));
 struct program_prefix p={0};struct {__u32 fd,len;__u64 ptr;} info={fd,sizeof(p),(unsigned long)&p};
 require("read program metadata",sc3(__NR_bpf,15,(long)&info,sizeof(info)),0);
 require("program type",p.type,BPF_PROG_TYPE_SCHED_CLS);require("program assigned ID",p.id>0,1);
 print("XADD_PROGRAM index=");number(programs_loaded);print(" jit_bytes=");number(p.jit_len);print(" tag=");
 for(unsigned i=0;i<8;i++){char h[3]={"0123456789abcdef"[p.tag[i]>>4],"0123456789abcdef"[p.tag[i]&15],0};print(h);}print("\n");
 require("actual XADD JIT execution mode",p.jit_len>0,EXPECT_JIT);programs_loaded++;return fd;
}
static void map_op(int map,unsigned op,void *value)
{
 __u32 key=0;union bpf_attr a={0};a.map_fd=map;a.key=(unsigned long)&key;a.value=(unsigned long)value;
 require("private array operation",bpf(op,&a),0);
}
static void fill_map(void)
{
 for(unsigned i=0;i<MAP_BYTES;i++)initial[i]=(i*23+0x5a)&255;
 memcpy(expected,initial,sizeof(expected));
}
static void run_program(int fd,unsigned repeat)
{
 struct run_attr a={0};a.fd=fd;a.size_in=sizeof(packet);a.size_out=sizeof(packet_out);
 a.data_in=(unsigned long)packet;a.data_out=(unsigned long)packet_out;a.repeat=repeat;
 memset(packet_out,0xa5,sizeof(packet_out));require("execute own synthetic packet",sc3(__NR_bpf,10,(long)&a,sizeof(a)),0);
 require("program return and preserved registers",a.retval,0x1234);require("output packet size",a.size_out,sizeof(packet));
 for(unsigned i=0;i<sizeof(packet_out);i++)require("packet and output guard",packet_out[i],i<sizeof(packet)?packet[i]:0xa5);
}
static void check_value(int map)
{
 map_op(map,BPF_MAP_LOOKUP_ELEM,actual);
 for(unsigned i=0;i<MAP_BYTES;i++)if(actual[i]!=expected[i]) {
  print("MAP_MISMATCH offset=");number(i);print("\n");require("exact value and protection bytes",actual[i],expected[i]);
 }
}
static void serial(int map)
{
 const int offsets[]={-32768,-24,0,24,32760};
 const __u64 before[2][3]={{0xffffffff,0x80000000,0x11223344},{~(__u64)0,0xfedcba9876543210ULL,0x8877665544332211ULL}};
 const __u64 add[2][3]={{0xdeadbeef00000001ULL,0x1234567880000001ULL,0xffffffff00000000ULL},{1,0x1234567887654321ULL,~(__u64)0}};
 for(unsigned width=0;width<2;width++)for(unsigned oi=0;oi<5;oi++)for(unsigned source=0;source<10;source++) {
  if(source==6)continue;
  for(unsigned vector=0;vector<3;vector++) {
   fill_map();unsigned bytes=width?8:4;
   memcpy(initial+TARGET,&before[width][vector],bytes);memcpy(expected+TARGET,&before[width][vector],bytes);
   __u64 sum=before[width][vector]+add[width][vector];memcpy(expected+TARGET,&sum,bytes);
   unsigned jump=begin_program(map),slot=0;
   for(unsigned reg=0;reg<10;reg++)if(reg!=6) {
    __u64 value=reg==source?add[width][vector]:0x91a2b3c400000000ULL+reg*0x01020304ULL+vector;
    imm64(reg,value);memcpy(expected+64+8*slot,&value,8);slot++;
   }
   int adjustment=TARGET-offsets[oi];
   /* Preserve the original map pointer as a typed stack spill. The old
    * verifier loses bounds when subtracting the adjustment back to zero. */
   emit(INS(BPF_STX|BPF_MEM|BPF_DW,10,6,-16,0));
   emit(INS(BPF_ALU64|BPF_ADD|BPF_K,6,0,0,adjustment));
   emit(INS(BPF_STX|BPF_XADD|(width?BPF_DW:BPF_W),6,source,offsets[oi],0));
   emit(INS(BPF_LDX|BPF_MEM|BPF_DW,6,10,-16,0));
   slot=0;for(unsigned reg=0;reg<10;reg++)if(reg!=6)emit(INS(BPF_STX|BPF_MEM|BPF_DW,6,reg,64+8*slot++,0));
   emit(INS(BPF_LDX|BPF_MEM|BPF_W,1,10,-4,0));emit(INS(BPF_STX|BPF_MEM|BPF_W,6,1,160,0));
   memset(expected+160,0,4);end_program(jump);map_op(map,BPF_MAP_UPDATE_ELEM,initial);
   int fd=load_program();run_program(fd,1);check_value(map);close_owned(fd);serial_cases++;invocations++;
  }
 }
 require("serial matrix count",serial_cases,270);print("PASS XADD_SERIAL cases=270 widths=32,64 source_registers=9 offsets=5 vectors=3\n");
}
static int concurrency_program(int map)
{
 unsigned jump=begin_program(map);
 imm64(1,0xdeadbeef00000003ULL);imm64(2,7);
 emit(INS(BPF_ALU64|BPF_ADD|BPF_K,6,0,0,TARGET));
 emit(INS(BPF_STX|BPF_XADD|BPF_W,6,1,0,0));emit(INS(BPF_STX|BPF_XADD|BPF_DW,6,2,16,0));
 imm64(3,0xdeadbeef00000003ULL);unsigned bad1=count;emit(INS(BPF_JMP|BPF_JNE|BPF_X,1,3,0,0));
 unsigned bad2=count;emit(INS(BPF_JMP|BPF_JNE|BPF_K,2,0,0,7));
 end_program(jump);code[bad1].off=count-2-bad1-1;code[bad2].off=count-2-bad2-1;
 return load_program();
}
static void concurrent(int map)
{
 unsigned long allowed=0;require("CPU affinity available",sc3(__NR_sched_getaffinity,0,sizeof(allowed),(long)&allowed)>0,1);
 unsigned cpus[WORKER_LIMIT],workers=0;
 for(unsigned cpu=0;cpu<64&&workers<WORKER_LIMIT;cpu++)if(allowed&(1UL<<cpu))cpus[workers++]=cpu;
 require("at least two worker CPUs",workers>=2,1);
 fill_map();__u32 start32=0xffff0000;__u64 start64=0xfffffffffffe0000ULL;
 memcpy(initial+TARGET,&start32,4);memcpy(initial+TARGET+16,&start64,8);memcpy(expected,initial,sizeof(expected));
 unsigned long times=workers*WORKER_LOOPS*REPEAT;__u32 want32=start32+3*times;__u64 want64=start64+7*times;
 memcpy(expected+TARGET,&want32,4);memcpy(expected+TARGET+16,&want64,8);map_op(map,BPF_MAP_UPDATE_ELEM,initial);
 int fd=concurrency_program(map),ready[2],gate[2];
 require("ready pipe",sc3(__NR_pipe2,(long)ready,0,0),0);keep(ready[0]);keep(ready[1]);
 require("start pipe",sc3(__NR_pipe2,(long)gate,0,0),0);keep(gate[0]);keep(gate[1]);
 long parent=sc3(__NR_getpid,0,0,0);
 for(unsigned i=0;i<workers;i++) {
  long pid=sc5(__NR_clone,17,0,0,0,0);if(pid<0)require("fork worker",pid,0);
  if(!pid) {
   /* Fork creates a separate address space; do not inherit cleanup authority
    * for siblings whose PIDs were already recorded by the parent. */
   child_count=0;
   require("worker dies with parent",sc5(__NR_prctl,1,9,0,0,0),0);
   require("parent still alive",sc3(__NR_getppid,0,0,0),parent);
   struct {long interval_sec,interval_usec,value_sec,value_usec;} timer={0,0,20,0};
   require("bounded worker lifetime",sc3(__NR_setitimer,0,(long)&timer,0),0);
   close_owned(ready[0]);close_owned(gate[1]);unsigned long mask=1UL<<cpus[i];
   require("pin worker CPU",sc3(__NR_sched_setaffinity,0,sizeof(mask),(long)&mask),0);
   char token=1;require("worker ready",sc3(__NR_write,ready[1],(long)&token,1),1);close_owned(ready[1]);
   require("shared start barrier",sc3(__NR_read,gate[0],(long)&token,1),1);close_owned(gate[0]);
   for(unsigned n=0;n<WORKER_LOOPS;n++)run_program(fd,REPEAT);
   finish(0);
  }
  children[child_count++]=pid;
 }
 close_owned(ready[1]);close_owned(gate[0]);
 require("nonblocking ready pipe",sc3(__NR_fcntl,ready[0],4,2048),0);
 __u64 deadline=now_ns()+30000000000ULL;unsigned seen=0;
 while(seen<workers) {
  char tokens[WORKER_LIMIT];long n=sc3(__NR_read,ready[0],(long)tokens,workers-seen);
  if(n>0)seen+=n;else if(n!=-11&&n!=-4)require("all workers reached barrier",n,1);
  require("bounded readiness wait",now_ns()<deadline,1);if(seen<workers)brief_wait();
 }
 close_owned(ready[0]);char tokens[WORKER_LIMIT]={1,1,1,1};
 require("release all workers",sc3(__NR_write,gate[1],(long)tokens,workers),workers);close_owned(gate[1]);
 unsigned remaining=workers;
 while(remaining) {
  for(unsigned i=0;i<child_count;i++)if(children[i]>0) {
   int status=0;long got=sc5(__NR_wait4,children[i],(long)&status,1,0,0);
   if(got==children[i]) {children[i]=0;remaining--;require("worker exit status",status,0);}
   else require("poll owned child",got==0||got==-4,1);
  }
  require("bounded worker completion",now_ns()<deadline,1);if(remaining)brief_wait();
 }
 child_count=0;check_value(map);close_owned(fd);invocations+=times;
 print("PASS XADD_CONCURRENT workers=");number(workers);print(" loops=");number(WORKER_LOOPS);print(" repeat=");number(REPEAT);
 print(" invocations=");number(times);print(" expected32=");number(want32);print(" expected64=");number(want64);print(" children_reaped=1 guards_intact=1\n");
}
__attribute__((noreturn)) void _start(void)
{
 print("XADD_PROBE_BEGIN expect_jit=");number(EXPECT_JIT);print(" expect_harden=");number(EXPECT_HARDEN);print("\n");
 require("root",sc3(__NR_getuid,0,0,0),0);
 require("requested JIT sysctl",read_setting("/proc/sys/net/core/bpf_jit_enable"),EXPECT_JIT);
 require("requested harden sysctl",read_setting("/proc/sys/net/core/bpf_jit_harden"),EXPECT_HARDEN);
 for(unsigned i=0;i<sizeof(packet);i++)packet[i]=(i*13+7)&255;packet[12]=8;packet[13]=0;packet[14]=0x45;
 union bpf_attr a={0};a.map_type=BPF_MAP_TYPE_ARRAY;a.key_size=4;a.value_size=MAP_BYTES;a.max_entries=1;
 int map=keep(bpf(BPF_MAP_CREATE,&a));serial(map);concurrent(map);close_owned(map);
 require("all descriptors explicitly closed",owned_count,0);require("all children waited",child_count,0);
 require("all program modes checked",programs_loaded,271);
 print("XADD_PROBE_PASSED serial_cases=270 concurrent_cases=1 programs=271 invocations=");number(invocations);
 print(" children_reaped=1 owned_fds_closed=1 no_network_operations=1\n");finish(0);
}
