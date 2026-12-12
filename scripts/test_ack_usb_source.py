#!/usr/bin/env python3
"""Execute the real USB source lifecycle with controller/contract fault models."""
import hashlib
import json
from pathlib import Path
import subprocess
from import_lya_battery_lookup import function

ROOT=Path(__file__).resolve().parents[1]
USB=ROOT/'device/huawei/lya/ack/usb'
WORK=ROOT/'work/ack-usb-source-host'
PRE=r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;typedef uintptr_t resource_size_t;
typedef int64_t ktime_t;typedef long ssize_t;
struct alarm {ktime_t expires;bool armed;};
struct device_attribute {int unused;};
struct mutex {bool held;};
struct notifier_block {int unused;};
struct wakeup_source {bool held;};
static void __pm_stay_awake(struct wakeup_source*w){assert(w);w->held=true;}
static void __pm_relax(struct wakeup_source*w){assert(w);w->held=false;}
struct lya_pmic_vbus {unsigned epoch;};
#define LYA_PMIC_VBUS_RISE 1
#define LYA_PMIC_VBUS_FALL 2
#define NOTIFY_DONE 0
#define NOTIFY_OK 1
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
static unsigned int lya_pmic_vbus_epoch(struct lya_pmic_vbus *v){return v->epoch;}

struct device {void *of_node;};struct phy {int unused;};
struct power_supply {int unused;};struct work_struct {int unused;};
struct delayed_work {struct work_struct work;};
enum power_supply_usb_type {POWER_SUPPLY_USB_TYPE_UNKNOWN,POWER_SUPPLY_USB_TYPE_SDP,POWER_SUPPLY_USB_TYPE_DCP,POWER_SUPPLY_USB_TYPE_CDP};
#define POWER_SUPPLY_PROP_USB_TYPE 1
union power_supply_propval {int intval;};
static void mutex_lock(struct mutex*m){assert(!m->held);m->held=true;}
static void mutex_unlock(struct mutex*m){assert(m->held);m->held=false;}
#define container_of(p,t,m) ((t*)((char*)(p)-offsetof(t,m)))
#define to_delayed_work(p) container_of(p,struct delayed_work,work)
#define dev_info(d,...) ((void)(d))
#define dev_err(d,...) ((void)(d))
#define msecs_to_jiffies(ms) (ms)
'''
MODEL=r'''
static struct lya_usb2_glue g;
static struct device dev;static struct phy phy;static struct power_supply usb;
static bool present,held,child;
static int lease,kind,fail,begin_result;
static bool fcp_tried_voltage, fcp_eligible;
static int fcp_result,fcp_restore;
static unsigned fcp_probes;
static unsigned calls,begins,ends,populates,removes,queued,modified,cancelled,last_delay;
static void *system_freezable_wq=(void*)1;
static struct lya_pmic_vbus events;
static struct wakeup_source recovery_wake;
static ktime_t boot_now;
static bool rtc_available;
static unsigned cancelled_async;
static void *dev_get_drvdata(struct device*d){assert(d==&dev);return &g;}
static bool sysfs_streq(const char *s,const char *expected){size_t n=strlen(expected);return !strncmp(s,expected,n)&&(s[n]=='\0'||(s[n]=='\n'&&!s[n+1]));}
static void *alarmtimer_get_rtcdev(void){return rtc_available?(void*)1:NULL;}
static ktime_t ktime_get_boottime(void){return boot_now;}
static ktime_t ktime_add_ms(ktime_t t,unsigned ms){return t+(ktime_t)ms*1000000;}
static bool ktime_before(ktime_t a,ktime_t b){return a<b;}
static void alarm_start(struct alarm*a,ktime_t t){assert(a==&g.source_retry_alarm);a->expires=t;a->armed=true;}
static int alarm_cancel(struct alarm*a){assert(a==&g.source_retry_alarm);a->armed=false;return 0;}
static bool cancel_delayed_work(struct delayed_work*w){assert(w==&g.source_work&&g.source_lock.held);cancelled_async++;return true;}

