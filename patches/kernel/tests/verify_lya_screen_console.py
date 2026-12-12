#!/usr/bin/env python3
"""Exercise the actual console C with file-backed MMIO/fixmap aliases and sanitizers."""
from pathlib import Path
import json,subprocess,hashlib,datetime,os,argparse
ROOT=Path(__file__).resolve().parents[3]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--revision',choices=['initial','hold'],default='initial')
parser.add_argument('--ack',action='store_true',help='Test the separate ACK device checkout')
args=parser.parse_args()
prefix='kernel-screen-hold' if args.revision=='hold' else 'kernel-screen-console'
SOURCE=ROOT/'work/kernel-screen-log/kernel/source/arch/arm64/kernel'
WORK=ROOT/('work/kernel-screen-hold/host-tests' if args.revision=='hold' else 'work/kernel-screen-log/host-tests')
WORK.mkdir(parents=True,exist_ok=True)
if args.ack:
 if args.revision != 'hold':
  parser.error('--ack requires --revision hold')
 prefix='kernel-ack-screen'
 SOURCE=ROOT/'work/kernel-ack-6.18/lya-kernel/arch/arm64/kernel'
 WORK=ROOT/'work/kernel-ack-6.18/screen-host-tests'
 WORK.mkdir(parents=True,exist_ok=True)
HOST=r'''
#ifndef LYA_HOST_H
#define LYA_HOST_H
#define _GNU_SOURCE
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <sys/mman.h>
#include <unistd.h>
#include <fcntl.h>
#include <stdatomic.h>
typedef uint32_t u32;
typedef uint64_t u64;
typedef unsigned long phys_addr_t;
#define __init
#define __iomem
#define PAGE_SIZE 4096UL
#define PAGE_MASK (~(PAGE_SIZE-1))
#define DIV_ROUND_UP(a,b) (((a)+(b)-1)/(b))
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
#define READ_ONCE(x) (*(volatile __typeof__(x) *)&(x))
#define DEFINE_RAW_SPINLOCK(x) int x
#define raw_spin_trylock_irqsave(p,f) ((f)=0, (*(p) ? 0 : (*(p)=1)))
#define raw_spin_lock_irqsave(p,f) do { (f)=0; if (*(p)) abort(); *(p)=1; } while(0)
#define raw_spin_unlock_irqrestore(p,f) do { (void)(f); *(p)=0; } while(0)
#define xchg(p,v) __atomic_exchange_n((p),(v),__ATOMIC_SEQ_CST)
#define dsb(x) atomic_thread_fence(memory_order_seq_cst)
#define CON_ENABLED 1
#define CON_PRINTBUFFER 2
struct console { const char *name; void (*write)(struct console *,const char *,unsigned int); int flags,index; };
static struct console *active_console;
static unsigned register_count,unregister_count;
static int memory_fd;
static unsigned char *fix_area,*logo,*rdma_regs,*refresh_regs;
static unsigned active_maps,fb_maps,max_active;
static unsigned mapped[65];
static uintptr_t fix_virt(unsigned index) { return (uintptr_t)fix_area + (64-index)*4096; }
enum { FIX_LYA_SCREEN_RDMA=1,FIX_LYA_SCREEN_REFRESH=2,FIX_LYA_SCREEN_END=3,FIX_LYA_SCREEN_BEGIN=34 };
#define __fix_to_virt(i) fix_virt(i)
static void host_map(unsigned index,unsigned long physical)
{
 if (index<1 || index>34 || physical%4096) abort();
 if (index>=3 && (physical<0x36500000UL || physical>=0x3a400000UL)) abort();
 if (mapped[index]) abort();
 void *p=mmap((void *)fix_virt(index),4096,PROT_READ|PROT_WRITE,MAP_SHARED|MAP_FIXED,memory_fd,physical);
 if (p==MAP_FAILED) abort();
 mapped[index]=1;active_maps++;if(index>=3)fb_maps++;if(active_maps>max_active)max_active=active_maps;
}
static void host_clear(unsigned index)
{
 if (!mapped[index]) abort();
 if(mmap((void *)fix_virt(index),4096,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS|MAP_FIXED,-1,0)==MAP_FAILED)abort();
 mapped[index]=0;active_maps--;
}
#define set_fixmap_io(i,p) host_map(i,p)
#define clear_fixmap(i) host_clear(i)
static u32 readl(const void *p) { return *(volatile const u32 *)p; }
static void writel(u32 v,void *p) { *(volatile u32 *)p=v; }
#define __raw_writel writel
static void register_console(struct console *c) { if(active_console)abort();active_console=c;register_count++; }
static void unregister_console(struct console *c) { if(active_console!=c)abort();active_console=NULL;unregister_count++; }
static void mock_print(const char *fmt,...)
{
 char b[1024];va_list ap;va_start(ap,fmt);int n=vsnprintf(b,sizeof(b),fmt,ap);va_end(ap);
 if(active_console && n>0)active_console->write(active_console,b,(unsigned)n);
}
#define pr_notice mock_print
#endif
'''
(WORK/'host.h').write_text(HOST)
for name in ['linux/console.h','linux/init.h','linux/io.h','linux/kernel.h','linux/spinlock.h','linux/lya_screen_console.h','asm/fixmap.h']:
 p=WORK/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('#include "host.h"\n')
