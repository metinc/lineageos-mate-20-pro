#!/usr/bin/env python3
"""Compile real glue PM and PHY checks with generic-PHY refcount/error models."""
from pathlib import Path
import subprocess,tempfile
ROOT=Path(__file__).resolve().parents[1]
g=(ROOT/'device/huawei/lya/ack/usb/lya-usb2-glue.c').read_text()
p=(ROOT/'device/huawei/lya/ack/usb/lya-usb2-phy.c').read_text()
struct=g[g.index('struct lya_usb2_glue {'):g.index('static bool lya_usb2_string(')]
helpers=g[g.index('static int lya_usb2_drop('):g.index('\n#if IS_ENABLED',g.index('static int lya_usb2_drop('))]
pm=g[g.index('static int lya_usb2_glue_suspend('):g.index('static const struct dev_pm_ops')]
check=p[p.index('int lya_usb2_phy_check('):p.index('EXPORT_SYMBOL_GPL(lya_usb2_phy_check);')]
CODE=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
#include <string.h>
typedef uint32_t u32;typedef uintptr_t resource_size_t;
typedef int64_t ktime_t;struct alarm {int unused;};
#define __iomem
#define BIT(x) (1U<<(x))
#define LYA_DWC3_GUCTL1 0xc11c
#define LYA_DWC3_GSNPSID 0xc120
#define LYA_DWC3_FORCE20 BIT(26)
#define PHY_MODE_USB_DEVICE 1
#define dev_info(d,...) ((void)(d))
#define dev_err(d,...) ((void)(d))
struct notifier_block {int unused;};
struct mutex {bool held;};
struct delayed_work {int unused;};
struct lya_bc12_snapshot {u32 ctrl0,ctrl1,ctrl2,status;};
enum lya_bc12_type {LYA_BC12_UNKNOWN,LYA_BC12_SDP,LYA_BC12_CDP,LYA_BC12_DCP};
static void mutex_lock(struct mutex*m) {assert(!m->held);m->held=1;}
static void mutex_unlock(struct mutex*m) {assert(m->held);m->held=0;}
struct lya_u2_io {int(*health)(void*);};
struct lya_u2_state {bool active,leased,faulted;struct lya_u2_io*io;void*ctx;};
struct lya_usb2_phy {struct lya_u2_state state;bool cold;};
struct phy {struct mutex mutex;int init_count,power_count;struct lya_usb2_phy *data;};
static int health_error,init_error,power_error,exit_error,off_error;
static unsigned int maps,reads,writes,exits,starts,accesses,cold_checks;
static bool stuck;
static u32 core[2];static struct phy phy;
static void*phy_get_drvdata(struct phy*p) {return p->data;}
static int health(void*ctx) {(void)ctx;return health_error;}
static int lya_u2_access(struct lya_u2_state*s) {accesses++;return ((struct lya_usb2_phy*)s->ctx)->cold?-EIO:0;}
static int lya_u2_cold(struct lya_u2_state*s) {cold_checks++;return ((struct lya_usb2_phy*)s->ctx)->cold?0:-EBUSY;}
''' + check + r'''
static int phy_set_mode(struct phy*p,int mode) {(void)p;assert(mode==PHY_MODE_USB_DEVICE);return 0;}
static int phy_init(struct phy*p) {
 if(init_error)return init_error;
 if(!p->init_count) {starts++;p->data->state.active=p->data->state.leased=true;p->data->cold=false;}
 p->init_count++;return 0;
}
static int phy_power_on(struct phy*p) {if(power_error)return power_error;p->power_count++;return 0;}
static int lya_usb2_phy_bc12_end(struct phy*p) {(void)p;return 0;}
static int phy_power_off(struct phy*p) {if(off_error)return off_error;assert(p->power_count>0);p->power_count--;return 0;}
static int phy_exit(struct phy*p) {
 if(exit_error)return exit_error;
 assert(p->init_count>0);
 if(!--p->init_count) {exits++;p->data->state.active=p->data->state.leased=false;p->data->cold=true;}
 return 0;
}
static void*ioremap(resource_size_t address,unsigned int size) {
 assert(address==0xff10c11c && size==8 && phy.data->state.active && phy.power_count>0);
 maps++;return core;
}
static void iounmap(void*p) {assert(p==core);}
static u32 readl(void*p) {assert(phy.data->state.active);reads++;return *(u32*)p;}
static void writel(u32 value,void*p) {assert(phy.data->state.active);writes++;if(!stuck)*(u32*)p=value;}
''' + struct + r'''
struct device {struct lya_usb2_glue *data;};
static void*dev_get_drvdata(struct device*d) {return d->data;}
''' + r'''
static unsigned int pm_revokes;
static void lya_source_pm_fault(struct lya_usb2_glue *g,int error){assert(error<0);if(g->source_managed)pm_revokes++;}
''' + helpers + pm + r'''
static struct lya_u2_io io={health};static struct lya_usb2_phy provider;
static struct lya_usb2_glue g;static struct device dev={&g};
static void reset(void) {
 health_error=init_error=power_error=exit_error=off_error=0;
 maps=reads=writes=exits=starts=accesses=cold_checks=0;stuck=false;
 core[0]=0x25;core[1]=0x5533330a;
 provider=(struct lya_usb2_phy){.state={true,true,false,&io,&provider},.cold=false};
 phy=(struct phy){.init_count=2,.power_count=2,.data=&provider};
 g=(struct lya_usb2_glue){.phy=&phy,.initialized=true,.powered=true,.system_pm=true,.core_ctrl=0xff10c11c,.core_id=core[1]};
}
static void child_stop(void) {assert(!phy_power_off(&phy) && !phy_exit(&phy));}
int main(void) {
 reset();assert(lya_usb2_glue_resume(&dev)==-EINVAL && !maps);
 child_stop();assert(!lya_usb2_glue_suspend(&dev) && g.suspended && !g.initialized && !g.powered);
 assert(!phy.init_count && !phy.power_count && exits==1 && cold_checks==1 && !maps);
 assert(!lya_usb2_glue_suspend(&dev) && exits==1);
 assert(!lya_usb2_glue_resume(&dev) && !g.suspended && !g.faulted);
 assert(phy.init_count==1 && phy.power_count==1 && starts==1 && maps==1 && accesses==1);
 assert(core[0]==(0x25|BIT(26)) && !phy.mutex.held);
 /* Full generic child references return, then another cycle balances again. */
 assert(!phy_init(&phy) && !phy_power_on(&phy));child_stop();
 assert(!lya_usb2_glue_suspend(&dev) && !lya_usb2_glue_resume(&dev) && starts==2 && exits==2);
 reset();g.system_pm=false;assert(lya_usb2_glue_suspend(&dev)==-EBUSY && !exits && !maps);
 /* Unknown remaining owner: abort cold shutdown and restore parent's votes. */
 reset();phy.init_count=phy.power_count=3;child_stop();
 assert(lya_usb2_glue_suspend(&dev)==-EBUSY && !g.suspended && !g.faulted);
 assert(phy.init_count==2 && phy.power_count==2 && !exits && maps==1);
 for(unsigned int fail=1;fail<=5;fail++) {
  reset();child_stop();assert(!lya_usb2_glue_suspend(&dev));
  if(fail==1)init_error=-EIO;
  if(fail==2)power_error=-EIO;
  if(fail==3)health_error=-EIO;
  if(fail==4)core[1]=0;
  if(fail==5)stuck=true;
  assert(lya_usb2_glue_resume(&dev)<0 && g.faulted && g.suspended);
  assert(maps==(fail>=4?1U:0U));unsigned int saved_maps=maps;
  assert(lya_usb2_glue_resume(&dev)==-EIO && maps==saved_maps);
 }
 reset();child_stop();exit_error=-EIO;
 assert(lya_usb2_glue_suspend(&dev)==-EIO && g.faulted && g.initialized && !g.powered && !maps);
 reset();child_stop();g.source_managed=true;exit_error=-EIO;pm_revokes=0;
 assert(lya_usb2_glue_suspend(&dev)==-EIO&&pm_revokes==1);
 reset();provider.state.faulted=true;assert(lya_usb2_phy_check(&phy,true)==-EIO && !accesses && !maps);
 reset();assert(lya_usb2_phy_check(&phy,false)==-EBUSY && !cold_checks);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-usb-pm-') as td:
 p=Path(td);(p/'test.c').write_text(CODE)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('ACK_USB_SYSTEM_PM_HOST_PASS')
