#!/usr/bin/env python3
"""Check power-supply property units/errors and compile the full shared path."""
import hashlib
import argparse
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess

from ack_battery_power import prepare, verify_tree, ROOT, FILES, PROPERTIES, USB_NODE
from ack_compile_object import compile_object
from collect_lya_usb_reference import fdt_nodes
from import_lya_battery_lookup import function
from test_ack_touch_hardware import canonical_touch

WORK=ROOT/'work/touch-battery-port/power'
BASE=ROOT/'work/kernel-ack-6.18'

PROPERTY_STUBS=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include "lya-battery-providers.h"
#include "lya-battery-load.h"
#include "lya-hi6523.h"
#include "lya-charge-policy.h"
#include "lya-charge-termination.h"
struct lya_pmic_vbus {unsigned int epoch;};
static struct lya_pmic_vbus epoch_state;
static unsigned int lya_pmic_vbus_epoch(struct lya_pmic_vbus *events) {assert(events);return events->epoch;}
typedef int64_t ktime_t;
struct alarm {ktime_t expires;bool armed;};
struct device {int unused;};
struct work_struct {int unused;};
struct delayed_work {struct work_struct work;};
struct mutex {bool held;};
enum power_supply_usb_type {POWER_SUPPLY_USB_TYPE_UNKNOWN,POWER_SUPPLY_USB_TYPE_SDP,POWER_SUPPLY_USB_TYPE_DCP,POWER_SUPPLY_USB_TYPE_CDP};
enum power_supply_type {POWER_SUPPLY_TYPE_BATTERY,POWER_SUPPLY_TYPE_USB};
enum power_supply_property {
 POWER_SUPPLY_PROP_USB_TYPE,POWER_SUPPLY_PROP_TECHNOLOGY,POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,POWER_SUPPLY_PROP_ONLINE,
 POWER_SUPPLY_PROP_STATUS,POWER_SUPPLY_PROP_HEALTH,POWER_SUPPLY_PROP_PRESENT,POWER_SUPPLY_PROP_CAPACITY,
 POWER_SUPPLY_PROP_VOLTAGE_NOW,POWER_SUPPLY_PROP_CURRENT_NOW,POWER_SUPPLY_PROP_CURRENT_AVG,POWER_SUPPLY_PROP_TEMP,
 POWER_SUPPLY_PROP_CHARGE_FULL,POWER_SUPPLY_PROP_CHARGE_COUNTER,POWER_SUPPLY_PROP_CYCLE_COUNT,
 POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,POWER_SUPPLY_PROP_CURRENT_MAX,
 POWER_SUPPLY_PROP_VOLTAGE_MAX};