TEST=r'''
#include "host.h"
#include "lya_screen_console.c"
#define CHECK(x) do { if(!(x)) { fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x);exit(1); } } while(0)
#define REG(p,o) (*(u32 *)((p)+(o)))
static void reset(u32 base)
{
 if(lya_registered)lya_screen_console_stop();
 CHECK(active_maps==0);
 memset(logo,0x5a,0x3f00000);memset(rdma_regs,0,4096);memset(refresh_regs,0,4096);
 lya_frame=0;lya_live=lya_registered=false;lya_screen_lock=0;
 register_count=unregister_count=fb_maps=max_active=0;
 REG(rdma_regs,0x1c)=0x28;REG(rdma_regs,0x60)=base;REG(rdma_regs,0x64)=360;
 REG(rdma_regs,8)=359;REG(rdma_regs,12)=3119;REG(rdma_regs,0xd4)=0xf001;
 REG(refresh_regs,0x48)=0xabc0;REG(refresh_regs,0x24)=0x52a0;
}
static int sentinel(void *p,size_t n)
{
 unsigned char *s=p;for(size_t i=0;i<n;i++)if(s[i]!=0x5a)return 0;return 1;
}
static void bounds(u32 base)
{
 size_t lo=base-0x36500000UL,hi=lo+LYA_FRAME_SIZE;
 for(size_t i=0;i<0x3f00000;i+=4){
  unsigned x=0,y=0;int allowed=0;
  if(i>=lo && i<hi){size_t px=(i-lo)/4;x=px%1440;y=px/1440;
   allowed=x>=LYA_X && x<LYA_X+LYA_RENDER_COLS*LYA_CELL_W &&
    ((y>=96 && y<240)||(y>=LYA_TOP && y<LYA_TOP+LYA_TEXT_ROWS*LYA_CELL_H));}
  if(!allowed)CHECK(*(u32 *)(logo+i)==0x5a5a5a5a);
 }
}
static void preview(const char *path,u32 base)
{
 FILE *f=fopen(path,"wb");CHECK(f);fprintf(f,"P6\n1440 3120\n255\n");u32 *frame=(u32 *)(logo+base-0x36500000UL);
 for(unsigned i=0;i<1440*3120;i++){u32 c=frame[i];unsigned char rgb[3]={c>>16,c>>8,c};CHECK(fwrite(rgb,1,3,f)==3);}fclose(f);
}
int main(int argc,char **argv)
{
 CHECK(argc==2);memory_fd=memfd_create("lya-console-test",0);CHECK(memory_fd>=0);CHECK(ftruncate(memory_fd,0x100000000UL)==0);
 fix_area=mmap(NULL,65*4096,PROT_NONE,MAP_PRIVATE|MAP_ANONYMOUS,-1,0);CHECK(fix_area!=MAP_FAILED);
 logo=mmap(NULL,0x3f00000,PROT_READ|PROT_WRITE,MAP_SHARED,memory_fd,0x36500000UL);CHECK(logo!=MAP_FAILED);
 rdma_regs=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_SHARED,memory_fd,0xe8650000UL);CHECK(rdma_regs!=MAP_FAILED);
 refresh_regs=mmap(NULL,4096,PROT_READ|PROT_WRITE,MAP_SHARED,memory_fd,0xe867d000UL);CHECK(refresh_regs!=MAP_FAILED);
 const u32 bases[]={0x36500000,0x37623800,0x3a400000-LYA_FRAME_SIZE};
 for(unsigned b=0;b<3;b++){
  reset(bases[b]);lya_screen_console_init();CHECK(lya_live && lya_registered && register_count==1);
  CHECK(active_maps==2 && max_active<=34 && fb_maps>0);
  CHECK(REG(refresh_regs,0x48)==0xabc1 && REG(refresh_regs,0x24)==0x52a1);
  unsigned m=fb_maps;lya_screen_console_init();CHECK(fb_maps==m && register_count==1);
  for(unsigned i=0;i<120;i++)mock_print("LYA BOOT %03u: initcall driver_example completed\n",i);
  mock_print("WARNING: diagnostic example, not a real failure\n");
  mock_print("Kernel panic example: show readable final log\n");
  bounds(bases[b]);CHECK(lya_text.number>120 && lya_text.row<52 && lya_text.column<=46);
  m=fb_maps;lya_screen_lock=1;mock_print("must be dropped while renderer is busy\n");lya_screen_lock=0;CHECK(fb_maps==m);
  if(b==1)preview(argv[1],bases[b]);
  lya_screen_console_stop();CHECK(!lya_live && !lya_registered && !active_maps && unregister_count==1);
  m=fb_maps;lya_screen_write(NULL,"after stop",10);lya_screen_console_stop();CHECK(fb_maps==m && unregister_count==1);
 }
 const u32 mutations[][2]={{0x1c,0},{0x1c,0x29},{0x1c,0x128},{0x1c,0x228},{0x64,359},{0x64,361},{0x64,0xffffffff},{0,1},{4,1},{8,358},{8,360},{12,3120},{0xd4,0},{0xd4,0x101},{0xd8,1},{0xd4,1},{0xd4,0xf000},{0xd4,0xf005},{0x60,0x364ffff0},{0x60,0x36500001},{0x60,0x3a400000-LYA_FRAME_SIZE+16},{0x60,0xfffffff0},{0x60,0}};
 for(unsigned i=0;i<sizeof(mutations)/sizeof(*mutations);i++){
  reset(0x37623800);REG(rdma_regs,mutations[i][0])=mutations[i][1];lya_screen_console_init();
  CHECK(!lya_live && !lya_registered && !active_maps && !fb_maps);CHECK(sentinel(logo,0x3f00000));
 }
 reset(0x37623800);lya_screen_console_init();unsigned m=fb_maps;REG(rdma_regs,0x60)=0x36500000;mock_print("changed buffer: disable safely\n");CHECK(!lya_live && fb_maps==m);lya_screen_console_stop();CHECK(!active_maps);
 reset(0x37623800);lya_screen_console_init();char exact[LYA_TEXT_COLS+1];memset(exact,'A',LYA_TEXT_COLS);exact[LYA_TEXT_COLS]='\n';unsigned n=lya_text.number;mock_print("%.*s",(int)sizeof(exact),exact);CHECK(lya_text.number==n+1);
 mock_print("partial");n=lya_text.number;mock_print(" append\r\t\001\n");CHECK(lya_text.number==n);lya_screen_console_stop();CHECK(!active_maps);
 puts("PASS: 3 valid buffers, 23 guard failures, pixel bounds, cyclic text, map cleanup, mode changes, contention and stop lifecycle");
 return 0;
}
'''
if args.revision=='hold':
 TEST=TEST.replace('lya_frame=0;lya_live=lya_registered=false;lya_screen_lock=0;',
                   'lya_frame=0;lya_live=lya_registered=lya_hold_display=false;lya_screen_lock=0;CHECK(!lya_screen_console_holds_display());')
 TEST=TEST.replace('CHECK(active_maps==2 && max_active<=34 && fb_maps>0);',
                   'CHECK(active_maps==2 && max_active<=34 && fb_maps>0);CHECK(lya_screen_console_holds_display());')
 TEST=TEST.replace('CHECK(!lya_live && !lya_registered && !active_maps && unregister_count==1);',
                   'CHECK(!lya_live && !lya_registered && !active_maps && unregister_count==1);CHECK(lya_screen_console_holds_display());')
 TEST=TEST.replace('CHECK(!lya_live && !lya_registered && !active_maps && !fb_maps);',
                   'CHECK(!lya_live && !lya_registered && !active_maps && !fb_maps);CHECK(!lya_screen_console_holds_display());')
 TEST=TEST.replace('CHECK(!lya_live && fb_maps==m);',
                   'CHECK(!lya_live && fb_maps==m);CHECK(lya_screen_console_holds_display());')
