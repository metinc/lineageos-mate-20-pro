/* SPDX-License-Identifier: Apache-2.0 */
/* Test Android's socket-storage/getsockopt contract in an owned cgroup.
 * No connections, packets, pinned programs or attachments to other processes.
 */
#include <asm-generic/unistd.h>
#include <linux/fcntl.h>
#include <linux/bpf.h>
#include <linux/btf.h>
#include <linux/errno.h>

void *memset(void *p,int v,unsigned long n) {
 volatile unsigned char *b=p;for(unsigned long i=0;i<n;i++)b[i]=v;return p;
}
static long sys(long nr,long a,long b,long c,long d,long e,long f) {
 register long x0 __asm__("x0")=a,x1 __asm__("x1")=b,x2 __asm__("x2")=c;
 register long x3 __asm__("x3")=d,x4 __asm__("x4")=e,x5 __asm__("x5")=f;
 register long x8 __asm__("x8")=nr;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8):"memory","cc");
 return x0;
}
static unsigned length(const char *s) { unsigned n=0;while(s[n])n++;return n; }
static void text(const char *s) { sys(__NR_write,1,(long)s,length(s),0,0,0); }
static void number(const char *s,long value) {
 char b[32];unsigned n=sizeof(b);unsigned long v=value<0 ? 0UL-value : (unsigned long)value;
 text(s);b[--n]='\n';do {b[--n]='0'+v%10;v/=10;}while(v);
 if(value<0)b[--n]='-';sys(__NR_write,1,(long)(b+n),sizeof(b)-n,0,0,0);
}
static long bpf(enum bpf_cmd cmd,union bpf_attr *a) {return sys(__NR_bpf,cmd,(long)a,sizeof(*a),0,0,0);}
static void closefd(long fd) {if(fd>=0)sys(__NR_close,fd,0,0,0,0,0);}
static long openfile(const char *p,int flags) {return sys(__NR_openat,AT_FDCWD,(long)p,flags,0,0,0);}
static int writepid(const char *path) {long fd=openfile(path,O_WRONLY|O_CLOEXEC);if(fd<0)return fd;long rc=sys(__NR_write,fd,(long)"0",1,0,0,0);closefd(fd);return rc==1 ? 0 : -1;}

#define I(code,dst,src,off,imm) ((struct bpf_insn){code,dst,src,off,imm})
#define MOV(dst,src) I(BPF_ALU64|BPF_MOV|BPF_X,dst,src,0,0)
#define IMM(dst,v) I(BPF_ALU64|BPF_MOV|BPF_K,dst,0,0,v)
#define LOAD(dst,src,off) I(BPF_LDX|BPF_DW|BPF_MEM,dst,src,off,0)
#define STORE(dst,src,off) I(BPF_STX|BPF_DW|BPF_MEM,dst,src,off,0)
#define SET(dst,off,v) I(BPF_ST|BPF_W|BPF_MEM,dst,0,off,v)
#define CALL(id) I(BPF_JMP|BPF_CALL,0,0,0,id)
#define EXIT I(BPF_JMP|BPF_EXIT,0,0,0,0)
#define MAP(fd) I(BPF_LD|BPF_DW|BPF_IMM,1,BPF_PSEUDO_MAP_FD,0,fd),I(0,0,0,0,0)
#define OFF(field) __builtin_offsetof(struct bpf_sockopt,field)
static char verifier[65536];
static long load(struct bpf_insn *p,unsigned n,unsigned type,unsigned attach) {
 union bpf_attr a={.prog_type=type,.expected_attach_type=attach,.insn_cnt=n,
  .insns=(unsigned long)p,.license=(unsigned long)"GPL",.log_buf=(unsigned long)verifier,
  .log_size=sizeof(verifier),.log_level=1};
 long fd=bpf(BPF_PROG_LOAD,&a);if(fd<0) {number("LOAD_ERROR=",fd);text(verifier);return fd;}
 struct bpf_prog_info info={0};union bpf_attr q={.info={.bpf_fd=fd,.info_len=sizeof(info),.info=(unsigned long)&info}};
 long rc=bpf(BPF_OBJ_GET_INFO_BY_FD,&q);number("JIT_BYTES=",info.jited_prog_len);
 if(rc || !info.jited_prog_len) {closefd(fd);return -1;}return fd;
}
static long attach(long cg,long fd,unsigned type) {
 union bpf_attr a={.target_fd=cg,.attach_bpf_fd=fd,.attach_type=type};return bpf(BPF_PROG_ATTACH,&a);
}
static long detach(long cg,unsigned type) {
 union bpf_attr a={.target_fd=cg,.attach_type=type};return bpf(BPF_PROG_DETACH,&a);
}