static bool unsubscribed,sleep_capable,full_pending;
static unsigned sleep_requests;
static int inject_edge;
int lya_battery_source_set(struct power_supply*p,unsigned type,unsigned epoch) {
 assert(p==&usb&&g.source_lock.held);calls++;
 if((type==POWER_SUPPLY_USB_TYPE_UNKNOWN && fail==1) || (type!=POWER_SUPPLY_USB_TYPE_UNKNOWN && fail==2))return -EIO;
 if(type!=POWER_SUPPLY_USB_TYPE_UNKNOWN && fail==10)return -EAGAIN;
 if(type!=POWER_SUPPLY_USB_TYPE_UNKNOWN && epoch!=events.epoch)return -ENOLINK;
 if(type==POWER_SUPPLY_USB_TYPE_DCP)assert(held&&!child&&present);
 lease=type;return 0;
}
bool lya_battery_source_fcp_ready(struct power_supply *p, unsigned epoch)
{
    assert(p == &usb && g.source_lock.held && held && !child);
    return fcp_eligible && epoch == events.epoch;
}
int lya_battery_source_fcp_probe(struct power_supply *p, unsigned epoch, enum lya_fcp_mode mode,
                                struct lya_fcp_capabilities *caps, int *restore)
{
    assert(p == &usb && g.source_lock.held && !held && !child && present);
    assert(epoch == events.epoch && lease == POWER_SUPPLY_USB_TYPE_UNKNOWN);
    fcp_probes++;
    fcp_tried_voltage = mode == LYA_FCP_VOLTAGE_TRIAL;
    if (mode == LYA_FCP_CHARGE && !fcp_result && !fcp_restore)
        lease = POWER_SUPPLY_USB_TYPE_DCP;
    *restore = fcp_restore;
    *caps = (struct lya_fcp_capabilities){.voltage_mv = {5000, 9000}, .fcp_max_power_mw = 18000};
    return fcp_result;
}
int lya_battery_source_sleep(struct power_supply*p,unsigned epoch) {
 assert(p==&usb&&g.source_lock.held&&held&&!child&&lease==POWER_SUPPLY_USB_TYPE_DCP);
 sleep_requests++;return sleep_capable&&epoch==events.epoch?0:-EOPNOTSUPP;
}
bool lya_battery_source_full_recheck(struct power_supply*p,unsigned epoch) {
 assert(p==&usb&&g.source_lock.held);
 return full_pending&&lease==POWER_SUPPLY_USB_TYPE_DCP&&epoch==events.epoch;
}
static void lya_pmic_vbus_unsubscribe(struct lya_pmic_vbus*v,struct notifier_block*n) {
 assert(v==&events&&n==&g.source_notifier&&!g.source_irq_armed&&g.source_stopping);unsubscribed=true;
}
static int power_supply_get_property(struct power_supply*p,int prop,union power_supply_propval*v) {
 assert(p==&usb&&prop==POWER_SUPPLY_PROP_USB_TYPE);calls++;if(fail==3)return -EIO;
 v->intval=g.source_seen_epoch==events.epoch?lease:POWER_SUPPLY_USB_TYPE_UNKNOWN;return 0;
}
int lya_battery_vbus_read(struct lya_coul_observer*c,bool*v) {assert((void*)c==&g);calls++;if(fail==4)return -EIO;*v=present;return 0;}
int lya_usb2_phy_bc12_begin(struct phy*p,const struct lya_bc12_vbus*v,enum lya_bc12_type*t) {
 assert(p==&phy&&!child&&!held&&g.source_lock.held&&
        (lease==POWER_SUPPLY_USB_TYPE_UNKNOWN||
         (full_pending&&lease==POWER_SUPPLY_USB_TYPE_DCP&&events.epoch==0)));
 bool online;int ret=v->read(v->ctx,&online);if(ret)return ret;assert(online);calls++;begins++;
 if(inject_edge==1){events.epoch++;return v->read(v->ctx,&online);}
 *t=LYA_BC12_UNKNOWN;if(begin_result)return begin_result;
 *t=kind;held=kind==LYA_BC12_DCP;if(inject_edge==2)events.epoch++;return 0;
}
int lya_usb2_phy_bc12_check(struct phy*p,const struct lya_bc12_vbus*v,struct lya_bc12_snapshot*s) {
 assert(p==&phy&&!child&&held&&g.source_lock.held);calls++;
 if(fail==9)return -EIO;
 if(inject_edge==3)events.epoch++;
 bool online;int ret=v->read(v->ctx,&online);if(ret||!online)return ret?ret:-ENOLINK;
 *s=(struct lya_bc12_snapshot){.ctrl1=1,.ctrl2=24,.status=256};return 0;
}
int lya_usb2_phy_bc12_end(struct phy*p) {
 assert(p==&phy&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!child);calls++;ends++;
 if(fail==5)return -EIO;held=false;return 0;
}
int lya_usb2_phy_check(struct phy*p,bool active) {assert(p==&phy&&active);calls++;return fail==6?-EIO:0;}
static int lya_source_controller_stopped(struct lya_usb2_glue*p) {
 assert(p==&g&&!child);calls++;if(fail==8)return -EBUSY;g.source_needs_halt=false;return 0;
}
static int of_platform_populate(void*n,void*a,void*b,struct device*d) {
 assert(n==dev.of_node&&!a&&!b&&d==&dev&&!held&&!child);
 assert(lease==POWER_SUPPLY_USB_TYPE_SDP||lease==POWER_SUPPLY_USB_TYPE_CDP);
 calls++;populates++;child=true;return fail==7?-EIO:0;
}
static void of_platform_depopulate(struct device*d) {
 assert(d==&dev&&child&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN);calls++;removes++;child=false;
}
static bool queue_delayed_work(void*q,struct delayed_work*w,unsigned delay) {
 assert(q==system_freezable_wq&&w==&g.source_work);queued++;last_delay=delay;return true;
}
static bool mod_delayed_work(void*q,struct delayed_work*w,unsigned delay) {
 assert(q==system_freezable_wq&&w==&g.source_work&&!delay);modified++;return true;
}
static bool cancel_delayed_work_sync(struct delayed_work*w) {assert(w==&g.source_work&&!g.source_lock.held);cancelled++;return true;}
static void reset(int k) {
 g=(struct lya_usb2_glue){.phy=&phy,.dev=&dev,.source_usb=&usb,.source_wake=&recovery_wake,.source_coul=(void*)&g,.source_managed=true,.source_recheck=true,.vbus_events=&events,.source_irq_armed=true};
 recovery_wake.held=false;rtc_available=false;boot_now=1000000000;cancelled_async=0;events.epoch=0;unsubscribed=false;inject_edge=0;sleep_capable=false;full_pending=false;sleep_requests=0;
 present=true;held=child=false;lease=POWER_SUPPLY_USB_TYPE_UNKNOWN;kind=k;fail=begin_result=0;
 lya_fcp_probe=false;lya_fcp_voltage_trial=false;lya_fcp_charge=false;fcp_tried_voltage=false;
 lya_scp_auth_probe=false;lya_scp_isolation_probe=false;lya_scp_lvc_probe=false;
 fcp_probes=0;fcp_result=fcp_restore=0;fcp_eligible=true;
 calls=begins=ends=populates=removes=queued=modified=cancelled=last_delay=0;
}
static int step(void){mutex_lock(&g.source_lock);int ret=lya_source_step(&g);mutex_unlock(&g.source_lock);return ret;}
'''
MAIN=r'''
int main(void) {
 unsigned cases=0;
 const bool fcp_default=lya_fcp_charge;
 assert(fcp_default);
 for(int k=LYA_BC12_SDP;k<=LYA_BC12_DCP;k++) {
  reset(k);assert(!step()&&g.source_kind==k&&g.source_generation==1);
  assert(child==(k!=LYA_BC12_DCP)&&held==(k==LYA_BC12_DCP));cases++;
  assert(!step()&&begins==1&&g.source_generation==1);cases++;
  present=false;assert(!step()&&!child&&!held&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&g.source_kind==LYA_BC12_UNKNOWN);cases++;
  present=true;kind=LYA_BC12_DCP;assert(!step()&&held&&!child&&lease==POWER_SUPPLY_USB_TYPE_DCP&&g.source_generation==2);cases++;
  /* Battery observed a physical edge that the source's own sampling missed. */
  lease=POWER_SUPPLY_USB_TYPE_UNKNOWN;kind=LYA_BC12_SDP;
  assert(!step()&&!held&&child&&begins==3&&g.source_generation==3);cases++;
  assert(!lya_source_prepare(&g)&&g.source_pm&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&child&&cancelled==1);cases++;
  unsigned saved=calls;lya_source_poll(&g.source_work.work);assert(calls==saved&&!queued);cases++;
  lya_source_complete(&g);assert(!g.source_pm&&modified==1);cases++;
  lya_source_poll(&g.source_work.work);assert(child&&g.source_generation==4&&last_delay==1000&&!g.source_error);cases++;
  assert(!lya_source_stop(&g)&&g.source_stopping&&!child&&!held&&cancelled==2);cases++;
  saved=calls;lya_source_poll(&g.source_work.work);lya_source_complete(&g);
  assert(calls==saved&&modified==1);cases++;
 }
 for(int f=1;f<=8;f++) {
  reset(LYA_BC12_SDP);
  if(f==3||f==6)assert(!step());
  fail=f;
  lya_source_poll(&g.source_work.work);
  assert(g.source_error==(f==8?-EBUSY:-EIO)&&!queued);
  if(f!=1)assert(lease==POWER_SUPPLY_USB_TYPE_UNKNOWN);
  unsigned saved=calls;lya_source_poll(&g.source_work.work);assert(calls==saved);cases++;
 }
 for(int err=0;err<2;err++) {
  reset(LYA_BC12_SDP);begin_result=err?-ETIMEDOUT:-ENOLINK;
  lya_source_poll(&g.source_work.work);
  assert(!g.source_error&&!child&&!held&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&queued==1&&last_delay==(err?5000U:1000U)&&recovery_wake.held);cases++;
 }
 reset(LYA_BC12_DCP);assert(!step());fail=1;
 assert(lya_source_prepare(&g)==-EIO&&g.source_error==-EIO);cases++;
 lya_source_complete(&g);assert(!modified);cases++;
 reset(LYA_BC12_SDP);present=false;assert(!step()&&!begins&&!child);cases++;
 reset(44);lya_source_poll(&g.source_work.work);assert(g.source_error==-EINVAL&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!child);cases++;
 reset(LYA_BC12_DCP);assert(!step());events.epoch+=2;kind=LYA_BC12_SDP;
 assert(!step()&&child&&!held&&g.source_seen_epoch==2&&g.source_generation==2);cases++;
 for(int edge=1;edge<=3;edge++){
  reset(LYA_BC12_DCP);inject_edge=edge;lya_source_poll(&g.source_work.work);
  assert(!g.source_error&&!child&&!held&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&queued==1);cases++;
 }
 reset(LYA_BC12_SDP);unsigned saved=calls;
 assert(lya_source_vbus_event(&g.source_notifier,LYA_PMIC_VBUS_RISE,&events)==NOTIFY_OK);
 assert(modified==1&&calls==saved&&recovery_wake.held);cases++;
 g.source_irq_armed=false;lya_source_vbus_event(&g.source_notifier,LYA_PMIC_VBUS_FALL,&events);
 assert(modified==1&&calls==saved);cases++;
 assert(lya_source_vbus_event(&g.source_notifier,99,&events)==NOTIFY_DONE);cases++;
 assert(!lya_source_stop(&g)&&unsubscribed);lya_source_vbus_event(&g.source_notifier,LYA_PMIC_VBUS_RISE,&events);
 assert(modified==1&&calls>saved);cases++;
 reset(LYA_BC12_DCP);assert(!step()&&!lya_source_prepare(&g));events.epoch+=2;kind=LYA_BC12_SDP;
 lya_source_complete(&g);lya_source_poll(&g.source_work.work);
 assert(child&&!held&&g.source_seen_epoch==2&&g.source_generation==2);cases++;

 reset(LYA_BC12_DCP);assert(!step()&&g.source_bias_valid&&g.source_bias_sequence==1);cases++;
 assert(!step()&&g.source_bias_valid&&g.source_bias_sequence==2&&g.source_bias.ctrl2==24);cases++;
 fail=9;lya_source_poll(&g.source_work.work);
 assert(g.source_error==-EIO&&!g.source_bias_valid&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!held&&!child&&!queued);cases++;
 reset(LYA_BC12_DCP);fail=9;lya_source_poll(&g.source_work.work);
 assert(g.source_error==-EIO&&!g.source_bias_valid&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!held&&!child&&!queued);cases++;

 reset(LYA_BC12_SDP);lya_fcp_charge=fcp_default;
 assert(!step()&&child&&!held&&!fcp_probes);cases++;
 reset(LYA_BC12_DCP);lya_fcp_probe=true;
 assert(!step()&&held&&!child&&fcp_probes==1&&begins==2&&g.source_bias_valid&&!fcp_tried_voltage);cases++;
 assert(!step()&&fcp_probes==1&&begins==2);cases++;
 events.epoch+=2;fcp_result=-ENXIO;
 assert(!step()&&held&&fcp_probes==2&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 reset(LYA_BC12_DCP);lya_fcp_probe=true;fcp_restore=-EAGAIN;
 lya_source_poll(&g.source_work.work);
 assert(g.source_error==-EIO&&fcp_probes==1&&!held&&!child&&!queued);cases++;
 reset(LYA_BC12_DCP);lya_fcp_voltage_trial=true;
 assert(!step()&&held&&fcp_probes==1&&fcp_tried_voltage&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 reset(LYA_BC12_DCP);lya_fcp_charge=fcp_default;
 assert(!step()&&g.source_fcp&&!held&&!child&&fcp_probes==1&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 assert(!step()&&g.source_fcp&&!held&&fcp_probes==1&&begins==1);cases++;
 lya_fcp_charge=false;
 assert(!step()&&!g.source_fcp&&held&&fcp_probes==1&&begins==2&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 reset(LYA_BC12_DCP);lya_fcp_charge=fcp_default;fcp_result=-ENXIO;
 assert(!step()&&!g.source_fcp&&held&&!child&&fcp_probes==1&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 assert(!step()&&fcp_probes==1&&begins==2);cases++;
 reset(LYA_BC12_DCP);lya_fcp_charge=fcp_default;fcp_eligible=false;
 assert(!step()&&held&&!child&&!g.source_fcp_probed&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 assert(!step()&&begins==1&&!fcp_probes&&held&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 fcp_eligible=true;
 assert(!step()&&g.source_fcp&&g.source_fcp_probed&&fcp_probes==1&&!held&&!child&&begins==2);cases++;
 /* Leaving FCP after a real attempt keeps this attachment on 5 V. */
 lease=POWER_SUPPLY_USB_TYPE_UNKNOWN;
 assert(!step()&&!g.source_fcp&&held&&fcp_probes==1&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 assert(!step()&&begins==3&&fcp_probes==1&&held);cases++;
 reset(LYA_BC12_DCP);lya_fcp_charge=true;
 assert(!step()&&g.source_fcp);
 assert(!lya_source_prepare(&g)&&!sleep_requests&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN);cases++;

 /* Allow another adapter test only after returning the same DCP source to 5 V. */
 reset(LYA_BC12_DCP);lya_fcp_charge=fcp_default;
 assert(!step()&&g.source_fcp&&g.source_fcp_probed);
 lya_scp_isolation_probe=true;
 assert(source_rescan_store(&dev,NULL,"renegotiate",11)==11&&!g.source_fcp&&
        !g.source_fcp_probed&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&modified==1);cases++;
 assert(!step()&&held&&!g.source_fcp&&fcp_probes==2&&
        !lya_scp_isolation_probe&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 assert(!step()&&fcp_probes==2);cases++;
 lya_scp_lvc_probe=true;
 assert(source_rescan_store(&dev,NULL,"renegotiate",11)==11);
 assert(!step()&&held&&!g.source_fcp&&fcp_probes==3&&
        !lya_scp_lvc_probe&&lease==POWER_SUPPLY_USB_TYPE_DCP);cases++;
 assert(source_rescan_store(&dev,NULL,"renegotiate",11)==11);
 assert(!step()&&g.source_fcp&&fcp_probes==4);cases++;
 events.epoch++;
 assert(source_rescan_store(&dev,NULL,"renegotiate",11)==-EAGAIN&&g.source_fcp_probed);cases++;
 reset(LYA_BC12_SDP);assert(!step());
 assert(source_rescan_store(&dev,NULL,"renegotiate",11)==-EAGAIN&&child&&!modified);cases++;
 reset(LYA_BC12_DCP);lya_fcp_charge=fcp_default;
 assert(!step()&&g.source_fcp&&g.source_fcp_probed);
 fail=1;
 assert(source_rescan_store(&dev,NULL,"renegotiate",11)==-EIO&&
        g.source_error==-EIO&&g.source_fcp_probed&&!modified);cases++;

 reset(LYA_BC12_DCP);assert(!step());sleep_capable=true;
 assert(!lya_source_prepare(&g)&&sleep_requests==1&&lease==POWER_SUPPLY_USB_TYPE_DCP&&held&&!child&&g.source_recheck&&!g.source_bias_valid);cases++;
 lya_source_pm_fault(&g,-ETIMEDOUT);
 assert(g.source_error==-ETIMEDOUT&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&held&&!g.source_bias_valid);cases++;
 lya_source_complete(&g);assert(!modified);cases++;
 reset(LYA_BC12_DCP);assert(!step());sleep_capable=true;events.epoch++;
 assert(!lya_source_prepare(&g)&&!sleep_requests&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!g.source_error);cases++;
 reset(LYA_BC12_DCP);assert(!step());sleep_capable=true;fail=9;
 assert(lya_source_prepare(&g)==-EIO&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&g.source_error==-EIO&&!sleep_requests);cases++;
 reset(LYA_BC12_DCP);assert(!step());sleep_capable=false;
 assert(!lya_source_prepare(&g)&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&held&&sleep_requests==1);cases++;
 reset(LYA_BC12_SDP);assert(!step());sleep_capable=true;
 assert(!lya_source_prepare(&g)&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!sleep_requests);cases++;
 g.faulted=true;lya_source_complete(&g);assert(!modified);cases++;

 reset(LYA_BC12_DCP);assert(!step()&&!lya_source_prepare(&g));
 lya_source_complete(&g);assert(recovery_wake.held);cases++;
 fail=10;lya_source_poll(&g.source_work.work);
 assert(!g.source_error&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!held&&!child&&recovery_wake.held&&last_delay==20);cases++;
 fail=0;lya_source_poll(&g.source_work.work);
 assert(!g.source_error&&lease==POWER_SUPPLY_USB_TYPE_DCP&&held&&!recovery_wake.held);cases++;
 /* A second PM attempt before deferred reclassification must not check
  * already-released BC bias or preserve the previous lease. */
 g.source_recheck=true;sleep_capable=true;unsigned req=sleep_requests;
 assert(!lya_source_prepare(&g)&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&sleep_requests==req&&!g.source_error);cases++;
 lya_source_complete(&g);fail=9;lya_source_poll(&g.source_work.work);
 assert(g.source_error==-EIO&&!recovery_wake.held&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN);cases++;
 reset(LYA_BC12_DCP);assert(!step());lya_source_complete(&g);
 assert(recovery_wake.held&&!lya_source_stop(&g)&&!recovery_wake.held);cases++;

 /* The PCB comparator runs again after cold resume while DONE is held.
  * Non-DCP, a changed epoch, unknown presence or comparator failure
  * all take the ordinary withdrawal path.
  */
 for(int check=0;check<5;check++) {
  reset(LYA_BC12_DCP);assert(!step());sleep_capable=true;
  assert(!lya_source_prepare(&g)&&lease==POWER_SUPPLY_USB_TYPE_DCP);
  unsigned ended=ends;
  held=false;full_pending=true;
  if(check==1)kind=LYA_BC12_SDP;
  if(check==2){events.epoch++;kind=LYA_BC12_SDP;}
  if(check==3)begin_result=-ETIMEDOUT;
  if(check==4)present=false;
  lya_source_complete(&g);lya_source_poll(&g.source_work.work);
  assert(!g.source_error);
  if(check==0)assert(begins==2&&ends==ended&&held&&!child&&g.source_generation==2);
  if(check==1||check==2)assert(begins==2&&child&&!held&&lease==POWER_SUPPLY_USB_TYPE_SDP);
  if(check==3||check==4)assert(!held&&!child&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN);
  cases++;
 }

 /* Recoverable failures get a real wake deadline, with no source lease. */
 for(int err=0;err<2;err++) {
  reset(LYA_BC12_SDP);rtc_available=true;begin_result=err?-ETIMEDOUT:-ENOLINK;
  lya_source_poll(&g.source_work.work);
  assert(!g.source_error&&g.source_retry_armed&&!queued&&!child&&!held&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!recovery_wake.held);cases++;
  assert(g.source_retry_deadline==boot_now+(err?5000000000LL:1000000000LL));cases++;
  unsigned save=calls;lya_source_poll(&g.source_work.work);assert(calls==save&&g.source_retry_armed);cases++;
  save=calls;boot_now=g.source_retry_deadline;lya_source_retry_alarm(&g.source_retry_alarm,boot_now);
  assert(calls==save&&g.source_retry_wakes==1&&recovery_wake.held&&modified==1);cases++;
  begin_result=0;lya_source_poll(&g.source_work.work);
  assert(!g.source_error&&!g.source_retry_armed&&child&&lease==POWER_SUPPLY_USB_TYPE_SDP&&!recovery_wake.held);cases++;
 }
 /* Deferred rescan revokes first; an old queued poll cannot bypass it. */
 reset(LYA_BC12_SDP);assert(!step());rtc_available=true;
 assert(source_rescan_store(&dev,NULL,"deferred",8)==8&&!child&&!held&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&g.source_retry_armed&&cancelled_async==1);cases++;
 unsigned save=calls;lya_source_poll(&g.source_work.work);assert(calls==save&&!child&&g.source_retry_armed);cases++;
 assert(!lya_source_prepare(&g)&&g.source_retry_armed);save=calls;
 boot_now=g.source_retry_deadline;lya_source_retry_alarm(&g.source_retry_alarm,boot_now);
 assert(calls==save&&recovery_wake.held);cases++;
 lya_source_complete(&g);lya_source_poll(&g.source_work.work);
 assert(child&&g.source_generation==2&&!g.source_retry_armed&&!recovery_wake.held);cases++;
 /* Physical edges and explicit immediate rescans override deferred waits. */
 for(int method=0;method<2;method++) {
  reset(LYA_BC12_SDP);assert(!step());rtc_available=true;
  assert(source_rescan_store(&dev,NULL,"deferred",8)==8);
  if(method==0)events.epoch++;
  else assert(source_rescan_store(&dev,NULL,"rescan",6)==6&&!g.source_retry_armed);
  lya_source_poll(&g.source_work.work);
  assert(child&&g.source_generation==2&&!g.source_retry_armed&&!g.source_error);cases++;
 }
 reset(LYA_BC12_SDP);assert(!step());
 assert(source_rescan_store(&dev,NULL,"deferred",8)==-EOPNOTSUPP&&!child&&!held&&lease==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!g.source_retry_armed&&modified==1);cases++;
 lya_source_poll(&g.source_work.work);assert(child&&g.source_generation==2);cases++;
 reset(LYA_BC12_SDP);assert(!step());rtc_available=true;
 assert(source_rescan_store(&dev,NULL,"deferred",8)==8);fail=1;
 assert(lya_source_prepare(&g)==-EIO&&!g.source_retry_armed&&!g.source_retry_alarm.armed);cases++;
 /* Fatal PM faults/stop cancel alarms; late callbacks cannot resurrect work. */
 reset(LYA_BC12_SDP);assert(!step());rtc_available=true;
 assert(source_rescan_store(&dev,NULL,"deferred",8)==8);lya_source_pm_fault(&g,-EIO);
 assert(!g.source_retry_armed&&!g.source_retry_alarm.armed&&!recovery_wake.held&&g.source_error==-EIO);cases++;
 reset(LYA_BC12_SDP);assert(!step());rtc_available=true;
 assert(source_rescan_store(&dev,NULL,"deferred",8)==8&&!lya_source_stop(&g));save=modified;
 lya_source_retry_alarm(&g.source_retry_alarm,boot_now);
 assert(!g.source_retry_armed&&!g.source_retry_alarm.armed&&modified==save&&!recovery_wake.held);cases++;
 reset(LYA_BC12_SDP);assert(!step());rtc_available=true;fail=1;
 assert(source_rescan_store(&dev,NULL,"deferred",8)==-EIO&&g.source_error==-EIO&&!g.source_retry_armed);cases++;
 printf("ACK_USB_SOURCE_CASES=%u\n",cases);return 0;
}
'''


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    source=(USB/'lya-usb2-source.inc').read_text()
    glue=(USB/'lya-usb2-glue.c').read_text()
    public=(USB/'lya-usb2-phy.h').read_text().replace('#include <linux/types.h>','')
    structure=glue[glue.index('struct lya_usb2_glue {'):glue.index('static bool lya_usb2_string(')]
    body='\n'.join(function(source,n) for n in ['lya_source_contract','lya_source_vbus_read','lya_source_vbus_event','lya_source_clear','lya_source_check_dcp','lya_source_fcp_probe','lya_source_step','lya_source_retry_alarm','lya_source_retry_arm','lya_source_poll','lya_source_prepare','lya_source_pm_fault','lya_source_complete','lya_source_stop'])
    body+='\n'+function(source.replace('static ssize_t source_rescan_store','static int source_rescan_store'),'source_rescan_store').replace('static int source_rescan_store','static ssize_t source_rescan_store')
    providers=USB.parent/'battery/lya-battery-providers.h'
    types = ('typedef uint8_t u8; typedef uint16_t u16; typedef uint64_t u64;\n'
             '#include "lya-battery-providers.h"\n'
             'struct lya_source_observation {struct lya_usb2_glue *owner;unsigned epoch;};\n')
    model = MODEL.replace('static int step(void)',
                          'static int lya_source_step(struct lya_usb2_glue *g);\nstatic int step(void)')
    parameters = '\n'.join(line for line in source.splitlines()
                           if line.startswith(('static bool lya_fcp_', 'static bool lya_scp_'))
                           and line.endswith(';')) + '\n'
    (WORK/'test.c').write_text(PRE+public+structure+types+parameters+model+body+MAIN)
    cmd=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-Wno-misleading-indentation','-Wno-sign-compare','-Wno-unused-parameter','-fsanitize=address,undefined','-I',str(providers.parent),str(WORK/'test.c'),'-o',str(WORK/'test')]
    subprocess.run(cmd,check=True)
    import os
    result=subprocess.run([str(WORK/'test')],env=os.environ|{'ASAN_OPTIONS':'detect_leaks=0'},capture_output=True,text=True,check=True)
    report={'status':'source_lifecycle_contract_order_pm_and_fault_models_passed','hardware_tested':False,'cases':int(result.stdout.strip().split('=')[1]),'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()for p in [Path(__file__).resolve(),USB/'lya-usb2-source.inc',USB/'lya-usb2-glue.c',USB/'lya-usb2-phy.h',providers]}}
    (ROOT/'reports/ack-usb-source-host.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip())


if __name__=='__main__':main()