(WORK/'test.c').write_text(TEST)
command=['gcc','-O1','-g','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-unused-parameter','-fsanitize=address,undefined','-fno-omit-frame-pointer','-I'+str(WORK),'-I'+str(SOURCE),str(WORK/'test.c'),'-o',str(WORK/'test')]
subprocess.run(command,check=True)
environment=dict(os.environ)
# The execution sandbox uses ptrace; LeakSanitizer cannot inspect its threads.
# Address/UB checks stay enabled, and mapping ownership is asserted explicitly.
environment['ASAN_OPTIONS']='detect_leaks=0:abort_on_error=1'
p=subprocess.run([str(WORK/'test'),str(WORK/'preview.ppm')],capture_output=True,text=True,env=environment)
(WORK/'test.log').write_text(p.stdout+p.stderr);print(p.stdout+p.stderr,end='');p.check_returncode()
report={'status':'host_tests_passed','tested_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_sha256':hashlib.sha256((SOURCE/'lya_screen_console.c').read_bytes()).hexdigest(),'text_model_sha256':hashlib.sha256((SOURCE/'lya_screen_text.h').read_bytes()).hexdigest(),'font_sha256':hashlib.sha256((SOURCE/'lya_screen_font.h').read_bytes()).hexdigest(),'output':p.stdout.strip(),'sanitizers':['AddressSanitizer','UndefinedBehaviorSanitizer'],'preview':'work/kernel-screen-log/host-tests/preview.ppm','limitations':'Mocks validate source rendering and mapping lifetime; actual fixmap, display refresh and kernel boot still require device test.'}
report['preview']=str((WORK/'preview.ppm').relative_to(ROOT))
report['display_hold_latch_tested']=args.revision=='hold'
(ROOT/f'reports/{prefix}-host-tests.json').write_text(json.dumps(report,indent=2)+'\n')
