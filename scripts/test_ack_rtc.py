#!/usr/bin/env python3
"""Exercise actual SoC RTC callbacks with modeled MMIO and IRQ delivery."""
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'device/huawei/lya/ack/rtc/rtc-lya.c').read_text()
source = source[:source.index('static int lya_rtc_probe')]
source = re.sub(r'^#include .*\n', '', source, flags=re.M)
prefix = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
#define __iomem
#define BIT(n) (1U << (n))
#define U32_MAX UINT32_MAX
typedef uint32_t u32;
typedef int64_t time64_t;
typedef int spinlock_t;
typedef int irqreturn_t;
enum {IRQ_NONE, IRQ_HANDLED, RTC_AF=4, RTC_IRQF=8};
struct device {void *data;struct device *parent;};
struct rtc_time {time64_t seconds;};
struct rtc_wkalrm {struct rtc_time time;bool pending,enabled;};
struct rtc_device {struct device dev;};
struct rtc_class_ops {
 int (*read_time)(struct device*,struct rtc_time*);
 int (*set_time)(struct device*,struct rtc_time*);
 int (*read_alarm)(struct device*,struct rtc_wkalrm*);
 int (*set_alarm)(struct device*,struct rtc_wkalrm*);
 int (*alarm_irq_enable)(struct device*,unsigned int);
};
static void *dev_get_drvdata(struct device*d) {return d->data;}
static void rtc_time64_to_tm(time64_t seconds,struct rtc_time*t) {t->seconds=seconds;}
static time64_t rtc_tm_to_time64(struct rtc_time*t) {return t->seconds;}
#define spin_lock_irqsave(lock,flags) do {flags=0;assert(!*(lock));*(lock)=1;} while(0)
#define spin_unlock_irqrestore(lock,flags) do {(void)flags;assert(*(lock));*(lock)=0;} while(0)
static u32 regs[8];
static unsigned int writes, delivered, disabled, errors;
static bool stuck_mask,stuck_match;
static u32 readl(void *address) {
 unsigned int index=((u32*)address)-regs;assert(index<8);
 if(index==6)return regs[4]&regs[5]&1;
 return regs[index];
}
static void writel(u32 value,void*address) {
 unsigned int index=((u32*)address)-regs;assert(index<8);writes++;
 if(index==7) {regs[5]&=~value;return;}
 if((index==4 && stuck_mask) || (index==1 && stuck_match))return;
 regs[index]=value;
 if(index==2)regs[0]=value;
}
static void rtc_update_irq(struct rtc_device*r,unsigned long n,unsigned long e) {
 assert(r && n==1 && e==(RTC_AF|RTC_IRQF));delivered++;
}
static void disable_irq_nosync(int irq) {assert(irq==78);disabled++;}
#define dev_err_ratelimited(dev,...) do {(void)(dev);errors++;} while(0)
'''
suffix = r'''
static struct lya_rtc r;
static struct rtc_device rtc;
static struct device dev;
static void reset(void) {
 for(unsigned int i=0;i<8;i++)regs[i]=0;
 regs[0]=1794946285;regs[3]=1;regs[4]=0x80;
 r=(struct lya_rtc){.base=regs,.rtc=&rtc};dev=(struct device){.data=&r};
 rtc.dev.parent=&dev;writes=delivered=disabled=errors=0;
 stuck_mask=stuck_match=false;
}
int main(void) {
 struct rtc_time tm;struct rtc_wkalrm a;
 reset();assert(!lya_rtc_ops.read_time(&dev,&tm) && tm.seconds==1794946285 && !writes);
 tm.seconds=1794946290;assert(!lya_rtc_ops.set_time(&dev,&tm) && regs[0]==1794946290);
 unsigned int saved=writes;
 tm.seconds=-1;assert(lya_rtc_set_time(&dev,&tm)==-ERANGE && writes==saved);
 tm.seconds=(time64_t)U32_MAX+1;assert(lya_rtc_set_time(&dev,&tm)==-ERANGE && writes==saved);
 a=(struct rtc_wkalrm){.time.seconds=-1,.enabled=true};
 assert(lya_rtc_set_alarm(&dev,&a)==-ERANGE && writes==saved);
 a.time.seconds=(time64_t)U32_MAX+1;
 assert(lya_rtc_set_alarm(&dev,&a)==-ERANGE && writes==saved);
 reset();regs[5]=1;
 a=(struct rtc_wkalrm){.time.seconds=1794946290,.enabled=true};
 assert(!lya_rtc_ops.set_alarm(&dev,&a));
 assert(regs[1]==1794946290 && regs[4]==0x81 && !regs[5]);
 a=(struct rtc_wkalrm){0};assert(!lya_rtc_read_alarm(&dev,&a));
 assert(a.enabled && !a.pending && a.time.seconds==1794946290);
 saved=writes;assert(lya_rtc_interrupt(78,&r)==IRQ_NONE && writes==saved && !delivered);
 regs[5]=1;assert(!lya_rtc_read_alarm(&dev,&a) && a.pending);
 assert(lya_rtc_interrupt(78,&r)==IRQ_HANDLED && delivered==1);
 assert(regs[4]==0x80 && !regs[5] && !r.lock && !r.faulted);
 assert(lya_rtc_interrupt(78,&r)==IRQ_NONE && delivered==1);
 /* Cancel/reprogram pending alarms without retaining a stale interrupt. */
 regs[5]=1;assert(!lya_rtc_irq_enable(&dev,0) && !regs[5]);
 a.enabled=false;a.time.seconds=1794946300;
 assert(!lya_rtc_set_alarm(&dev,&a) && regs[4]==0x80 && regs[1]==1794946300);
 assert(!lya_rtc_irq_enable(&dev,1) && regs[4]==0x81);
 lya_rtc_stop(&r);assert(regs[4]==0x80 && !regs[5]);
 /* Readback failures must not arm an unconfirmed match. */
 reset();stuck_match=true;a.enabled=true;
 assert(lya_rtc_set_alarm(&dev,&a)==-EIO && regs[4]==0x80);
 reset();stuck_mask=true;assert(lya_rtc_irq_enable(&dev,1)==-EIO);
 /* A failed interrupt-mask write cannot leave an interrupt storm or allow
  * userspace to rearm the disabled line silently. */
 reset();regs[4]=0x81;regs[5]=1;stuck_mask=true;
 assert(lya_rtc_interrupt(78,&r)==IRQ_HANDLED);
 assert(r.faulted && disabled==1 && errors==1 && !regs[5]);
 saved=writes;
 assert(lya_rtc_irq_enable(&dev,1)==-EIO && writes==saved);
 assert(lya_rtc_set_alarm(&dev,&a)==-EIO && writes==saved);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-rtc-') as td:
    path = Path(td)
    (path / 'test.c').write_text(prefix + source + suffix)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('ACK_RTC_CALLBACKS_HOST_PASS')
