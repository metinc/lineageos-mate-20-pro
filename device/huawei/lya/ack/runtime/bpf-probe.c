/* SPDX-License-Identifier: Apache-2.0 */
/* Process-local BPF API/JIT execution probe. No attachments, pins, sysctl
 * writes, network traffic, filesystem writes or device accesses.
 */
#include <asm-generic/unistd.h>
#include <linux/bpf.h>

void *memset(void *dest, int value, unsigned long count) {
 volatile unsigned char *p=dest;
 for(unsigned long i=0;i<count;i++) p[i]=(unsigned char)value;
 return dest;
}

static long call(long n, long a, long b, long c) {
 register long x0 __asm__("x0")=a, x1 __asm__("x1")=b, x2 __asm__("x2")=c;
 register long x8 __asm__("x8")=n;
 __asm__ volatile("svc #0":"+r"(x0):"r"(x1),"r"(x2),"r"(x8):"memory","cc");
 return x0;
}

static void number(const char *label, long value) {
 long len=0;
 while (label[len]) len++;
 call(__NR_write,1,(long)label,len);
 char buf[32]; unsigned used=sizeof(buf); unsigned long v;
 buf[--used]='\n';
 v=value<0 ? 0UL-(unsigned long)value : (unsigned long)value;
 do { buf[--used]='0'+v%10; v/=10; } while(v);
 if(value<0) buf[--used]='-';
 call(__NR_write,1,(long)(buf+used),sizeof(buf)-used);
}

static long bpf(enum bpf_cmd cmd, union bpf_attr *attr) {
 return call(__NR_bpf,cmd,(long)attr,sizeof(*attr));
}

static long load_return_program(unsigned value) {
 struct bpf_insn insns[]={
  {.code=BPF_ALU64|BPF_MOV|BPF_K,.dst_reg=BPF_REG_0,.imm=value},
  {.code=BPF_JMP|BPF_EXIT},
 };
 union bpf_attr load={.prog_type=BPF_PROG_TYPE_SOCKET_FILTER,.insn_cnt=2,
                     .insns=(unsigned long)insns,.license=(unsigned long)"GPL"};
 long fd=bpf(BPF_PROG_LOAD,&load);
 if(fd<0)return fd;
 struct bpf_prog_info info={0};
 union bpf_attr inspect={.info={.bpf_fd=fd,.info_len=sizeof(info),
                               .info=(unsigned long)&info}};
 if(bpf(BPF_OBJ_GET_INFO_BY_FD,&inspect)<0 || !info.jited_prog_len) {
  call(__NR_close,fd,0,0);return -1;
 }
 return fd;
}

static int run_return_program(long fd,unsigned expected) {
 unsigned char packet[64]={0},output[64]={0};
 union bpf_attr run={.test={.prog_fd=fd,.data_size_in=sizeof(packet),
                           .data_size_out=sizeof(output),.data_in=(unsigned long)packet,
                           .data_out=(unsigned long)output,.repeat=1}};
 return bpf(BPF_PROG_TEST_RUN,&run)==0 && run.test.retval==expected;
}

/* Keep neighbors alive while replacing half the code allocations. A serial
 * load/close test cannot expose a protected page shared by live programs.
 */
static int simultaneous_programs(void) {
 long fd[16];unsigned expected[16];unsigned executions=0;
 for(unsigned round=0;round<2;round++) {
  for(unsigned i=0;i<16;i++)fd[i]=-1;
  for(unsigned i=0;i<16;i++) {
   expected[i]=100*round+i+1;fd[i]=load_return_program(expected[i]);
   if(fd[i]<0)goto failed;
  }
  for(unsigned i=0;i<16;i++) {
   if(!run_return_program(fd[i],expected[i]))goto failed;
   executions++;
  }
  for(unsigned i=0;i<16;i+=2) {
   call(__NR_close,fd[i],0,0);fd[i]=-1;
   expected[i]=1000+100*round+i;fd[i]=load_return_program(expected[i]);
   if(fd[i]<0)goto failed;
  }
  for(unsigned i=0;i<16;i++) {
   if(!run_return_program(fd[i],expected[i]))goto failed;
   executions++;
  }
  for(unsigned i=0;i<16;i++)call(__NR_close,fd[i],0,0);
 }
 number("ACK_BPF_SIMULTANEOUS_JIT_EXECUTIONS=",executions);
 return 1;
failed:
 for(unsigned i=0;i<16;i++)if(fd[i]>=0)call(__NR_close,fd[i],0,0);
 return 0;
}

