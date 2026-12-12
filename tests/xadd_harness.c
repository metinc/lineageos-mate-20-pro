/* Freestanding test appended to the actual, unchanged ARM64 JIT prefix.
 * Kernel instruction generators and build_insn are real; allocation and entry
 * are userspace test scaffolding. No kernel/device execution is claimed.
 */
unsigned long __stack_chk_guard = 0x3141592653589793UL;
static unsigned long assertions, executions, retries, encodings, diagnostics;
static long test_syscall6(long nr, long a0, long a1, long a2,
                         long a3, long a4, long a5)
{
 register long x0 asm("x0")=a0, x1 asm("x1")=a1, x2 asm("x2")=a2;
 register long x3 asm("x3")=a3, x4 asm("x4")=a4, x5 asm("x5")=a5;
 register long x8 asm("x8")=nr;
 asm volatile("svc #0" : "+r"(x0) : "r"(x1),"r"(x2),"r"(x3),"r"(x4),"r"(x5),"r"(x8) : "memory","cc");
 return x0;
}
static __attribute__((noreturn)) void test_finish(int status)
{
 test_syscall6(93,status,0,0,0,0,0); __builtin_unreachable();
}
void __attribute__((noreturn)) __stack_chk_fail(void) { test_finish(90); }
int printk(const char *fmt, ...) { diagnostics++; return 0; }
void *memset(void *dst,int v,size_t n) { u8 *p=dst;while(n--)*p++=v;return dst; }
void *memcpy(void *dst,const void *src,size_t n) { u8 *d=dst;const u8 *s=src;while(n--)*d++=*s++;return dst; }
u64 __bpf_call_base(u64 a,u64 b,u64 c,u64 d,u64 e) { test_finish(91); }
int skb_copy_bits(const struct sk_buff *skb,int off,void *to,int len) { test_finish(92); }
void *bpf_internal_load_pointer_neg_helper(const struct sk_buff *skb,int k,unsigned int size) { test_finish(94); }
static void test_write(const void *data,unsigned long n)
{
 const char *p=data;long v;
 while(n){v=test_syscall6(64,1,(long)p,n,0,0,0);if(v<=0)test_finish(93);p+=v;n-=v;}
}
static void check(bool good,unsigned long line)
{
 assertions++;
 if(!good){unsigned long out[]={0x584144444641494cUL,line,assertions,executions};test_write(out,sizeof(out));test_finish(1);}
}
#define CHECK(x) check(!!(x),__LINE__)
extern void xadd_invoke(void *code,unsigned long *registers,unsigned long address);
static void check_encoders(void)
{
 unsigned int width,rt,rn,rs;u32 word,expected;
 /* Independent architectural bit patterns, not the production encoder macros. */
 for(width=0;width<4;width++)for(rt=0;rt<32;rt++)for(rn=0;rn<32;rn++) {
  word=aarch64_insn_gen_load_store_ex(rt,rn,31,width,AARCH64_INSN_LDST_LOAD_EX);
  expected=0x085f7c00U|(width<<30)|(rn<<5)|rt;
  CHECK(word==expected);encodings++;
  for(rs=0;rs<32;rs++){
   word=aarch64_insn_gen_load_store_ex(rt,rn,rs,width,AARCH64_INSN_LDST_STORE_EX);
   expected=0x08007c00U|(width<<30)|(rs<<16)|(rn<<5)|rt;
   CHECK(word==expected);encodings++;
  }
 }
 CHECK(aarch64_insn_gen_load_store_ex(0,1,31,4,AARCH64_INSN_LDST_LOAD_EX)==AARCH64_BREAK_FAULT);
 CHECK(aarch64_insn_gen_load_store_ex(0,1,31,-1,AARCH64_INSN_LDST_LOAD_EX)==AARCH64_BREAK_FAULT);
 CHECK(aarch64_insn_gen_load_store_ex(0,1,2,2,99)==AARCH64_BREAK_FAULT);
 CHECK(aarch64_insn_gen_load_store_ex(32,1,2,2,AARCH64_INSN_LDST_STORE_EX)==AARCH64_BREAK_FAULT);
 CHECK(aarch64_insn_gen_load_store_ex(0,32,2,2,AARCH64_INSN_LDST_STORE_EX)==AARCH64_BREAK_FAULT);
 CHECK(aarch64_insn_gen_load_store_ex(0,1,32,2,AARCH64_INSN_LDST_STORE_EX)==AARCH64_BREAK_FAULT);
 CHECK(aarch64_insn_gen_load_store_ex(-1,1,2,2,AARCH64_INSN_LDST_STORE_EX)==AARCH64_BREAK_FAULT);
}
static void check_one(u32 *image,unsigned int dw,unsigned int dst,unsigned int src,
                      int off,unsigned long value,unsigned long initial,bool retry)
{
 /* A complete real bpf_prog header is used so build_insn's pointer arithmetic
  * is valid; synthetic instruction bytes are stored in its flexible array. */
 static union { unsigned long align; unsigned char bytes[sizeof(struct bpf_prog)+sizeof(struct bpf_insn)]; } storage;
 struct bpf_prog *prog=(void *)storage.bytes;
 struct jit_ctx sizing={.prog=prog},actual={.prog=prog,.image=image};
 struct bpf_insn *insn=prog->insnsi;
 unsigned char data[128] __aligned(8),expected[128];
 unsigned long regs[13],saved[13],address,operand,result,header[10];
 unsigned int j,start,base;int n;
 CHECK(test_syscall6(226,(long)image,4096,3,0,0,0)==0);
 for(j=0;j<128;j++)data[j]=(j*73+0x57)&255;
 address=(unsigned long)&data[64];
 *(unsigned long *)&data[64]=initial;
 for(j=0;j<13;j++)regs[j]=0x87432100abcde000UL+j*0x113UL;
 regs[src]=value;regs[dst]=address-(long)off;
 memcpy(saved,regs,sizeof(regs));memcpy(expected,data,sizeof(data));
 operand=regs[src];
 result=dw?initial+operand:(initial&0xffffffff00000000UL)|(u32)((u32)initial+(u32)operand);
 *(unsigned long *)&expected[64]=result;
 memset(prog,0,sizeof(storage));prog->len=1;
 insn->code=BPF_STX|BPF_XADD|(dw?BPF_DW:BPF_W);insn->dst_reg=dst;insn->src_reg=src;insn->off=off;
 CHECK(build_insn(insn,&sizing)==0);CHECK(build_insn(insn,&actual)==0);
 CHECK(actual.idx==sizing.idx);CHECK(actual.idx==(off?6:4));
 n=actual.idx;start=n-4;base=off?10:bpf2a64[dst];
 /* Golden words check retry target, width and all register fields before
  * executing any generated instruction, including mutation-test variants. */
 CHECK(le32_to_cpu(image[start])==((dw?0xc85f7c00U:0x885f7c00U)|(base<<5)|11));
 CHECK(le32_to_cpu(image[start+1])==((dw?0x8b000000U:0x0b000000U)|(bpf2a64[src]<<16)|(11<<5)|11));
 CHECK(le32_to_cpu(image[start+2])==((dw?0xc8007c00U:0x88007c00U)|(12<<16)|(base<<5)|11));
 CHECK(le32_to_cpu(image[start+3])==0x35ffffacU); /* CBNZ W12,-3 */
 emit(A64_RET(A64_LR),&actual);
 CHECK(test_syscall6(226,(long)image,4096,5,0,0,0)==0);
 /* Retry mode enters the unchanged fragment at its STXR with a poisoned
  * candidate value and CLREX, forcing that first store to fail. Its real
  * CBNZ must return to LDXR before the correct result can be produced. */
 xadd_invoke(image+(retry?start+2:0),regs,address);
 for(j=0;j<128;j++)CHECK(data[j]==expected[j]);
 for(j=0;j<13;j++)CHECK(regs[j]==saved[j]);
 executions++;retries+=retry;
 header[0]=0x5841444443415345UL;header[1]=executions;header[2]=dw;
 header[3]=dst;header[4]=src;header[5]=(long)off;header[6]=retry;
 header[7]=n;header[8]=operand;header[9]=result;
 test_write(header,sizeof(header));test_write(image,n*4);
}
int xadd_test_main(void)
{
 static const int offsets[]={-32768,-32767,-24,-1,0,1,24,32760,32767};
 static const unsigned long values[]={0,1,0xffffffffffffffffUL,0xfeedbeefffffffffUL,
                                     0x8000000080000000UL,0xffffffff00000001UL};
 static const unsigned long initials[]={0,0xffffffffUL,0xffffffffffffffffUL,
                                       0x112233447fffffffUL,0x7fffffffffffffffUL,0x12345678abcdef12UL};
 static union { unsigned long align; unsigned char bytes[sizeof(struct bpf_prog)+sizeof(struct bpf_insn)]; } invalid;
 struct bpf_prog *prog=(void *)invalid.bytes;
 struct jit_ctx ctx={.prog=prog};
 unsigned int w,d,s,o,v,r;unsigned long final[7];u32 *image;
 long p=test_syscall6(222,0,4096,3,0x22,-1,0);
 CHECK(!(p<0&&p>=-4095));image=(void *)p;
 check_encoders();
 /* Reject all newer atomic immediates before instruction emission. */
 for(w=0;w<2;w++)for(v=0;v<256;v++)if(v){
  prog->insnsi[0].code=BPF_STX|BPF_XADD|(w?BPF_DW:BPF_W);prog->insnsi[0].imm=v;
  ctx.idx=0;CHECK(build_insn(prog->insnsi,&ctx)==-EINVAL);CHECK(ctx.idx==0);
 }
 prog->insnsi[0].imm=-1;CHECK(build_insn(prog->insnsi,&ctx)==-EINVAL);
 /* Every mapped BPF source/destination pair, including aliasing and AX/FP,
  * three offsets and both widths; retry and normal execution separately. */
 for(w=0;w<2;w++)for(d=0;d<12;d++)for(s=0;s<12;s++)for(o=0;o<3;o++)for(r=0;r<2;r++){
  v=(d+s+o)%ARRAY_SIZE(values);
  check_one(image,w,d,s,offsets[o==0?2:o==1?4:6],values[v],initials[v],r);
 }
 /* Signed16 boundary offsets keep the final address naturally aligned even
  * when the synthetic base is unaligned. No unaligned atomic is executed. */
 for(w=0;w<2;w++)for(o=0;o<ARRAY_SIZE(offsets);o++)for(v=0;v<ARRAY_SIZE(values);v++)for(r=0;r<2;r++)
  check_one(image,w,6,1,offsets[o],values[v],initials[v],r);
 final[0]=0x5841444450415353UL;final[1]=assertions;final[2]=executions;
 final[3]=retries;final[4]=encodings;final[5]=diagnostics;final[6]=sizeof(struct bpf_prog);
 test_write(final,sizeof(final));return 0;
}
