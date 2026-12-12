#!/usr/bin/env python3
"""Test production IRQ gate against mocked W1C registers and IRQ masking."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/display/lya-dss-irq.c').read_text()
start=src.index('static int lya_dss_irq_gate_start(')
end=src.index('\nstatic void lya_dss_irq_put(',start)
code=r'''
#include <assert.h>
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
typedef uint32_t u32;
#define LYA_DSS_GLOBAL_STATUS 0x224
#define LYA_DSS_GLOBAL_MASK 0x228
#define LYA_DSS_GLOBAL_LDI (1U<<16)
#define LYA_DSS_LDI_STATUS 0x248
#define LYA_DSS_LDI_MASK 0x24c
#define LYA_DSS_IRQ_EVENTS ((1U<<1)|(1U<<7)|(1U<<8)|(1U<<12))
#define LYA_DSS_IRQ_UNDERFLOW (1U<<2)
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,y) ((x)=(y))
#define EXPORT_SYMBOL_GPL(x)
struct task_struct {int id;};
struct mutex {int locked;};
struct lya_dss_irq {unsigned char *global,*ldi;int irq;struct mutex gate_lock;struct task_struct *gate_owner;bool stopping,bus_unavailable,observe_underflow,underflow_seen;};
static u32 lya_dss_irq_sources(struct lya_dss_irq *d) {return LYA_DSS_IRQ_EVENTS | (d->observe_underflow && !d->underflow_seen ? LYA_DSS_IRQ_UNDERFLOW : 0);}
static struct task_struct first={1},second={2};static struct task_struct *current=&first;
static int interrupt_context,disabled,enabled,writes,reads;
static int in_interrupt(void) {return interrupt_context;}
static bool mutex_trylock(struct mutex *m) {if(m->locked)return false;m->locked=1;return true;}
static void mutex_unlock(struct mutex *m) {assert(m->locked);m->locked=0;}
static void disable_irq(int irq) {assert(irq==7);disabled++;}
static void enable_irq(int irq) {assert(irq==7);enabled++;}
static unsigned char *global_base,*ldi_base;
static u32 readl(void *p) {reads++;return *(u32 *)p;}
static void writel(u32 value,void *p) {
 if(p==global_base+LYA_DSS_GLOBAL_STATUS || p==ldi_base+LYA_DSS_LDI_STATUS) *(u32 *)p &= ~value;
 else *(u32 *)p=value;
 writes++;
}
int lya_dss_irq_gate_clear(struct lya_dss_irq *d);
''' + src[start:end] + r'''
int main(void) {
 u32 g[256]={0},l[256]={0};global_base=(unsigned char *)g;ldi_base=(unsigned char *)l;
 struct lya_dss_irq d={.global=global_base,.ldi=ldi_base,.irq=7};
 g[LYA_DSS_GLOBAL_STATUS/4]=LYA_DSS_GLOBAL_LDI|4;
 l[LYA_DSS_LDI_STATUS/4]=LYA_DSS_IRQ_EVENTS|8;
 assert(lya_dss_irq_gate_clear(&d)==-EPERM && lya_dss_irq_gate_end(&d)==-EPERM);
 interrupt_context=1;assert(lya_dss_irq_gate_begin(&d)==-EINVAL && !disabled);interrupt_context=0;
 assert(!lya_dss_irq_gate_begin(&d));assert(disabled==1 && d.gate_owner==&first && d.gate_lock.locked);
 assert(g[LYA_DSS_GLOBAL_STATUS/4]==4 && l[LYA_DSS_LDI_STATUS/4]==8);
 interrupt_context=1;assert(lya_dss_irq_gate_clear(&d)==-EPERM && lya_dss_irq_gate_end(&d)==-EPERM);interrupt_context=0;
 assert(g[LYA_DSS_GLOBAL_MASK/4]==~0U && l[LYA_DSS_LDI_MASK/4]==~0U);
 assert(lya_dss_irq_gate_begin(&d)==-EBUSY);
 current=&second;assert(lya_dss_irq_gate_clear(&d)==-EPERM && lya_dss_irq_gate_end(&d)==-EPERM);current=&first;
 g[LYA_DSS_GLOBAL_STATUS/4] |= LYA_DSS_GLOBAL_LDI;l[LYA_DSS_LDI_STATUS/4] |= LYA_DSS_IRQ_EVENTS;
 assert(!lya_dss_irq_gate_clear(&d));assert(g[LYA_DSS_GLOBAL_STATUS/4]==4 && l[LYA_DSS_LDI_STATUS/4]==8);
 assert(!lya_dss_irq_gate_end(&d));assert(enabled==1 && !d.gate_owner && !d.gate_lock.locked);
 assert(g[LYA_DSS_GLOBAL_MASK/4]==~(u32)LYA_DSS_GLOBAL_LDI && l[LYA_DSS_LDI_MASK/4]==~(u32)LYA_DSS_IRQ_EVENTS);
 d.stopping=true;assert(lya_dss_irq_gate_begin(&d)==-ENODEV && !d.gate_lock.locked && disabled==1);
 assert(writes==8 && reads>=5);
 d.stopping=false;d.observe_underflow=true;
 u32 pending=0;
 assert(lya_dss_irq_gate_observe(&d,0)==-EINVAL);
 assert(lya_dss_irq_gate_pending(&d,&pending)==-EPERM);
 l[LYA_DSS_LDI_STATUS/4] |= LYA_DSS_IRQ_EVENTS;
 assert(!lya_dss_irq_gate_observe(&d,&pending));
 assert((pending & LYA_DSS_IRQ_EVENTS)==LYA_DSS_IRQ_EVENTS);
 assert(!(l[LYA_DSS_LDI_STATUS/4] & LYA_DSS_IRQ_EVENTS));
 l[LYA_DSS_LDI_STATUS/4] |= 0x80;
 current=&second;assert(lya_dss_irq_gate_pending(&d,&pending)==-EPERM);current=&first;
 assert(!lya_dss_irq_gate_pending(&d,&pending) && (pending & 0x80));
 assert(l[LYA_DSS_LDI_STATUS/4] & 0x80);
 assert(!lya_dss_irq_gate_clear(&d));assert(!lya_dss_irq_gate_end(&d));
 l[LYA_DSS_LDI_STATUS/4] |= LYA_DSS_IRQ_UNDERFLOW;
 assert(!lya_dss_irq_gate_begin(&d));
 assert(l[LYA_DSS_LDI_STATUS/4] & LYA_DSS_IRQ_UNDERFLOW);
 assert(!lya_dss_irq_gate_end(&d));
 assert(!(l[LYA_DSS_LDI_MASK/4] & LYA_DSS_IRQ_UNDERFLOW));
 d.underflow_seen=true;
 assert(!lya_dss_irq_gate_begin(&d));assert(!lya_dss_irq_gate_end(&d));
 assert(l[LYA_DSS_LDI_MASK/4] & LYA_DSS_IRQ_UNDERFLOW);
 assert(!lya_dss_irq_gate_begin(&d));
 int prior_writes=writes,prior_reads=reads,prior_enabled=enabled;
 current=&second;assert(lya_dss_irq_gate_abort(&d)==-EPERM);current=&first;
 assert(!lya_dss_irq_gate_abort(&d));
 assert(d.bus_unavailable && d.stopping && !d.gate_owner && !d.gate_lock.locked);
 assert(writes==prior_writes && reads==prior_reads && enabled==prior_enabled);
 assert(lya_dss_irq_gate_begin(&d)==-ENODEV);
 assert(lya_dss_irq_gate_end(&d)==-EPERM);
}
'''
with tempfile.TemporaryDirectory(prefix='lya-irq-gate-') as tmp:
 p=Path(tmp);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('DSS IRQ gate: owner, mask/clear/rearm, W1C isolation and teardown guard passed')