#define POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO 0
#define POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE 1
#define POWER_SUPPLY_TECHNOLOGY_LIPO 7
union power_supply_propval {int intval;};
struct power_supply_desc {enum power_supply_type type;};
struct power_supply {const struct power_supply_desc *desc;void *data;};
static void *power_supply_get_drvdata(struct power_supply *p){return p->data;}
static void mutex_lock(struct mutex *m){assert(!m->held);m->held=true;}
static void mutex_unlock(struct mutex *m){assert(m->held);m->held=false;}
static unsigned long jiffies=1000;
#define HZ 100
#define min(a,b) ((a)<(b)?(a):(b))
#define time_after(a,b) ((long)((b)-(a))<0)
#define clamp(x,lo,hi) ((x)<(lo)?(lo):(x)>(hi)?(hi):(x))
'''

PROPERTY_MAIN=r'''
int main(void) {
 struct lya_battery_power b={0};b.vbus_events=&epoch_state;
 struct power_supply_desc battery_desc={POWER_SUPPLY_TYPE_BATTERY},usb_desc={POWER_SUPPLY_TYPE_USB};
 struct power_supply battery={&battery_desc,&b},usb={&usb_desc,&b};unsigned int cases=0;
 b.usb=&usb;
 b.valid=true;b.sampled_at=jiffies;b.design_uah=4200000;b.status=8;b.health=9;b.online=true;
 b.sample.voltage_uv=4332114;b.sample.current_out_ua=-123456;b.average_current_out_ua=654321;
 b.capacity.percent=63;b.capacity.full_uah=3892410;b.temperature_decic=253;
 b.charge.remaining_uah=2456789;b.cycle_hundredths=1252;
 const int wanted[]={7,4200000,8,9,1,63,4332114,123456,-654321,253,3892410,2456789,12};
 const enum power_supply_property properties[]={POWER_SUPPLY_PROP_TECHNOLOGY,POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
  POWER_SUPPLY_PROP_STATUS,POWER_SUPPLY_PROP_HEALTH,POWER_SUPPLY_PROP_PRESENT,POWER_SUPPLY_PROP_CAPACITY,
  POWER_SUPPLY_PROP_VOLTAGE_NOW,POWER_SUPPLY_PROP_CURRENT_NOW,POWER_SUPPLY_PROP_CURRENT_AVG,POWER_SUPPLY_PROP_TEMP,
  POWER_SUPPLY_PROP_CHARGE_FULL,POWER_SUPPLY_PROP_CHARGE_COUNTER,POWER_SUPPLY_PROP_CYCLE_COUNT};
 for(unsigned int i=0;i<13;i++) {
  union power_supply_propval value={.intval=123};assert(lya_battery_get_property(&battery,properties[i],&value)==0);
  assert(value.intval==wanted[i]&&!b.mutex.held);cases++;
 }
 union power_supply_propval value={.intval=123};
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_ONLINE,&value)==0&&value.intval==1);cases++;
 b.online=false;assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_ONLINE,&value)==0&&value.intval==0);cases++;
 value.intval=123;assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_CAPACITY,&value)==-EINVAL&&value.intval==123);cases++;
 b.charge.remaining_uah=-1;assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CHARGE_COUNTER,&value)==0&&value.intval==0);cases++;
 b.charge.remaining_uah=4500000;assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CHARGE_COUNTER,&value)==0&&value.intval==3892410);cases++;
 b.valid=false;b.last_error=-EIO;value.intval=123;
 assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CAPACITY,&value)==-EIO&&value.intval==123);cases++;
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_ONLINE,&value)==-EIO&&value.intval==123);cases++;
 b.last_error=0;assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_TEMP,&value)==-EAGAIN&&value.intval==123);cases++;
 b.valid=true;jiffies=b.sampled_at+60*HZ;
 assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CAPACITY,&value)==0&&value.intval==63);cases++;
 jiffies++;value.intval=123;
 assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CAPACITY,&value)==-EAGAIN&&value.intval==123);cases++;
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_ONLINE,&value)==-EAGAIN&&value.intval==123);cases++;
 assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,&value)==0&&value.intval==4200000);cases++;
 b.control_inhibit=true;
 assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&value)==0&&value.intval==POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE);cases++;
 b.control_inhibit=false;
 assert(lya_battery_get_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&value)==0&&value.intval==POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO);cases++;
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&value)==-EOPNOTSUPP);cases++;
 b.control_enabled=true;b.source_allowed_ma=500;
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&value)==0&&value.intval==470000);cases++;
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_CURRENT_MAX,&value)==0&&value.intval==470000);cases++;
 b.source_allowed_ma=2;
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&value)==0&&value.intval==0);cases++;
 b.control_faulted=true;
 assert(lya_battery_get_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&value)==-EIO);cases++;
 b.control_faulted=false;b.source_managed=true;b.source_type=POWER_SUPPLY_USB_TYPE_DCP;b.source_allowed_ma=500;
 b.source_epoch=epoch_state.epoch++;b.last_error=0;b.valid=true;b.sampled_at=jiffies;
 assert(!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_USB_TYPE,&value)&&value.intval==POWER_SUPPLY_USB_TYPE_UNKNOWN);cases++;
 assert(!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_CURRENT_MAX,&value)&&!value.intval);cases++;
 assert(!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_VOLTAGE_MAX,&value)&&value.intval==5000000);cases++;
 b.source_epoch=epoch_state.epoch;b.fcp.active=true;b.fcp_input_ma=1200;
 assert(!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_VOLTAGE_MAX,&value)&&value.intval==9000000);cases++;
 assert(!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_CURRENT_MAX,&value)&&value.intval==1200000);cases++;
 assert(!b.mutex.held);printf("POWER_PROPERTY_CASES=%u\n",cases);return 0;
}
'''

REFRESH_STUBS=r'''
#include "lya-battery-model.h"
#define POWER_SUPPLY_STATUS_DISCHARGING 2
#define POWER_SUPPLY_STATUS_NOT_CHARGING 3
#define POWER_SUPPLY_STATUS_CHARGING 1
#define POWER_SUPPLY_STATUS_FULL 4
#define POWER_SUPPLY_HEALTH_GOOD 1
#define POWER_SUPPLY_HEALTH_UNSPEC_FAILURE 6
#define POWER_SUPPLY_HEALTH_OVERHEAT 2
#define POWER_SUPPLY_HEALTH_COLD 7
struct wakeup_source {bool held;};
static unsigned int wake_acquires,wake_releases;
static void __pm_stay_awake(struct wakeup_source *w){assert(w);if(!w->held)wake_acquires++;w->held=true;}
static void __pm_relax(struct wakeup_source *w){assert(w);if(w->held)wake_releases++;w->held=false;}
static struct lya_battery_sample frame;
static int coul_error,charger_error;
static unsigned int coul_calls,charger_calls,changed,queued,reported_errors;
static u8 charger0=128,charger1=3;
static bool vbus=true;static int vbus_error;static bool control_edge,vbus_edge,droop_on_raise;
static bool lya_dcp_input_headroom;
static struct lya_battery_power *active;
static unsigned int cancelled,modified;
static unsigned long mod_delay;
static ktime_t boot_now=1000000000,coul_delay;
static void *dev_get_drvdata(struct device *dev){assert(dev);return active;}
static void cancel_delayed_work_sync(struct delayed_work *work){assert(work==&active->poll);cancelled++;}
static int control_error,control_target,control_calls,control_input,control_voltage,control_terminate;
static int fcp_controls, fcp_stops;
int lya_battery_charger_control(struct lya_hi6523 *c,int target,int input,int voltage,bool terminate) {
 if(input==900&&droop_on_raise){charger0=0xa4;droop_on_raise=false;}
 if(target&&control_edge){epoch_state.epoch++;control_edge=false;}assert(voltage==4200||voltage==4400);control_voltage=voltage;control_terminate=terminate;assert(c&&target<=input);control_calls++;control_target=target;control_input=input;return control_error;
}
int lya_battery_charger_fcp_control(struct lya_hi6523 *c,int target,int input) {
 assert(c&&active->fcp.active);
 fcp_controls++;control_target=target;control_input=input;return control_error;
}
int lya_battery_charger_fcp_stop(struct lya_hi6523 *c,int (*check_link)(void *),
                                void *context,struct lya_fcp_contract *contract) {
 assert(c&&contract->active&&control_target==0&&control_input==0);
 int link=check_link(context);
 assert(link==0||link==-ENOLINK);
 fcp_stops++;contract->active=false;return 0;
}
int lya_battery_vbus_read(struct lya_coul_observer *c,bool *present) {
 assert(c);if(vbus_error)return vbus_error;if(vbus_edge){epoch_state.epoch++;vbus_edge=false;}*present=vbus;return 0;
}
int lya_battery_coul_read(struct lya_coul_observer *c,struct lya_battery_sample *out) {
 assert(c);coul_calls++;boot_now+=coul_delay;if(coul_error)return coul_error;*out=frame;return 0;
}
int lya_battery_charger_read(struct lya_hi6523 *c,u8 *chip,u8 status[2]) {
 assert(c);charger_calls++;if(charger_error)return charger_error;
 *chip=2;status[0]=charger0;status[1]=charger1;return 0;
}
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define to_delayed_work(w) container_of(w,struct delayed_work,work)
static void power_supply_changed(struct power_supply *p) {
 assert(power_supply_get_drvdata(p)==active&&active->mutex.held&&!active->pm_transition&&!active->stopping&&active->ready);changed++;
}
static void *system_power_efficient_wq=(void *)1;
#define msecs_to_jiffies(ms) ((ms)/10)
static bool queue_delayed_work(void *queue,struct delayed_work *work,unsigned long delay) {
 assert(queue==system_power_efficient_wq&&work==&active->poll&&
        (delay==0||delay==(active->control_enabled?500:2000)));queued++;return true;
}
static bool mod_delayed_work(void *queue,struct delayed_work *work,unsigned long delay) {
 assert(queue==system_power_efficient_wq&&work==&active->poll);
 modified++;mod_delay=delay;return true;
}
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
static bool rtc_available;
static void *alarmtimer_get_rtcdev(void){return rtc_available?(void*)1:NULL;}
static ktime_t ktime_get_boottime(void){return boot_now;}
static ktime_t ktime_add_ms(ktime_t t,int ms){return t+(ktime_t)ms*1000000;}
static int64_t ktime_ms_delta(ktime_t a,ktime_t b){return (a-b)/1000000;}
static bool ktime_before(ktime_t a,ktime_t b){return a<b;}
static void alarm_start(struct alarm *a,ktime_t t){a->expires=t;a->armed=true;}
static int alarm_cancel(struct alarm *a){a->armed=false;return 0;}
#define dev_err_ratelimited(...) ((void)reported_errors++)
'''

REFRESH_MAIN=r'''
int main(void) {
 struct lya_battery_power b={0};b.vbus_events=&epoch_state;unsigned int cases=0;
 b.coul=(struct lya_coul_observer *)1;b.charger=(struct lya_hi6523 *)1;
 b.learned_full_uah=3892410;b.cycle_hundredths=52;b.design_uah=4200000;b.termination_percent=97;
 frame=(struct lya_battery_sample){.voltage_uv=4332153,.current_out_ua=1116,.net_out_uah=51,
  .saved_ocv_uv=4331786,.saved_temperature_decic=240,.temperature_millic=25722,
  .charge_in_raw=32067,.charge_out_raw=129012,.charge_seconds=179,.load_seconds=312,.gauge_flags=43};
 assert(lya_battery_refresh(&b)==0&&b.capacity.percent==100&&b.have_previous);
 assert(b.status==POWER_SUPPLY_STATUS_NOT_CHARGING&&b.health==POWER_SUPPLY_HEALTH_GOOD&&b.online);cases++;
 charger0=0x90;assert(lya_battery_refresh(&b)==0&&b.capacity.percent==100&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 charger0=0xa0;assert(lya_battery_refresh(&b)==0&&b.capacity.percent==100&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 charger0=0xb0;assert(lya_battery_refresh(&b)==0&&b.status==POWER_SUPPLY_STATUS_FULL);cases++;
 charger0=0x80;
 for(unsigned int i=0;i<120;i++) {
  frame.net_out_uah+=10000;frame.charge_out_raw+=20000000;frame.load_seconds+=20;
  frame.current_out_ua=1800000;jiffies+=20*HZ;
  assert(lya_battery_refresh(&b)==0&&b.average_current_out_ua==1800000);cases++;
 }
 assert(b.capacity.percent<80&&b.capacity.percent>30);
 struct lya_battery_power before=b;
 coul_error=-EIO;coul_calls=charger_calls=0;
 assert(lya_battery_refresh(&b)==-EIO&&coul_calls==1&&charger_calls==0&&!memcmp(&b,&before,sizeof(b)));cases++;
 coul_error=0;charger_error=-ETIMEDOUT;coul_calls=charger_calls=0;
 assert(lya_battery_refresh(&b)==-ETIMEDOUT&&coul_calls==1&&charger_calls==1&&!memcmp(&b,&before,sizeof(b)));cases++;
 charger_error=0;
 frame.charge_out_raw--;
 assert(lya_battery_refresh(&b)==-ENODATA&&!memcmp(&b,&before,sizeof(b)));cases++;
 frame=before.sample;frame.load_seconds=0;
 assert(lya_battery_refresh(&b)==-ENODATA&&!memcmp(&b,&before,sizeof(b)));cases++;
 frame=before.sample;frame.net_out_uah+=1000000;frame.charge_out_raw++;frame.load_seconds++;
 assert(lya_battery_refresh(&b)==-ERANGE&&!memcmp(&b,&before,sizeof(b)));cases++;
 frame=before.sample;frame.saved_ocv_uv-=1000;frame.net_out_uah=0;
 frame.charge_in_raw=10;frame.charge_out_raw=20;frame.charge_seconds=0;frame.load_seconds=0;
 frame.current_out_ua=1116;
 assert(lya_battery_refresh(&b)==0&&b.load_state.count==1);cases++;
 charger1=1;assert(lya_battery_refresh(&b)==0&&b.health==POWER_SUPPLY_HEALTH_UNSPEC_FAILURE&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 charger0=0;vbus=false;assert(lya_battery_refresh(&b)==0&&b.health==POWER_SUPPLY_HEALTH_GOOD&&b.status==POWER_SUPPLY_STATUS_DISCHARGING&&!b.online);cases++;
 vbus=true;charger1=3;
 assert(lya_battery_refresh(&b)==0&&b.online&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 charger0=0x30;assert(lya_battery_refresh(&b)==0&&b.online&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 before=b;vbus_error=-EIO;
 assert(lya_battery_refresh(&b)==-EIO&&!memcmp(&b,&before,sizeof(b)));cases++;
 vbus_error=0;
 charger0=128;charger1=3;frame.temperature_millic=65000;
 assert(lya_battery_refresh(&b)==0&&b.health==POWER_SUPPLY_HEALTH_OVERHEAT&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 frame.temperature_millic=-5000;
 assert(lya_battery_refresh(&b)==0&&b.health==POWER_SUPPLY_HEALTH_COLD&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 frame.temperature_millic=25000;frame.load_seconds+=3600;frame.net_out_uah=1000000;frame.charge_out_raw++;
 charger0=0x90;assert(lya_battery_refresh(&b)==0&&b.capacity.percent<100&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 charger0=0xa0;assert(lya_battery_refresh(&b)==0&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 charger0=0x80;assert(lya_battery_refresh(&b)==0&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 charger0=0xb0;assert(lya_battery_refresh(&b)==0&&b.status==POWER_SUPPLY_STATUS_FULL);cases++;
 charger0=0xc0;assert(lya_battery_refresh(&b)==0&&!b.online&&b.status==POWER_SUPPLY_STATUS_DISCHARGING);cases++;
 struct power_supply_desc battery_desc={POWER_SUPPLY_TYPE_BATTERY},usb_desc={POWER_SUPPLY_TYPE_USB};
 struct power_supply battery={&battery_desc,&b},usb={&usb_desc,&b};b.battery=&battery;b.usb=&usb;active=&b;b.ready=true;
 coul_error=-EIO;lya_battery_poll(&b.poll.work);
 assert(!b.valid&&b.last_error==-EIO&&changed==2&&queued==1&&reported_errors==1&&!b.mutex.held);cases++;
 coul_error=0;lya_battery_poll(&b.poll.work);
 assert(b.valid&&b.last_error==0&&changed==4&&queued==2&&reported_errors==1&&!b.mutex.held);cases++;
 b.source_allowed_ma=100;b.control_enabled=true;frame.voltage_uv=4100000;charger0=0x90;
 assert(lya_battery_refresh(&b)==0&&control_target==100&&control_voltage==4400&&!control_terminate&&b.control_current_ma==100&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 frame.current_out_ua=100000;
 assert(lya_battery_refresh(&b)==0&&control_target==100&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 charger0=0xb0;assert(lya_battery_refresh(&b)==0&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 charger0=0x90;
 frame.current_out_ua=1116;
 frame.temperature_millic=46000;
 assert(lya_battery_refresh(&b)==0&&control_target==0&&b.control_current_ma==0&&b.health==POWER_SUPPLY_HEALTH_OVERHEAT&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 frame.temperature_millic=44000;
 assert(lya_battery_refresh(&b)==0&&control_target==0&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 frame.temperature_millic=42000;
 assert(lya_battery_refresh(&b)==0&&control_target==100);cases++;
 frame.voltage_uv=4300000;
 assert(lya_battery_refresh(&b)==0&&control_target==0&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 frame.voltage_uv=4100000;control_error=-EIO;
 assert(lya_battery_refresh(&b)==-EIO&&b.control_faulted);cases++;
 control_error=0;
 assert(lya_battery_refresh(&b)==0&&control_target==0&&b.health==POWER_SUPPLY_HEALTH_UNSPEC_FAILURE);cases++;
 union power_supply_propval mode={.intval=POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE};
 assert(lya_battery_property_writeable(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR));cases++;
 assert(lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode)==0&&b.control_inhibit&&control_target==0);cases++;
 mode.intval=POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO;int previous_calls=control_calls;
 assert(lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode)==0&&!b.control_inhibit&&control_calls==previous_calls);cases++;
 mode.intval=3;
 assert(lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode)==-EINVAL);cases++;
 b.control_enabled=false;
 mode.intval=POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO;
 assert(!lya_battery_property_writeable(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR)&&lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode)==-EOPNOTSUPP);cases++;
 b.control_enabled=true;b.control_faulted=false;
 b.ready=false;mode.intval=100000;unsigned int before_changed=changed,before_modified=modified;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&control_target==0&&control_input==100&&changed==before_changed&&modified==before_modified);cases++;
 b.ready=true;
 mode.intval=500000;
 assert(lya_battery_property_writeable(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT));cases++;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&control_target==0&&control_input==470&&b.source_allowed_ma==500);cases++;
 frame.temperature_millic=25000;frame.current_out_ua=-100000;
 assert(lya_battery_refresh(&b)==0&&control_target==400&&control_voltage==4400&&!control_terminate&&control_input==470&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 frame.temperature_millic=42000;
 assert(lya_battery_refresh(&b)==0&&control_target==100&&control_voltage==4200&&control_input==470);cases++;
 mode.intval=250000;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&control_target==0&&control_input==100);cases++;
 mode.intval=2000;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&control_target==0&&control_input==0);cases++;
 assert(lya_battery_refresh(&b)==0&&control_target==0&&b.online&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 mode.intval=-1;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==-EINVAL&&b.source_allowed_ma==2);cases++;
 b.source_allowed_ma=500;frame.temperature_millic=25000;frame.voltage_uv=4100000;
 const int thermal_steps[][3]={{250,400,4400},{400,100,4200},{450,0,4200},
  {440,0,4200},{430,100,4200},{390,100,4200},{380,400,4400},
  {0,0,4200},{10,0,4200},{20,100,4200},{110,100,4200},{120,400,4400}};
 for(unsigned i=0;i<sizeof(thermal_steps)/sizeof(thermal_steps[0]);i++) {
  assert(lya_battery_set_diagnostic_temperature(&b,thermal_steps[i][0])==0&&control_target==0);
  assert(lya_battery_refresh(&b)==0&&control_target==thermal_steps[i][1]&&control_voltage==thermal_steps[i][2]);cases++;
  assert(b.temperature_decic>=240&&b.temperature_decic<=260); /* telemetry stays real */
 }
 assert(lya_battery_set_diagnostic_temperature(&b,250)==0);frame.temperature_millic=46000;
 assert(lya_battery_refresh(&b)==0&&control_target==0);cases++;
 frame.temperature_millic=42000;
 assert(lya_battery_refresh(&b)==0&&control_target==100&&control_voltage==4200);cases++;
 assert(lya_battery_set_diagnostic_temperature(&b,-1000)==0&&!b.diagnostic_enabled);
 assert(lya_battery_refresh(&b)==0&&control_target==100&&control_voltage==4200);cases++;
 previous_calls=control_calls;
 assert(lya_battery_set_diagnostic_temperature(&b,-401)==-EINVAL&&control_calls==previous_calls);cases++;
 assert(lya_battery_set_diagnostic_temperature(&b,1251)==-EINVAL&&control_calls==previous_calls);cases++;
 b.suspended=true;
 assert(lya_battery_set_diagnostic_temperature(&b,450)==0&&control_calls==previous_calls);cases++;
 assert(lya_battery_set_diagnostic_temperature(&b,-1000)==0&&control_calls==previous_calls);cases++;
 b.suspended=false;b.control_enabled=false;
 assert(lya_battery_set_diagnostic_temperature(&b,250)==-EOPNOTSUPP&&control_calls==previous_calls);cases++;
 b.control_enabled=true;control_error=-EIO;
 assert(lya_battery_set_diagnostic_temperature(&b,250)==-EIO&&b.control_faulted&&!b.valid&&!b.diagnostic_enabled);cases++;
 control_error=0;
 assert(lya_battery_set_diagnostic_temperature(&b,-1000)==0&&b.control_faulted);cases++;
 b.control_faulted=false;
 struct wakeup_source monitor={0};b.monitor_wake=&monitor;
 b.source_allowed_ma=500;b.valid=true;b.online=true;b.ready=true;
 lya_battery_update_monitor(&b);assert(monitor.held&&b.monitor_awake&&wake_acquires==1);cases++;
 lya_battery_update_monitor(&b);assert(wake_acquires==1&&wake_releases==0);cases++;
 b.control_current_ma=0;b.charge_policy.hot=true;
 lya_battery_update_monitor(&b);assert(monitor.held);cases++; /* thermal recovery stays monitored */
 b.control_inhibit=true;lya_battery_update_monitor(&b);assert(!monitor.held);cases++;
 b.control_inhibit=false;lya_battery_update_monitor(&b);assert(monitor.held);cases++;
 b.source_allowed_ma=2;lya_battery_update_monitor(&b);assert(!monitor.held);cases++;
 b.source_allowed_ma=100;lya_battery_update_monitor(&b);assert(monitor.held);cases++;
 b.control_faulted=true;lya_battery_update_monitor(&b);assert(!monitor.held);cases++;
 b.control_faulted=false;b.valid=false;lya_battery_update_monitor(&b);assert(!monitor.held);cases++;
 b.valid=true;b.online=false;lya_battery_update_monitor(&b);assert(!monitor.held);cases++;
 b.online=true;lya_battery_update_monitor(&b);assert(monitor.held);cases++;
 coul_error=-EIO;lya_battery_poll(&b.poll.work);assert(!monitor.held&&!b.valid);cases++;
 coul_error=0;frame.temperature_millic=25000;lya_battery_poll(&b.poll.work);assert(monitor.held&&b.valid);cases++;
 mode.intval=2000;assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&!monitor.held&&control_target==0);cases++;
 mode.intval=500000;assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&monitor.held&&control_target==0);cases++;
 mode.intval=POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE;
 assert(lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode)==0&&!monitor.held);cases++;
 mode.intval=POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO;
 assert(lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode)==0&&monitor.held&&control_target==0);cases++;
 b.ready=false;lya_battery_update_monitor(&b);assert(!monitor.held);cases++;
 b.ready=true;lya_battery_update_monitor(&b);assert(monitor.held);cases++;
 b.control_enabled=true;b.valid=true;b.control_current_ma=100;
 struct device dev={0};
 unsigned int before_pm_changed=changed,before_pm_modified=modified,before_pm_coul=coul_calls,before_pm_queued=queued;
 assert(lya_battery_prepare(&dev)==0&&b.pm_transition&&!monitor.held);cases++;
 mode.intval=2000;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&control_target==0&&changed==before_pm_changed&&modified==before_pm_modified);cases++;
 lya_battery_poll(&b.poll.work);
 assert(changed==before_pm_changed&&coul_calls==before_pm_coul&&queued==before_pm_queued);cases++;
 assert(lya_battery_suspend(&dev)==0&&!b.valid&&b.control_current_ma==0&&control_target==0&&cancelled==2&&!monitor.held&&!b.monitor_awake);cases++;
 mode.intval=500000;previous_calls=control_calls;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==0&&b.suspended&&control_calls==previous_calls);cases++;
 before_pm_queued=queued;
 assert(lya_battery_resume(&dev)==0&&b.pm_transition&&queued==before_pm_queued);cases++;
 lya_battery_complete(&dev);
 assert(!b.pm_transition&&modified==before_pm_modified+1);cases++;
 /* Prepare/complete also recovers when suspend aborted before this consumer. */
 assert(lya_battery_prepare(&dev)==0);cases++;
 lya_battery_complete(&dev);assert(!b.pm_transition);cases++;
 coul_error=-EIO;b.control_faulted=false;
 lya_battery_poll(&b.poll.work);
 assert(!b.valid&&control_target==0&&!b.control_faulted&&b.charge_policy.hot&&b.charge_policy.cold&&b.charge_policy.overvoltage);cases++;
 lya_battery_cancel_poll(&b);
 assert(cancelled==4&&control_target==0&&control_input==0&&b.stopping&&!b.ready);cases++;
 previous_calls=control_calls;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==-ESHUTDOWN&&control_calls==previous_calls);cases++;
 before_pm_modified=modified;lya_battery_complete(&dev);
 assert(!b.pm_transition&&modified==before_pm_modified);cases++;
 previous_calls=control_calls;
 assert(lya_battery_set_diagnostic_temperature(&b,250)==-ESHUTDOWN&&control_calls==previous_calls);cases++;

 b.vbus_events=&epoch_state;
 b.stopping=false;b.ready=true;b.source_managed=false;b.control_enabled=true;
 b.control_faulted=false;b.suspended=false;b.pm_transition=false;b.valid=true;b.online=true;
 b.control_inhibit=false;b.diagnostic_enabled=false;charger0=0x90;charger1=3;coul_error=charger_error=0;
 mode.intval=POWER_SUPPLY_USB_TYPE_DCP;
 assert(lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)==-EOPNOTSUPP);cases++;
 b.source_managed=true;vbus=false;
 assert(lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)==-ENOLINK&&b.source_allowed_ma==0&&control_target==0&&control_input==0);cases++;
 vbus=true;vbus_error=-EIO;
 assert(lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)==-EIO&&b.source_type==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!b.source_allowed_ma);cases++;
 vbus_error=0;
 assert(!lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)&&b.source_type==POWER_SUPPLY_USB_TYPE_DCP&&b.source_allowed_ma==500&&control_target==0);cases++;
 assert(!lya_battery_property_writeable(&usb,POWER_SUPPLY_PROP_USB_TYPE));cases++;
 mode.intval=500000;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==-EAGAIN&&b.source_allowed_ma==500);cases++;
 frame.temperature_millic=25000;frame.voltage_uv=4100000;
 assert(!lya_battery_refresh(&b)&&control_target==400&&control_input==470);cases++;
 frame.temperature_millic=46000;
 assert(!lya_battery_refresh(&b)&&!control_target);cases++;
 frame.temperature_millic=25000;
 assert(!lya_battery_refresh(&b)&&control_target==400);cases++;
 vbus=false;
 assert(!lya_battery_refresh(&b)&&!b.source_allowed_ma&&b.source_type==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!control_target&&!control_input);cases++;
 vbus=true;
 assert(!lya_battery_refresh(&b)&&!control_target&&!control_input);cases++;
 for(int kind=POWER_SUPPLY_USB_TYPE_SDP;kind<=POWER_SUPPLY_USB_TYPE_CDP;kind++) {
  mode.intval=kind;
  assert(!lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)&&control_target==0&&b.source_allowed_ma==(kind==POWER_SUPPLY_USB_TYPE_DCP?500:0));cases++;
  mode.intval=0;
  assert(!lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)&&!b.source_allowed_ma&&!control_target);cases++;
 }
 mode.intval=POWER_SUPPLY_USB_TYPE_SDP;
 assert(!lya_battery_source_set(&usb,mode.intval,epoch_state.epoch));cases++;
 mode.intval=500000;
 assert(!lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)&&b.source_allowed_ma==500);cases++;
 vbus=false;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==-ENOLINK&&!b.source_allowed_ma&&b.source_type==POWER_SUPPLY_USB_TYPE_UNKNOWN&&!control_input&&!control_target);cases++;
 vbus=true;mode.intval=POWER_SUPPLY_USB_TYPE_CDP;
 assert(!lya_battery_source_set(&usb,mode.intval,epoch_state.epoch));cases++;
 vbus_error=-EIO;mode.intval=500000;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==-EIO&&!b.source_allowed_ma&&!control_input);cases++;
 vbus_error=0;
 b.pm_transition=true;mode.intval=POWER_SUPPLY_USB_TYPE_DCP;
 assert(lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)==-EAGAIN&&!b.source_allowed_ma&&!control_target);cases++;
 b.suspended=true;previous_calls=control_calls;mode.intval=POWER_SUPPLY_USB_TYPE_UNKNOWN;
 assert(!lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)&&control_calls==previous_calls);cases++;
 b.suspended=false;b.pm_transition=false;mode.intval=44;
 assert(lya_battery_source_set(&usb,mode.intval,epoch_state.epoch)==-EINVAL);cases++;
 b.pm_transition=b.suspended=b.stopping=b.control_faulted=b.control_inhibit=false;
 vbus=true;vbus_error=control_error=0;frame.temperature_millic=25000;
 mode.intval=POWER_SUPPLY_USB_TYPE_DCP;
 assert(!lya_battery_source_set(&usb,mode.intval,epoch_state.epoch));
 charger0=0xa8;
 assert(!lya_battery_refresh(&b)&&control_target==400&&control_input==470);cases++;
 assert(!lya_battery_refresh(&b)&&control_input==470);cases++;
 lya_dcp_input_headroom=true;
 assert(!lya_battery_refresh(&b)&&control_target==400&&control_input==900&&b.dcp_input_raised);cases++;
 assert(!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)&&mode.intval==900000);cases++;
 charger0=0xa0;
 assert(!lya_battery_refresh(&b)&&control_input==900);cases++;
 b.pm_transition=true;
 assert(!lya_battery_refresh(&b)&&control_input==470&&!b.dcp_input_raised);cases++;
 b.pm_transition=false;charger0=0xa8;
 assert(!lya_battery_refresh(&b)&&control_input==900);cases++;
 charger0=0xa4;
 assert(!lya_battery_refresh(&b)&&control_input==470&&b.dcp_input_droop&&!b.dcp_input_raised);cases++;
 charger0=0xa8;
 assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,epoch_state.epoch));
 assert(!lya_battery_refresh(&b)&&!lya_battery_refresh(&b)&&control_input==470&&b.dcp_input_droop);cases++;
 epoch_state.epoch++;
 assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,epoch_state.epoch));
 assert(!lya_battery_refresh(&b)&&control_input==470&&!b.dcp_input_droop);cases++;
 assert(!lya_battery_refresh(&b)&&control_input==900);cases++;
 lya_dcp_input_headroom=false;
 assert(!lya_battery_refresh(&b)&&control_input==470&&!b.dcp_input_raised);cases++;
 lya_dcp_input_headroom=true;droop_on_raise=true;previous_calls=control_calls;
 assert(!lya_battery_refresh(&b)&&control_calls==previous_calls+2&&control_input==470&&
  b.dcp_input_droop&&!b.dcp_input_raised&&!droop_on_raise);cases++;
 lya_dcp_input_headroom=false;
 charger0=0xa0;mode.intval=POWER_SUPPLY_USB_TYPE_DCP;
 unsigned stale=epoch_state.epoch;epoch_state.epoch+=2;
 assert(lya_battery_source_set(&usb,mode.intval,stale)==-ENOLINK&&!b.source_allowed_ma&&!control_target&&!control_input);cases++;
 assert(!lya_battery_source_set(&usb,mode.intval,epoch_state.epoch));epoch_state.epoch++;
 assert(!lya_battery_refresh(&b)&&!control_target&&!control_input&&b.source_type==POWER_SUPPLY_USB_TYPE_UNKNOWN);cases++;
 assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_SDP,epoch_state.epoch));epoch_state.epoch++;
 mode.intval=500000;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,&mode)==-EAGAIN&&!control_target&&!control_input);cases++;
 vbus_edge=true;
 assert(lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,epoch_state.epoch)==-ENOLINK&&!b.source_allowed_ma&&!control_target);cases++;
 assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,epoch_state.epoch));control_edge=true;
 assert(!lya_battery_refresh(&b)&&!control_edge&&!control_target&&!control_input&&!b.control_current_ma&&!b.source_allowed_ma);cases++;
 mode.intval=POWER_SUPPLY_USB_TYPE_DCP;
 assert(lya_battery_set_property(&usb,POWER_SUPPLY_PROP_USB_TYPE,&mode)==-EINVAL);cases++;

 /* Replay taper through the real refresh/controller/status path. */
 b.source_managed=false;b.source_allowed_ma=500;b.control_enabled=true;
 b.control_inhibit=b.control_faulted=b.have_previous=b.diagnostic_enabled=false;
 b.control_current_ma=0;b.charge_policy=(struct lya_charge_policy){0};
 charger0=0xa0;charger1=3;
 frame=(struct lya_battery_sample){.voltage_uv=4373724,.current_out_ua=-100000,
  .saved_ocv_uv=4331786,.saved_temperature_decic=240,.temperature_millic=25000,
  .charge_in_raw=1,.charge_out_raw=1};
 for(int second=0;second<=35;second+=5) {
  frame.charge_seconds=second;frame.net_out_uah=-second*100000/3600;frame.charge_in_raw++;
  assert(!lya_battery_refresh(&b)&&control_target==400&&control_terminate==(second>=30));
  assert(b.termination.armed==(second>=30)&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 }
 charger0=0xb0;frame.current_out_ua=0;frame.voltage_uv=4368000;frame.charge_seconds=40;
 assert(!lya_battery_refresh(&b)&&control_terminate&&b.status==POWER_SUPPLY_STATUS_FULL);cases++;
 frame.voltage_uv=4300000;frame.charge_seconds=45;
 assert(!lya_battery_refresh(&b)&&control_terminate&&b.status==POWER_SUPPLY_STATUS_FULL);cases++;
 frame.voltage_uv=4299999;frame.charge_seconds=50;
 assert(!lya_battery_refresh(&b)&&!control_terminate&&!b.termination.armed&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 frame.voltage_uv=4373724;
 for(int second=55;second<=85;second+=5) {
  frame.charge_seconds=second;
  assert(!lya_battery_refresh(&b)&&!control_terminate&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 }
 charger0=0x90;frame.charge_seconds=90;
 assert(!lya_battery_refresh(&b)&&!b.termination.tracking&&!control_terminate);cases++;
 charger0=0x20;frame.charge_seconds=95;
 assert(!lya_battery_refresh(&b)&&!b.termination.tracking&&!control_terminate);cases++;
 charger0=0xa0;
 for(int second=100;second<=130;second+=5) {
  frame.charge_seconds=second;
  assert(!lya_battery_refresh(&b)&&control_terminate==(second==130));cases++;
 }
 charger0=0xb0;frame.charge_seconds=135;
 assert(!lya_battery_refresh(&b)&&control_terminate&&b.status==POWER_SUPPLY_STATUS_FULL);cases++;
 charger0=0xa0;frame.charge_seconds=140;
 assert(!lya_battery_refresh(&b)&&!control_terminate&&b.termination.since==140&&b.status==POWER_SUPPLY_STATUS_CHARGING);cases++;
 mode.intval=POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE;
 assert(!lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode)&&!control_terminate);cases++;
 mode.intval=POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO;
 assert(!lya_battery_set_property(&battery,POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,&mode));
 charger0=0xb0;frame.charge_seconds=145;
 assert(!lya_battery_refresh(&b)&&!control_terminate&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING);cases++;
 charger0=0xa0;frame.charge_seconds=150;frame.saved_ocv_uv++;
 assert(!lya_battery_refresh(&b)&&!control_terminate&&b.termination.since==150);cases++;
 previous_calls=control_calls;frame.charge_seconds=149;
 assert(lya_battery_refresh(&b)==-ENODATA&&control_calls==previous_calls);cases++;

 /* RTC-backed DCP supervision: run the actual alarm and PM callbacks. */
 struct wakeup_source alarm_monitor={0};
 monitor.held=false;
 b=(struct lya_battery_power){.coul=(void*)1,.charger=(void*)1,.ready=true,
  .control_enabled=true,.source_managed=true,.vbus_events=&epoch_state,
  .source_epoch=epoch_state.epoch,.source_type=POWER_SUPPLY_USB_TYPE_DCP,
  .source_allowed_ma=500,.battery=&battery,.usb=&usb,
  .monitor_wake=&monitor,.alarm_wake=&alarm_monitor,.learned_full_uah=3882825,
  .termination_percent=100};
 frame=(struct lya_battery_sample){.voltage_uv=4100000,.current_out_ua=-100000,
  .saved_ocv_uv=4331786,.saved_temperature_decic=240,.temperature_millic=25000,
  .charge_in_raw=1,.charge_out_raw=1};
 charger0=0x90;charger1=3;coul_error=charger_error=control_error=vbus_error=0;vbus=true;
 rtc_available=false;lya_battery_poll(&b.poll.work);
 assert(b.valid&&control_target==400&&!b.alarm_armed&&monitor.held);cases++;
 ktime_t settle=b.dcp_settle_until;
 assert(settle==boot_now+5000000000LL);cases++;
 rtc_available=true;lya_battery_poll(&b.poll.work);
 assert(!b.alarm_armed&&monitor.held&&b.dcp_settle_until==settle);cases++;
 boot_now=settle;lya_battery_poll(&b.poll.work);
 assert(b.alarm_armed&&b.sleep_deadline==boot_now+8000000000LL&&!monitor.held);cases++;
 struct lya_battery_power qualified=b;
 qualified.dcp_settle_until=0; /* Remaining cases use an already settled charge path. */
 b=qualified;lya_dcp_input_headroom=true;charger0=0x98;
 lya_battery_poll(&b.poll.work);
 assert(control_input==900&&b.dcp_settle_until==boot_now+5000000000LL&&!b.alarm_armed&&monitor.held);cases++;
 lya_dcp_input_headroom=false;charger0=0x90;
 for(int bad=0;bad<15;bad++) {
  b=qualified;rtc_available=true;boot_now=1000000000;
  if(bad==0)rtc_available=false;
  if(bad==1)b.source_type=POWER_SUPPLY_USB_TYPE_SDP;
  if(bad==2)b.source_type=POWER_SUPPLY_USB_TYPE_CDP;
  if(bad==3)b.source_epoch++;
  if(bad==4)b.control_inhibit=true;
  if(bad==5)b.control_faulted=true;
  if(bad==6)b.valid=false;
  if(bad==7)b.ready=false;
  if(bad==8)b.source_allowed_ma=100;
  if(bad==9)b.alarm_armed=false;
  if(bad==10)boot_now=b.sleep_deadline;
  if(bad==11)b.stopping=true;
  if(bad==12)b.sample.voltage_uv=4390000;
  if(bad==13)b.termination.tracking=true;
  if(bad==14)b.termination.armed=true;
  previous_calls=control_calls;
  assert(lya_battery_source_sleep(&usb,b.source_epoch)==-EOPNOTSUPP&&!b.sleep_requested&&control_calls==previous_calls);cases++;
 }
 b=qualified;rtc_available=true;boot_now=2000000000;
 assert(!lya_battery_prepare(&dev)&&!lya_battery_source_sleep(&usb,b.source_epoch)&&b.sleep_requested);cases++;
 previous_calls=coul_calls;
 assert(!lya_battery_suspend(&dev)&&b.suspended&&b.sleep_retained&&b.sleep_keeps==1&&
  b.source_allowed_ma==500&&control_target==400&&coul_calls==(unsigned)previous_calls+1&&b.sleep_deadline==boot_now+8000000000LL);cases++;
 previous_calls=control_calls;before_pm_modified=modified;
 lya_battery_alarm(&b.sleep_alarm,boot_now+8000000000LL);
 assert(b.alarm_wakes==1&&alarm_monitor.held&&control_calls==previous_calls&&modified==before_pm_modified);cases++;
 assert(!lya_battery_resume(&dev)&&!b.sleep_retained&&!b.alarm_armed&&!b.source_allowed_ma&&control_target==0&&alarm_monitor.held);cases++;
 lya_battery_complete(&dev);lya_battery_poll(&b.poll.work);
 assert(b.valid&&!control_target&&!alarm_monitor.held);cases++;
 assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,epoch_state.epoch)&&alarm_monitor.held);cases++;
 lya_battery_poll(&b.poll.work);
 assert(b.valid&&control_target==400&&!alarm_monitor.held&&!b.alarm_armed&&monitor.held);cases++;
 boot_now=b.dcp_settle_until;lya_battery_poll(&b.poll.work);
 assert(b.alarm_armed&&!monitor.held);cases++;
 /* A real Full sample can sleep and keep EOC through same-epoch reclassification. */
 frame.voltage_uv=4332000;frame.current_out_ua=0;frame.charge_seconds=45;
 charger0=0xb0;charger1=3;
 b=qualified;
 b.termination=(struct lya_charge_termination){.tracking=1,.armed=1,.voltage_mv=4400,.last=45};
 boot_now=2000000000;
 lya_battery_poll(&b.poll.work);
 assert(b.status==POWER_SUPPLY_STATUS_FULL&&b.termination.done&&b.alarm_armed&&!monitor.held);cases++;
 struct lya_battery_power full=b;
 union power_supply_propval value;
 for(int check=0;check<14;check++) {
  b=full;boot_now=2000000000;frame.charge_seconds=45;frame.current_out_ua=0;charger0=0xb0;charger1=3;vbus=true;
  assert(!lya_battery_prepare(&dev)&&!lya_battery_source_sleep(&usb,b.source_epoch)&&!lya_battery_suspend(&dev)&&b.sleep_full);
  assert(!b.valid&&!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_ONLINE,&value)&&value.intval==1);
  boot_now=b.sleep_deadline;
  if(check==1)charger0=0xa0;  /* Autonomous transition, no DONE to preserve. */
  if(check==2)charger1=1;
  if(check==3)charger0=0xb8;
  if(check==4)epoch_state.epoch++;
  if(check==5)vbus_edge=true; /* Edge during the VBUS read. */
  if(check==6)boot_now+=2000000000LL;
  if(check==7)b.control_inhibit=true;
  if(check==8)assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_UNKNOWN,0));
  if(check==13)charger0=0xb4;
  previous_calls=control_calls;
  assert(lya_battery_resume(&dev)==(check==2?-ETIMEDOUT:0));
  bool expect_hold=check==0||check==3||(check>=9&&check<=12);
  assert(!!b.full_recheck_until==expect_hold&&control_calls==previous_calls+!expect_hold);
  assert(lya_battery_source_full_recheck(&usb,b.source_epoch)==expect_hold);
  lya_battery_complete(&dev);
  assert(mod_delay==(expect_hold?200:0));
  assert(!lya_battery_get_property(&usb,POWER_SUPPLY_PROP_ONLINE,&value)&&value.intval==(check!=4&&check!=5));
  if(!check) {
   assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,b.source_epoch));
   assert(!b.full_recheck_until&&b.full_rechecks==1&&control_calls==previous_calls&&mod_delay==0);
   frame.charge_seconds=53;
   lya_battery_poll(&b.poll.work);
   assert(b.status==POWER_SUPPLY_STATUS_FULL&&control_terminate&&control_input==470&&b.alarm_armed&&!b.pm_usb_online);
  } else if(check==3) {
   assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,b.source_epoch));
   frame.charge_seconds=53;frame.current_out_ua=41416;
   lya_battery_poll(&b.poll.work);
   assert(control_terminate&&b.termination.done&&b.status==POWER_SUPPLY_STATUS_NOT_CHARGING&&!b.alarm_armed);
   frame.charge_seconds=58;frame.current_out_ua=0;charger0=0xb0;
   lya_battery_poll(&b.poll.work);
   assert(control_terminate&&b.termination.done&&b.status==POWER_SUPPLY_STATUS_FULL&&b.alarm_armed);
  } else if(check==9) {
   boot_now=b.full_recheck_until;
   lya_battery_poll(&b.poll.work);
   assert(!b.full_recheck_until&&!b.source_allowed_ma&&!control_input&&!control_target);
  } else if(check==10) {
   assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_SDP,b.source_epoch));
   assert(!b.full_recheck_until&&!control_target&&!control_input&&!b.full_rechecks);
  } else if(check==11) {
   vbus_edge=true;
   assert(lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_DCP,b.source_epoch)==-ENOLINK);
   assert(!b.full_recheck_until&&!control_target&&!control_input&&!b.full_rechecks);
  } else if(check==12) {
   assert(!lya_battery_source_set(&usb,POWER_SUPPLY_USB_TYPE_UNKNOWN,0));
   assert(!b.full_recheck_until&&!control_input&&!control_target&&!b.full_rechecks);
  }
  epoch_state.epoch=full.source_epoch;
  cases++;
 }
 charger0=0x90;charger1=3;
 frame.voltage_uv=4100000;frame.current_out_ua=-100000;frame.charge_seconds=0;
 /* Missed wake/read failure must latch before disable can erase status. */
 for(int fault=0;fault<3;fault++) {
  b=qualified;boot_now=2000000000;
  assert(!lya_battery_prepare(&dev)&&!lya_battery_source_sleep(&usb,b.source_epoch)&&!lya_battery_suspend(&dev));
  if(fault==0)charger1=1;
  if(fault==1)charger_error=-EIO;
  if(fault==2)control_error=-EIO;
  assert(lya_battery_resume(&dev)==(fault==0?-ETIMEDOUT:-EIO)&&b.control_faulted&&!b.source_allowed_ma&&control_target==0);cases++;
  charger1=3;charger_error=control_error=0;
 }
 /* An alarm while awake queues a fresh poll; it performs no hardware I/O. */
 b=qualified;boot_now=b.sleep_deadline;before_pm_modified=modified;previous_calls=control_calls;
 lya_battery_alarm(&b.sleep_alarm,boot_now);
 assert(alarm_monitor.held&&modified==before_pm_modified+1&&control_calls==previous_calls);cases++;
 lya_battery_poll(&b.poll.work);assert(!alarm_monitor.held&&b.sleep_deadline==boot_now+8000000000LL);cases++;
 /* Fault/edge/late acquisition cannot extend a grant into sleep. */
 for(int bad=0;bad<4;bad++) {
  b=qualified;boot_now=2000000000;
  assert(!lya_battery_prepare(&dev)&&!lya_battery_source_sleep(&usb,b.source_epoch));
  if(bad==0)coul_error=-EIO;
  if(bad==1)control_edge=true;
  if(bad==2)coul_delay=9000000000LL;
  if(bad==3)control_error=-EIO;
  int ret=lya_battery_suspend(&dev);
  assert(ret==((bad==0||bad==3)?-EIO:0)&&!b.sleep_retained&&!b.source_allowed_ma&&!b.alarm_armed&&control_target==0);cases++;
  coul_error=0;control_error=0;coul_delay=0;epoch_state.epoch=qualified.source_epoch;
 }
 /* NTC still inhibits during a retained monitoring interval. */
 b=qualified;boot_now=2000000000;frame.temperature_millic=45000;
 assert(!lya_battery_prepare(&dev)&&!lya_battery_source_sleep(&usb,b.source_epoch)&&!lya_battery_suspend(&dev));
 assert(b.sleep_retained&&b.alarm_armed&&control_target==0);cases++;
 frame.temperature_millic=25000;
 b=qualified;assert(!lya_battery_prepare(&dev)&&!lya_battery_source_sleep(&usb,b.source_epoch));
 assert(!lya_battery_freeze(&dev)&&!b.sleep_retained&&!b.source_allowed_ma&&control_target==0);cases++;
 b=qualified;__pm_stay_awake(&alarm_monitor);lya_battery_cancel_poll(&b);
 assert(!b.alarm_armed&&!alarm_monitor.held&&control_target==0);cases++;
 before_pm_modified=modified;lya_battery_alarm(&b.sleep_alarm,boot_now);
 assert(modified==before_pm_modified&&!alarm_monitor.held);cases++;

 /* The preflight uses cached telemetry and keeps the ordinary grant intact. */
 b=qualified;b.sampled_at=jiffies;b.temperature_decic=250;b.sample.voltage_uv=3600000;
 previous_calls=control_calls;before_pm_coul=coul_calls;
 const struct lya_battery_power eligible=b;
 assert(lya_battery_source_fcp_ready(&usb,b.source_epoch));cases++;
 for(int blocked=0;blocked<9;blocked++) {
  b=eligible;unsigned int test_epoch=b.source_epoch;
  if(blocked==0)b.sample.voltage_uv=3199999;
  if(blocked==1)b.sample.voltage_uv=4380000;
  if(blocked==2)b.temperature_decic=119;
  if(blocked==3)b.temperature_decic=381;
  if(blocked==4)b.sampled_at=jiffies-10*HZ-1;
  if(blocked==5)b.valid=false;
  if(blocked==6)test_epoch++;
  if(blocked==7)b.termination.tracking=true;
  if(blocked==8)b.control_inhibit=true;
  assert(!lya_battery_source_fcp_ready(&usb,test_epoch));cases++;
 }
 assert(control_calls==previous_calls&&coul_calls==before_pm_coul);cases++;

 b=qualified;b.fcp.active=true;b.source_allowed_ma=1600;b.fcp_input_ma=0;
 frame.voltage_uv=3780000;b.control_current_ma=0;charger0=0xa0;
 const int fast_inputs[]={470,900,1200,1600};
 const int fast_currents[]={400,1000,2000,3000};
 for (unsigned i=0;i<sizeof(fast_inputs)/sizeof(fast_inputs[0]);i++) {
  assert(!lya_battery_refresh(&b)&&b.fcp.active&&b.fcp_input_ma==fast_inputs[i]);
  assert(control_target==fast_currents[i]&&b.control_current_ma==control_target);cases++;
 }
 assert(fcp_controls==4&&!fcp_stops);
 frame.temperature_millic=41000;
 assert(!lya_battery_refresh(&b)&&!b.fcp.active&&!b.fcp_input_ma&&!b.control_current_ma);
 assert(b.source_type==POWER_SUPPLY_USB_TYPE_UNKNOWN&&fcp_stops==1);cases++;
 printf("POWER_REFRESH_CASES=%u\n",cases);return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--configuration',type=Path)
    args=parser.parse_args()
    WORK.mkdir(parents=True,exist_ok=True)
    power_header=BASE/'keymint-kernel/include/linux/power_supply.h'
    enum_values={}
    for body in re.findall(r'enum\s*\{([^}]+)\}',power_header.read_text()):
        value=-1
        for entry in body.split(','):
            entry=entry.strip()
            if not entry:continue
            match=re.fullmatch(r'(POWER_SUPPLY_(?:STATUS|HEALTH)_\w+)(?:\s*=\s*(\d+))?',entry)
            if not match:continue
            value=int(match[2]) if match[2] else value+1
            enum_values[match[1]]=value
    for name,value in re.findall(r'#define (POWER_SUPPLY_(?:STATUS|HEALTH)_\w+) (\d+)',REFRESH_STUBS):
        assert enum_values[name]==int(value),(name,enum_values[name],value)
    manifest_path=BASE/'keymint-test-v38/kernel-inputs.json'
    snapshot_path=BASE/'keymint-test-v38-device/snapshot-index.json'
    manifest=json.loads(manifest_path.read_text());snapshot=json.loads(snapshot_path.read_text());overlays={}
    for name,digest in manifest['prepared_files'].items():
        key=str(Path('work/kernel-ack-6.18/keymint-kernel')/name)
        if key not in snapshot:continue
        if not (name.endswith(('.c','.h','.inc','.dts','.dtsi')) or name.endswith(('/Kconfig','/Makefile'))):continue
        item=snapshot[key];path=ROOT/item['path'];assert sha(path)==digest==item['sha256'];overlays[name]=path.read_bytes()
    state=ROOT/'work/touch-battery-port/model/battery-nv-capture.json'
    fragment,inputs,parameters=prepare(overlays,state)
    assert function(overlays['drivers/soc/hisilicon/lya-coul-observe.c'].decode(),'lya_coul_read_allowed')==function((FILES/'lya-coul-observe.c').read_text(),'lya_coul_read_allowed')
    assert fragment=='CONFIG_POWER_SUPPLY=y\nCONFIG_HUAWEI_LYA_BATTERY_POWER=y\n'
    objects=WORK/'objects';objects.mkdir(exist_ok=True)
    for name,data in overlays.items():
        if name.startswith('drivers/soc/hisilicon/') and name.endswith(('.c','.h','.inc')):
            (objects/Path(name).name).write_bytes(data)
    public=WORK/'kernel-include/linux';public.mkdir(parents=True,exist_ok=True)
    for name,data in overlays.items():
        if name.startswith('include/linux/'):(public/Path(name).name).write_bytes(data)
    compiles=[]
    for name in ('lya-coul-observe.c','lya-hi6523-observe.c','lya-battery-power.c'):
        path=objects/name;compiles.append(compile_object(path,path.with_suffix('.o'),'drivers/soc/hisilicon',
                                                       configuration=args.configuration,include_overrides=[public.parent]))
    diagnostic_compiled=b'diagnostic_charge_temperature' in (objects/'lya-battery-power.o').read_bytes()
    config_path=args.configuration or ROOT/'work/lya-wifi-private-build/.config'
    if args.configuration:
        assert diagnostic_compiled==('CONFIG_THERMAL_EMULATION=y' in config_path.read_text())
    if args.configuration:
        inputs.append(args.configuration.resolve())
    include=WORK/'include/linux';include.mkdir(parents=True,exist_ok=True)
    (include/'types.h').write_text('#pragma once\n#include <stdint.h>\n#include <stdbool.h>\ntypedef long long s64;typedef unsigned long long u64;typedef uint32_t u32;typedef uint16_t u16;typedef uint8_t u8;\n')
    (include/'errno.h').write_text('#define EINVAL 22\n#define ERANGE 34\n#define EIO 5\n#define EAGAIN 11\n#define ENODATA 61\n#define ETIMEDOUT 110\n#define EOPNOTSUPP 95\n#define ESHUTDOWN 108\n#define EBUSY 16\n#define ENOLINK 67\n')
    (include/'stddef.h').write_text('#include <stddef.h>\n')
    (include/'minmax.h').write_text('#define clamp_val(x,lo,hi) ((x)<(lo)?(lo):(x)>(hi)?(hi):(x))\n')
    (include/'math64.h').write_text('#include <linux/types.h>\nstatic inline s64 div_s64(s64 a,int b){return a/b;}\nstatic inline s64 div64_s64(s64 a,s64 b){return a/b;}\n')
    source=(FILES/'lya-battery-power.c').read_text()
    structure=re.search(r'struct lya_battery_power \{.*?\n};',source,re.S).group(0)
    src=WORK/'properties.c';src.write_text(PROPERTY_STUBS+structure+function(source,'lya_battery_source_valid')+function(source,'lya_battery_get_property')+PROPERTY_MAIN)
    command=['cc','-std=gnu11','-Wall','-Wextra','-Werror','-I'+str(include.parent),'-I'+str(FILES),
             '-fsanitize=address,undefined','-fno-sanitize-recover=undefined','-fno-omit-frame-pointer','-g',
             str(src),'-o',str(WORK/'properties')]
    subprocess.run(command,check=True)
    result=subprocess.run([str(WORK/'properties')],capture_output=True,text=True,check=True)
    assert result.stdout.strip()=='POWER_PROPERTY_CASES=37'
    property_cases=int(result.stdout.strip().split('=')[1])
    refresh_src=WORK/'refresh.c'
    fcp_link=re.search(r'struct lya_fcp_link \{.*?\n};',source,re.S).group(0)
    refresh_src.write_text('#define CONFIG_THERMAL_EMULATION 1\n'+PROPERTY_STUBS+structure+REFRESH_STUBS+fcp_link+
                          ''.join(function(source,n) for n in ['lya_battery_source_valid','lya_battery_source_revoke','lya_battery_fcp_link','lya_battery_stop_fcp','lya_battery_valid_done','lya_battery_full_can_sleep','lya_battery_full_recheck_pending','lya_battery_dcp_input_limit','lya_battery_sleep_candidate','lya_battery_sleep_ready','lya_battery_alarm','lya_battery_alarm_update','lya_battery_source_sleep','lya_battery_source_full_recheck','lya_battery_update_monitor','lya_battery_notify_locked','lya_battery_fcp_window','lya_battery_source_fcp_ready','lya_battery_fcp_step','lya_battery_refresh','lya_battery_poll'])+
                          function(source,'lya_battery_source_set')+function(source,'lya_battery_get_property')+function(source,'lya_battery_set_property')+function(source,'lya_battery_property_writeable')+
                          function(source,'lya_battery_prepare')+function(source,'lya_battery_complete')+
                          function(source,'lya_battery_suspend')+function(source,'lya_battery_resume')+function(source,'lya_battery_freeze')+
                          function(source,'lya_battery_cancel_poll')+function(source,'lya_battery_set_diagnostic_temperature')+REFRESH_MAIN)
    refresh_command=[str(refresh_src) if item==str(src) else str(WORK/'refresh') if item==str(WORK/'properties') else item
                     for item in command]
    refresh_command.insert(7,'-I'+str(objects))
    subprocess.run(refresh_command,check=True)
    refresh=subprocess.run([str(WORK/'refresh')],capture_output=True,text=True,check=True)
    assert refresh.stdout.startswith('POWER_REFRESH_CASES='), refresh.stdout
    refresh_cases=int(refresh.stdout.strip().split('=')[1])
    dt=WORK/'dt';dt.mkdir(exist_ok=True)
    for name,data in overlays.items():
        if name.endswith(('.dts','.dtsi')):(dt/Path(name).name).write_bytes(data)
    dtb=WORK/'battery-power.dtb'
    proc=subprocess.run([shutil.which('dtc'),'-I','dts','-O','dtb','-i',str(dt),'-o',str(dtb),
                         str(dt/'kirin980-lya-ufs-native.dts')],capture_output=True,text=True)
    (WORK/'dtc.log').write_text(proc.stdout+proc.stderr);assert proc.returncode==0,proc.stderr
    nodes=fdt_nodes(dtb.read_bytes());after=canonical_touch(nodes)
    if parameters.get('conservative_charge_control'):
        assert after[USB_NODE].pop('usb-psy-name')==b'lya-usb\0'
    before=canonical_touch(fdt_nodes((ROOT/'artifacts/kernel-ack-keymint-test-18b4ab1c3336/embedded.dtb').read_bytes()))
    assert set(after)-set(before)=={'/battery-power'}
    assert {n:p for n,p in after.items() if n!='/battery-power'}==before
    handles={int.from_bytes(p['phandle'],'big'):n for n,p in nodes.items() if 'phandle' in p}
    power=nodes['/battery-power']
    assert handles[int.from_bytes(power['hisilicon,coul'],'big')]=='/coul-observer'
    assert handles[int.from_bytes(power['hisilicon,charger'],'big')]=='/i2c@fdf0a000/charger@6b'
    for key,value in (('learned-full-microamp-hours',parameters['learned_full_uah']),
                      ('charge-cycles-hundredths',52),('design-capacity-microamp-hours',4200000),('termination-percent',97)):
        assert power['huawei,'+key]==struct.pack('>I',value)
    assert canonical_touch(verify_tree(nodes,parameters))==before
    invalid=0
    variants=[]
    for key in ('compatible','hisilicon,coul','hisilicon,charger',
                *('huawei,'+name for name,_ in PROPERTIES)):
        bad={name:dict(props) for name,props in nodes.items()}
        bad['/battery-power'][key]=b'wrong\0' if key=='compatible' else struct.pack('>I',0xffffffff)
        variants.append(bad)
    for key in ('status','unexpected'):
        bad={name:dict(props) for name,props in nodes.items()}
        bad['/battery-power'][key]=b'disabled\0';variants.append(bad)
    bad={name:dict(props) for name,props in nodes.items()};bad['/battery-power/extra']={};variants.append(bad)
    for bad in variants:
        try:verify_tree(bad,parameters)
        except (AssertionError,KeyError):invalid+=1
        else:raise AssertionError('Malformed battery consumer accepted')
    assert invalid==10
    psy_core=ROOT/'work/kernel-ack-6.18/keymint-kernel/drivers/power/supply/power_supply_core.c'
    notifier=function(psy_core.read_text(),'power_supply_changed')
    assert 'schedule_work(&psy->changed_work)' in notifier and 'get_property' not in notifier
    inputs.append(psy_core)
    usb_references=[ROOT/'work/kernel/source/drivers/usb/dwc3/hisi/dwc3-hisi.c',
                    ROOT/'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/drivers/usb/dwc3/hisi/hisi_usb_bc12.c',
                    ROOT/'work/reference/huawei-lya-harmony4/selected/Code_Opensource/kernel/drivers/usb/dwc3/hisi/dwc3-hisi.c']
    for reference in usb_references[:2]:
        sleep=re.search(r'bool sleep_allowed\(.*?\n}',reference.read_text(),re.S).group(0)
        assert 'CHARGER_TYPE_DCP' in sleep and 'CHARGER_TYPE_UNKNOWN' in sleep
        assert 'CHARGER_TYPE_SDP' not in sleep and 'CHARGER_TYPE_CDP' not in sleep
    # Both real-charger prepare paths remove VDP_SRC before PHY shutdown.
    old_usb, modern_usb = usb_references[0].read_text(), usb_references[2].read_text()
    assert 'hisi_bc_disable_vdp_src' in function(old_usb,'hisi_dwc3_prepare')
    assert 'hisi_dwc3_phy_shutdown' in function(old_usb,'hisi_dwc3_suspend')
    assert 'chip_usb_disable_vdp_src' in function(modern_usb,'dwc3_prepare')
    assert 'dwc3_suspend_process' in function(modern_usb,'dwc3_common_suspend')
    assert 'dwc3_phy_shutdown' in function(modern_usb,'dwc3_suspend_process')
    inputs.extend(usb_references)
    inputs.extend((Path(__file__).resolve(),power_header,ROOT/'scripts/ack_compile_object.py',ROOT/'scripts/import_lya_battery_lookup.py',
                   ROOT/'scripts/test_ack_touch_hardware.py',ROOT/'scripts/collect_lya_usb_reference.py',
                   manifest_path,snapshot_path,ROOT/'artifacts/kernel-ack-keymint-test-18b4ab1c3336/embedded.dtb',
                   ROOT/'work/android/frameworks/base/core/java/android/os/BatteryManager.java',
                   ROOT/'work/android/hardware/interfaces/health/aidl/android/hardware/health/HealthInfo.aidl'))
    provider_report=ROOT/'reports/kernel-ack-battery-provider-host.json';provider=json.loads(provider_report.read_text())
    for name,digest in provider['inputs'].items():assert sha(ROOT/name)==digest,name
    assert provider['coul_provider_cases']==30 and provider['charger_api_cases']==5
    inputs.append(provider_report)
    report={'status':'power_supply_units_errors_and_shared_provider_arm64_objects_host_verified',
            'hardware_tested':False,'kernel_link_tested':False,'android_health_verified':False,
            'diagnostic_charge_hook_compiled':diagnostic_compiled,
            'provider_error_paths_tested':True,'poll_refresh_paths_tested':True,
            'conservative_control_dt_selected':parameters.get('conservative_charge_control',False),
            'control_refresh_inhibit_fault_and_pm_paths_tested':True,
            'dcp_rtc_deadline_and_sleep_grant_models_tested':True,
            'huawei_dcp_prepare_removes_bias_before_phy_shutdown':True,
            'refresh_cases':refresh_cases,'refresh_command':refresh_command,'refresh_stdout':refresh.stdout,
            'property_cases':property_cases,'baseline_full_dt_unchanged':True,'parameters':parameters,
            'invalid_dt_variants_rejected':invalid,
            'dtb':{'path':str(dtb.relative_to(ROOT)),'sha256':sha(dtb)},
            'command':command,'stdout':result.stdout,'arm64_compiles':compiles,
            'patched_sources':{name:hashlib.sha256(data).hexdigest() for name,data in overlays.items()
                               if name.startswith('drivers/soc/hisilicon/') and name.endswith(('.c','.h','.inc'))},
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs}}
    report_name='ack-charging-power-host.json' if parameters.get('conservative_charge_control') else 'kernel-ack-battery-power-host.json'
    (ROOT/'reports'/report_name).write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout.strip());print(refresh.stdout.strip());print('THREE_ARM64_OBJECTS_AND_FULL_DT_CHECKED')


if __name__=='__main__':
    main()