int probe(void) {
 const char *root="/tmp/lya-sockopt-contract",*child="/tmp/lya-sockopt-contract/test";
 const char *ownprocs="/tmp/lya-sockopt-contract/test/cgroup.procs",*parentprocs="/tmp/lya-sockopt-contract/cgroup.procs";
 long map=-1,create=-1,option=-1,cg=-1,sock=-1,btffd=-1;int rc=1,mounted=0,moved=0,attached_create=0,attached_option=0;
 if(sys(__NR_getuid,0,0,0,0,0,0)!=0)return 2;
 if(sys(__NR_getpid,0,0,0,0,0,0)==1) {
  if(sys(__NR_mount,(long)"proc",(long)"/proc",(long)"proc",14,0,0))return 3;
 }
 /* Require the starting process to be in the unified root before moving it. */
 char group[64]={0};long f=openfile("/proc/self/cgroup",O_RDONLY|O_CLOEXEC);
 if(f<0)return 4;long got=sys(__NR_read,f,(long)group,63,0,0,0);closefd(f);
 text("START_CGROUP=");text(group);
 /* An unmounted cgroup2 hierarchy may report an empty file. */
 if(got!=0 && !(got==5 && group[0]=='0' && group[1]==':' && group[2]==':' && group[3]=='/' && group[4]=='\n'))return 5;
 if(sys(__NR_mkdirat,AT_FDCWD,(long)root,0700,0,0,0))return 6;
 if(sys(__NR_mount,(long)"none",(long)root,(long)"cgroup2",14,0,0))goto cleanup;
 mounted=1;
 if(sys(__NR_mkdirat,AT_FDCWD,(long)child,0700,0,0,0))goto cleanup;
 cg=openfile(child,O_RDONLY|O_DIRECTORY|O_CLOEXEC);if(cg<0)goto cleanup;
 struct {
  struct btf_header header;
  struct { struct btf_type type; unsigned encoding; } key,integer;
  struct { struct btf_type type; struct btf_member reason; } value;
  char strings[36];
 } types={
  .header={.magic=BTF_MAGIC,.version=BTF_VERSION,.hdr_len=sizeof(struct btf_header),.type_len=56,.str_off=56,.str_len=36},
  .key={{.name_off=1,.info=BTF_KIND_INT<<24,.size=4},(BTF_INT_SIGNED<<24)|32},
  .integer={{.name_off=5,.info=BTF_KIND_INT<<24,.size=8},64},
  .value={{.name_off=9,.info=(BTF_KIND_STRUCT<<24)|1,.size=128},{.name_off=24,.type=2,.offset=128}},
  .strings="\0int\0u64\0SkStorageValue\0dropReasons"};
 union bpf_attr bt={.btf=(unsigned long)&types,.btf_size=sizeof(struct btf_header)+56+36,
  .btf_log_buf=(unsigned long)verifier,.btf_log_size=sizeof(verifier),.btf_log_level=1};
 btffd=bpf(BPF_BTF_LOAD,&bt);number("BTF_LOAD_RESULT=",btffd<0 ? btffd : 0);if(btffd<0) {text(verifier);goto cleanup;}
 union bpf_attr m={.map_type=BPF_MAP_TYPE_SK_STORAGE,.key_size=4,.value_size=128,.max_entries=0,
  .map_flags=BPF_F_NO_PREALLOC,.btf_fd=btffd,.btf_key_type_id=1,.btf_value_type_id=3};
 map=bpf(BPF_MAP_CREATE,&m);number("SK_STORAGE_MAP_RESULT=",map<0 ? map : 0);if(map<0)goto cleanup;
 struct bpf_insn cr[]={MOV(6,1),MAP(map),MOV(2,6),IMM(3,0),IMM(4,BPF_SK_STORAGE_GET_F_CREATE),CALL(BPF_FUNC_sk_storage_get),IMM(0,1),EXIT};
 create=load(cr,sizeof(cr)/sizeof(cr[0]),BPF_PROG_TYPE_CGROUP_SOCK,BPF_CGROUP_INET_SOCK_CREATE);if(create<0)goto cleanup;
 struct bpf_insn op[]={
  MOV(6,1),MAP(map),LOAD(2,6,OFF(sk)),IMM(3,0),IMM(4,0),CALL(BPF_FUNC_sk_storage_get),MOV(7,0),
  LOAD(8,6,OFF(optval)),LOAD(9,6,OFF(optval_end)),MOV(1,8),I(BPF_ALU64|BPF_ADD|BPF_K,1,0,0,8),
  I(BPF_JMP|BPF_JGT|BPF_X,1,9,7,0),I(BPF_JMP|BPF_JEQ|BPF_K,7,0,10,0),
  LOAD(1,7,16),STORE(8,1,0),SET(6,OFF(retval),0),SET(6,OFF(optlen),8),IMM(0,1),EXIT,
  IMM(1,-EINVAL),CALL(BPF_FUNC_set_retval),IMM(0,0),EXIT,
  IMM(1,-EUNATCH),CALL(BPF_FUNC_set_retval),IMM(0,0),EXIT};
 option=load(op,sizeof(op)/sizeof(op[0]),BPF_PROG_TYPE_CGROUP_SOCKOPT,BPF_CGROUP_GETSOCKOPT);if(option<0)goto cleanup;
 if(attach(cg,create,BPF_CGROUP_INET_SOCK_CREATE))goto cleanup;attached_create=1;
 if(attach(cg,option,BPF_CGROUP_GETSOCKOPT))goto cleanup;attached_option=1;
 if(writepid(ownprocs))goto cleanup;moved=1;
 sock=sys(__NR_socket,10,2|O_CLOEXEC,0,0,0,0);number("IPV6_DGRAM_SOCKET_RESULT=",sock<0 ? sock : 0);if(sock<0)goto cleanup;
 int key=sock;unsigned long stored[16]={0};stored[2]=0xDEADC0DEDEADBEEFUL;
 union bpf_attr lookup={.map_fd=map,.key=(unsigned long)&key,.value=(unsigned long)stored};
 long lookup_rc=bpf(BPF_MAP_LOOKUP_ELEM,&lookup);number("SOCKET_STORAGE_LOOKUP_RESULT=",lookup_rc);number("SOCKET_STORAGE_VALUE=",stored[2]);
 unsigned long reason=0xDEADC0DEDEADBEEFUL;unsigned len=8;
 long result=sys(__NR_getsockopt,sock,1,0xAD01D01,(long)&reason,(long)&len,0);
 number("GETSOCKOPT_8_RESULT=",result);number("GETSOCKOPT_8_VALUE=",reason);number("GETSOCKOPT_8_LEN=",len);
 unsigned returned_len=len;
 len=7;long small=sys(__NR_getsockopt,sock,1,0xAD01D01,(long)&reason,(long)&len,0);number("GETSOCKOPT_7_RESULT=",small);
 if(lookup_rc==0 && stored[2]==0 && result==0 && reason==0 && returned_len==8 && len==7 && small==-EINVAL)rc=0;
cleanup:
 closefd(sock);
 if(moved && writepid(parentprocs))rc=10;
 if(attached_option && detach(cg,BPF_CGROUP_GETSOCKOPT))rc=11;
 if(attached_create && detach(cg,BPF_CGROUP_INET_SOCK_CREATE))rc=12;
 closefd(option);closefd(create);closefd(map);closefd(btffd);closefd(cg);
 if(mounted) {
  if(sys(__NR_unlinkat,AT_FDCWD,(long)child,AT_REMOVEDIR,0,0,0))rc=13;
  if(sys(__NR_umount2,(long)root,0,0,0,0,0))rc=14;
 }
 if(sys(__NR_unlinkat,AT_FDCWD,(long)root,AT_REMOVEDIR,0,0,0))rc=15;
 if(rc==0) {
  /* Verify the process really returned to its unhooked parent after detach. */
  long fd=sys(__NR_socket,10,2|O_CLOEXEC,0,0,0,0);
  unsigned long reason=0;unsigned len=8;
  long result=fd<0 ? fd : sys(__NR_getsockopt,fd,1,0xAD01D01,(long)&reason,(long)&len,0);
  closefd(fd);number("GETSOCKOPT_AFTER_DETACH_RESULT=",result);
  if(result!=-ENOPROTOOPT)rc=16;
 }
 number("ACK_BPF_SOCKOPT_CONTRACT_RESULT=",rc);return rc;
}

void finish(int rc) {
 if(sys(__NR_getpid,0,0,0,0,0,0)==1) {
  sys(__NR_sync,0,0,0,0,0,0);
  sys(__NR_reboot,0xfee1dead,672274793,0x4321fedc,0,0,0);
 }
 sys(__NR_exit_group,rc,0,0,0,0,0);for(;;){}
}
__attribute__((naked,noreturn)) void _start(void) {
 __asm__ volatile("bl probe\nbl finish\nb .");
}
