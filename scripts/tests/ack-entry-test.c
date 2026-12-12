/* Execute the production pre-MMU renderer in qemu-aarch64 with mock MMIO. */
typedef unsigned int u32;
typedef unsigned long u64;
typedef unsigned char u8;
#include "lya_screen_font.h"
extern int check_entry(unsigned row, const char *text);
#define LOGO 0x36500000UL
#define LOGO_SIZE 0x3f00000UL
#define FRAME_SIZE (1440UL * 3120 * 4)
#define DSS 0xe8600000UL
#define RDMA (DSS + 0x50000)
#define LDI (DSS + 0x7d000)
#define REG(a) (*(volatile u32 *)(a))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)
static long syscall6(long n, long a, long b, long c, long d, long e, long f)
{
 register long x8 __asm__("x8") = n;
 register long x0 __asm__("x0") = a;
 register long x1 __asm__("x1") = b;
 register long x2 __asm__("x2") = c;
 register long x3 __asm__("x3") = d;
 register long x4 __asm__("x4") = e;
 register long x5 __asm__("x5") = f;
 __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2),
                  "r"(x3), "r"(x4), "r"(x5) : "memory");
 return x0;
}
static int map(u64 addr, u64 size) {
 return (u64)syscall6(222, addr, size, 3, 0x32, -1, 0) == addr;
}
static void fill(u64 addr, u64 size, u8 val) {
 for (u64 i = 0; i < size; ++i) ((volatile u8 *)addr)[i] = val;
}
static void setup(u32 base) {
 fill(DSS, 0xc0000, 0);
 REG(RDMA+0x1c)=0x28; REG(RDMA+0x60)=base; REG(RDMA+0x64)=360;
 REG(RDMA+8)=359; REG(RDMA+12)=3119; REG(RDMA+0xd4)=0xf001;
 REG(LDI+0x24)=0x52a0; REG(LDI+0x48)=0xabc0;
}
static int pixels(u32 base, int row, const char *text) {
 unsigned len=0; while (text[len] && len<48) ++len;
 for (u64 off=0; off<LOGO_SIZE; off+=4) {
  u32 expected=0x5a5a5a5a;
  if (LOGO+off>=base && LOGO+off<base+FRAME_SIZE && row>=0) {
   u64 p=(LOGO+off-base)/4, x=p%1440, y=p/1440;
   if (x>=96 && x<96+48*24 && y>=96+row*64UL && y<144+row*64UL) {
    unsigned col=(x-96)/24, c=col<len ? (u8)text[col] : ' ';
    if(c<32 || c>127)c='?';
    unsigned on=lya_screen_font[c-32][(y-96-row*64)/3] & (128 >> ((x-96)%24/3));
    expected=on ? 0xffffffff : 0xff000000;
   }
  }
  if(REG(LOGO+off)!=expected) return 0;
 }
 return 1;
}
int test_main(void) {
 CHECK(map(LOGO,LOGO_SIZE)); CHECK(map(DSS,0xc0000));
 const char *messages[]={"ACK 01: KERNEL ENTRY","ACK 02: MMU STATE READ",
  "ACK 03: IDMAP TABLE READY","ACK 04: EXCEPTION LEVEL READY",
  "ACK 05: CPU READY - ENABLE MMU NEXT",
  "ACK 06: MMU FUNCTION ENTERED", "ACK 07: GRANULE REGISTER READ",
  "ACK 08: 4K GRANULE ACCEPTED", "ACK 09: TTBR0 WRITTEN",
  "ACK 10: TTBR1 OK - SCTLR NEXT", "ACK 11: MMU ENABLED",
  "ACK 12: PI MAP DONE - VIRTUAL ENTRY NEXT",
  "012345678901234567890123456789012345678901234567890123456789", "\001\377?", "FAULT VBAR   =0123456789abcdef"};
 for(unsigned n=0;n<15;++n) {
  u32 base=n%3==0 ? LOGO : n%3==1 ? LOGO+16 : LOGO+LOGO_SIZE-FRAME_SIZE;
  unsigned row=n==14 ? 46 : n%12;
  setup(base); fill(LOGO,LOGO_SIZE,0x5a);
  CHECK(check_entry(row,messages[n])==0);
  CHECK(pixels(base,row,messages[n]));
  CHECK(REG(LDI+0x24)==0x52a1 && REG(LDI+0x48)==0xabc1);
 }
 const u32 invalid[][2]={{0x1c,0},{0x1c,0x29},{0x64,0},{0x64,361},
  {0,1},{4,1},{8,358},{8,360},{12,3118},{12,3120},{0xd4,0},{0xd4,0xf003},
  {0xd8,1},{0x60,0},{0x60,LOGO-16},{0x60,LOGO+1},
  {0x60,LOGO+LOGO_SIZE-FRAME_SIZE+16},{0x60,0xfffffff0}};
 for(unsigned n=0;n<sizeof(invalid)/sizeof(invalid[0]);++n) {
  setup(LOGO);fill(LOGO,LOGO_SIZE,0x5a);REG(RDMA+invalid[n][0])=invalid[n][1];
  CHECK(check_entry(0,messages[0])==0);CHECK(pixels(LOGO,-1,""));
  CHECK(REG(LDI+0x24)==0x52a0 && REG(LDI+0x48)==0xabc0);
 }
 setup(LOGO);fill(LOGO,LOGO_SIZE,0x5a);
 CHECK(check_entry(47,messages[0])==0);CHECK(pixels(LOGO,-1,""));
 CHECK(check_entry(0xffffffff,messages[0])==0);CHECK(pixels(LOGO,-1,""));
 const char result[]="PASS: 35 cases; all logo pixels, guards, clipping and preserved registers/NZCV\n";
 syscall6(64,1,(long)result,sizeof(result)-1,0,0,0);
 return 0;
}