int lya_bpf_probe(void) {
 long uid=call(__NR_getuid,0,0,0);
 number("UID=",uid);
 if(uid!=0) return 2;
 union bpf_attr create={.map_type=BPF_MAP_TYPE_ARRAY,.key_size=4,
                       .value_size=8,.max_entries=1};
 long map=bpf(BPF_MAP_CREATE,&create);
 number("BPF_MAP_CREATE_RESULT=",map<0 ? map : 0);
 if(map<0) return 3;
 unsigned key=0; unsigned long value=0x12345678UL, actual=0;
 union bpf_attr element={.map_fd=map,.key=(unsigned long)&key,
                        .value=(unsigned long)&value,.flags=BPF_ANY};
 long rc=bpf(BPF_MAP_UPDATE_ELEM,&element);
 number("BPF_MAP_UPDATE_RESULT=",rc);
 if(rc<0) return 4;
 element.value=(unsigned long)&actual;
 rc=bpf(BPF_MAP_LOOKUP_ELEM,&element);
 number("BPF_MAP_LOOKUP_RESULT=",rc);
 number("BPF_MAP_VALUE_MATCH=",actual==value);
 call(__NR_close,map,0,0);
 if(rc<0 || actual!=value) return 5;

 struct bpf_insn insns[]={
  {.code=BPF_ALU64|BPF_MOV|BPF_K,.dst_reg=BPF_REG_0,.imm=42},
  {.code=BPF_JMP|BPF_EXIT},
 };
 char verifier[4096]={0};
 union bpf_attr load={.prog_type=BPF_PROG_TYPE_SOCKET_FILTER,.insn_cnt=2,
                     .insns=(unsigned long)insns,.license=(unsigned long)"GPL",
                     .log_buf=(unsigned long)verifier,.log_size=sizeof(verifier),
                     .log_level=1};
 long program=bpf(BPF_PROG_LOAD,&load);
 number("BPF_PROG_LOAD_RESULT=",program<0 ? program : 0);
 if(program<0) {
  unsigned len=0;while(len<sizeof(verifier) && verifier[len]) len++;
  call(__NR_write,1,(long)verifier,len);
  return 6;
 }
 struct bpf_prog_info info={0};
 union bpf_attr inspect={.info={.bpf_fd=program,.info_len=sizeof(info),
                               .info=(unsigned long)&info}};
 rc=bpf(BPF_OBJ_GET_INFO_BY_FD,&inspect);
 number("BPF_PROG_INFO_RESULT=",rc);
 number("BPF_JITED_PROGRAM_BYTES=",info.jited_prog_len);
 if(rc<0 || !info.jited_prog_len) return 7;
 unsigned char packet[64]={0}, output[64]={0};
 union bpf_attr run={.test={.prog_fd=program,.data_size_in=sizeof(packet),
                           .data_size_out=sizeof(output),.data_in=(unsigned long)packet,
                           .data_out=(unsigned long)output,.repeat=1}};
 rc=bpf(BPF_PROG_TEST_RUN,&run);
 number("BPF_PROG_TEST_RUN_RESULT=",rc);
 number("BPF_PROGRAM_RETURN_VALUE=",run.test.retval);
 call(__NR_close,program,0,0);
 if(rc<0 || run.test.retval!=42) return 8;
 number("ACK_BPF_MAP_AND_JIT_EXECUTION_VERIFIED=",1);
 if(!simultaneous_programs())return 9;
 return 0;
}

__attribute__((naked,noreturn)) void _start(void) {
 __asm__ volatile("bl lya_bpf_probe\nmov x8, #94\nsvc #0\nb .");
}
