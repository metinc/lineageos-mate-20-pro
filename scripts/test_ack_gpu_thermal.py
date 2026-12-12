#!/usr/bin/env python3
"""Check actual GPU cooling callbacks, fixed votes, owner overlay and ARM64 APIs."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess

from ack_compile_object import compile_object
from ack_unified_thermal_overlay import (DEVFREQ_MAKEFILE, GPU_OPPS_MHZ, GPU_PATHS, IPA_OPTIONS,
                                         KERNEL, PANFROST_PATHS, PATHS, ROOT, prepare)
from collect_lya_usb_reference import fdt_nodes
from import_lya_battery_lookup import function

WORK = ROOT/'work/ack-gpu-thermal'
GPU = ROOT/'device/huawei/lya/ack/gpu'
FIXTURE = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stddef.h>
#include <stdio.h>
#define CONFIG_HUAWEI_LYA_GPU_THERMAL 1
#include "lya-gpu-vote.h"
#include "lya-gpu-thermal.h"
#define LYA_GPU_SHUTDOWN_MC 85000
#define LYA_GPU_START_LIMIT_MC 75000
#define LYA_GPU_FORCE_SHUTDOWN_MS 5000
#define HWPROT_ACT_SHUTDOWN 1
#define WRITE_ONCE(a,b) ((a)=(b))
#define READ_ONCE(a) (a)
#define msecs_to_jiffies(ms) (ms)
#define time_after_eq(a,b) ((long)((a)-(b))>=0)
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
struct clk_hw { int dummy; };
struct notifier_block { int dummy; };
struct cpufreq_policy { unsigned int related_cpus; int constraints; };
struct freq_qos_request { bool active; };
#define CPUFREQ_REMOVE_POLICY 2
#define NOTIFY_DONE 0
#define FREQ_QOS_MAX 1
struct lya_gpu_resources {
 void *sensor,*owner; int lock; bool faulted,clock_ready,enabled,thermal_limited;
 bool headroom_enabled,headroom_fallback,headroom_recover;
 bool stock_cooling,stock_smoothing,headroom_feedback;
 struct lya_gpu_headroom_feedback feedback;
 unsigned long headroom_recover_after;
 unsigned int headroom_recoveries;
 unsigned long cooling_state;
 unsigned int rate_khz,result_khz,requested_khz,max_khz,soft_cap_khz;
 struct clk_hw clock;
 bool cpu_budget_enabled;
 struct notifier_block cpu_budget_notifier;
 struct cpufreq_policy *cpu_budget_policy;
 struct freq_qos_request cpu_budget_request;
};
struct thermal_cooling_device {void *devdata;};
static int temperature=40000,sensor_error,vote_error,shutdowns,votes;
static unsigned int force_result;
static unsigned long jiffies;
static int lya_gpu_temperature_read(void *sensor,int *t) {
 (void)sensor;if(sensor_error)return sensor_error;*t=temperature;return 0;
}
static int lya_gpu_vote_set(void *owner,unsigned int khz,unsigned int *actual) {
 unsigned int encoded;(void)owner;assert(!lya_gpu_vote_encode(khz,&encoded));votes++;
 *actual=force_result ? force_result : (encoded&255)*16000;return vote_error;
}
static void mutex_lock(int *p){assert(!*p);*p=1;}
static void mutex_unlock(int *p){assert(*p);*p=0;}
static struct cpufreq_policy big_policy = { .related_cpus = 0xc0 };
static int cpu_temperature=63000,cpu_sensor_error,cpu_gets,cpu_puts,qos_adds,qos_removes;
static int lya_cpu_temperature_read(void *sensor,unsigned int id,int *t) {
 (void)sensor;assert(id==1);*t=cpu_temperature;return cpu_sensor_error;
}
static struct cpufreq_policy *cpufreq_cpu_get(unsigned int cpu) {
 assert(cpu==6);cpu_gets++;return &big_policy;
}
static void cpufreq_cpu_put(struct cpufreq_policy *policy) {
 assert(policy==&big_policy);cpu_puts++;
}
static unsigned int cpumask_weight(unsigned int mask) {return __builtin_popcount(mask);}
static bool cpumask_test_cpu(unsigned int cpu,unsigned int mask) {return mask&(1U<<cpu);}
static int freq_qos_add_request(int *constraints,struct freq_qos_request *req,int type,int cap) {
 assert(constraints==&big_policy.constraints&&type==FREQ_QOS_MAX&&cap==2112000);
 assert(!req->active);req->active=true;qos_adds++;return 1;
}
static int freq_qos_remove_request(struct freq_qos_request *req) {
 assert(req->active);req->active=false;qos_removes++;return 1;
}
static void __hw_protection_trigger(const char *reason,int delay,int action) {
 assert(reason&&delay==5000&&action==HWPROT_ACT_SHUTDOWN);shutdowns++;
}
'''
MAIN = r'''
int main(void) {
 unsigned int cases=0,encoded;unsigned long state;
 assert(!lya_gpu_cpu_budget(0,720000,62999));
 assert(lya_gpu_cpu_budget(0,720000,63000));
 assert(lya_gpu_cpu_budget(0,538000,63000));
 assert(!lya_gpu_cpu_budget(0,490000,70000));
 assert(lya_gpu_cpu_budget(1,490000,59001));
 assert(!lya_gpu_cpu_budget(1,490000,59000));
 assert(!lya_gpu_cpu_budget(1,415000,70000));
 struct lya_gpu_resources budget={.enabled=true,.requested_khz=720000};
 lya_gpu_update_cpu_budget(&budget);
 assert(!cpu_gets&&!qos_adds);
 budget.cpu_budget_enabled=true;
 lya_gpu_update_cpu_budget(&budget);
 lya_gpu_update_cpu_budget(&budget);
 assert(budget.cpu_budget_policy==&big_policy&&qos_adds==1&&cpu_gets==cpu_puts);
 budget.requested_khz=415000;
 lya_gpu_update_cpu_budget(&budget);
 assert(!budget.cpu_budget_policy&&qos_removes==1);
 budget.requested_khz=720000;
 lya_gpu_update_cpu_budget(&budget);
 cpu_sensor_error=-EIO;
 lya_gpu_update_cpu_budget(&budget);
 assert(!budget.cpu_budget_policy&&qos_removes==2);
 cpu_sensor_error=0;
 big_policy.related_cpus=0xf0;
 lya_gpu_update_cpu_budget(&budget);
 assert(!budget.cpu_budget_policy&&qos_adds==2&&cpu_gets==cpu_puts);
 big_policy.related_cpus=0xc0;
 lya_gpu_update_cpu_budget(&budget);
 lya_gpu_cpu_budget_policy_event(&budget.cpu_budget_notifier,CPUFREQ_REMOVE_POLICY,NULL);
 assert(budget.cpu_budget_policy==&big_policy);
 lya_gpu_cpu_budget_policy_event(&budget.cpu_budget_notifier,CPUFREQ_REMOVE_POLICY,&big_policy);
 assert(!budget.cpu_budget_policy&&qos_removes==3&&cpu_gets==cpu_puts);
 for(int t=-40000;t<=125000;t+=100) for(int previous=0;previous<2;previous++) {
  int limited=lya_gpu_thermal_limit(previous,t,LYA_GPU_DEFAULT_TRIP_MC);
  assert(limited==(t>=70000?1:t<=65000?0:previous));
  assert(lya_gpu_thermal_target(0,limited,0,490000)==(limited?139000:490000));
  assert(lya_gpu_thermal_target(1,limited,538000,644000)==139000);cases++;
 }
 assert(!lya_gpu_vote_encode(139000,&encoded)&&encoded==0xff0008);
 assert(!lya_gpu_vote_encode(208000,&encoded)&&encoded==0xff000d);
 for(unsigned i=0;i<sizeof(lya_gpu_opps_khz)/sizeof(lya_gpu_opps_khz[0]);i++) {
  unsigned int khz=lya_gpu_opps_khz[i];
  assert(!lya_gpu_vote_encode(khz,&encoded)&&encoded==(0xff0000|(khz/16000)));
 }
 unsigned int invalid[]={0,138999,139001,207999,208001,490001,720001,~0U};
 for(unsigned i=0;i<sizeof(invalid)/sizeof(invalid[0]);i++) assert(lya_gpu_vote_encode(invalid[i],&encoded)==-ERANGE);
 assert(lya_gpu_vote_encode(139000,0)==-EINVAL);
 struct lya_gpu_resources r={.requested_khz=490000};struct thermal_cooling_device c={&r};
 assert(!lya_gpu_cooling_max(&c,&state)&&state==1);
 assert(!lya_gpu_cooling_set(&c,1)&&r.cooling_state==1&&!votes);
 assert(!lya_gpu_cooling_get(&c,&state)&&state==1);
 assert(lya_gpu_cooling_set(&c,2)==-EINVAL&&!shutdowns&&!votes);
 r.clock_ready=true;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000&&r.result_khz==480000&&votes==1);
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000&&r.result_khz==128000&&votes==2);
 temperature=70000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.thermal_limited&&r.rate_khz==139000);
 temperature=68000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.thermal_limited&&r.rate_khz==139000);
 temperature=65000;
 assert(!lya_gpu_cooling_set(&c,0)&&!r.thermal_limited&&r.rate_khz==490000);
 temperature=85000;
 assert(lya_gpu_cooling_set(&c,0)==-EOVERFLOW&&r.faulted&&shutdowns==1&&!r.lock);
 r.faulted=false;temperature=40000;sensor_error=-EIO;
 assert(lya_gpu_cooling_set(&c,0)==-EIO&&r.faulted&&shutdowns==2);
 r.faulted=false;sensor_error=0;vote_error=-EIO;
 assert(lya_gpu_cooling_set(&c,1)==-EIO&&r.faulted&&shutdowns==3);
 r.faulted=false;vote_error=0;force_result=208000;
 assert(lya_gpu_cooling_set(&c,1)==-EBUSY&&r.faulted&&shutdowns==4);
 assert(lya_gpu_cooling_set(&c,0)==-EIO&&r.faulted&&shutdowns==5);
 r=(struct lya_gpu_resources){.requested_khz=139000,.max_khz=490000,
                             .clock_ready=true,.enabled=true};
 force_result=0;
 assert(lya_gpu_clock_set_rate(&r.clock,538000000,0)==-EINVAL);
 assert(!lya_gpu_clock_set_rate(&r.clock,490000000,0)&&r.rate_khz==490000);
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000);
 assert(!lya_gpu_clock_set_rate(&r.clock,415000000,0)&&r.rate_khz==139000);
 assert(r.requested_khz==415000);
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000);
 vote_error=-EIO;
 assert(lya_gpu_clock_set_rate(&r.clock,490000000,0)==-EIO&&r.faulted&&shutdowns==6);
 assert(r.requested_khz==415000);
 r=(struct lya_gpu_resources){.requested_khz=139000,.max_khz=644000,
                             .clock_ready=true,.enabled=true};
 vote_error=0;
 temperature=59999;
 assert(!lya_gpu_clock_set_rate(&r.clock,644000000,0)&&r.rate_khz==644000);
 assert(r.soft_cap_khz==0);
 temperature=60000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000&&r.result_khz==528000);
 temperature=65000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000&&r.result_khz==480000);
 temperature=67999;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000);
 temperature=68000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000&&r.result_khz==400000);
 temperature=66001;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000);
 temperature=66000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000);
 temperature=68000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000);
 temperature=70000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==139000&&r.thermal_limited);
 temperature=65001;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==139000&&r.thermal_limited);
 temperature=65000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000&&!r.thermal_limited);
 temperature=61001;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000);
 temperature=61000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000);
 assert(!lya_gpu_clock_set_rate(&r.clock,415000000,0)&&r.rate_khz==415000);
 assert(!lya_gpu_clock_set_rate(&r.clock,644000000,0)&&r.rate_khz==538000);
 temperature=56001;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000);
 temperature=56000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==644000&&r.soft_cap_khz==0);
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000);
 assert(r.requested_khz==644000);

 assert(lya_gpu_headroom_cap(0,59999)==0);
 assert(lya_gpu_headroom_cap(0,60000)==682000);
 assert(lya_gpu_headroom_cap(682000,59000)==682000);
 assert(lya_gpu_headroom_cap(682000,58999)==0);
 assert(lya_gpu_headroom_cap(682000,62000)==644000);
 assert(lya_gpu_headroom_cap(644000,60999)==682000);
 assert(lya_gpu_headroom_cap(644000,65000)==586000);
 assert(lya_gpu_headroom_cap(586000,63999)==644000);
 assert(lya_gpu_headroom_cap(586000,67000)==538000);
 assert(lya_gpu_headroom_cap(538000,65999)==586000);
 assert(lya_gpu_headroom_cap(538000,68000)==490000);
 assert(lya_gpu_headroom_cap(490000,66999)==586000);
 assert(lya_gpu_headroom_cap(490000,69000)==415000);
 assert(lya_gpu_headroom_cap(415000,68000)==415000);
 assert(lya_gpu_headroom_cap(415000,67999)==538000);
 assert(lya_gpu_thermal_poll_ms(0,720000)==1000);
 assert(lya_gpu_thermal_poll_ms(1,415000)==1000);
 assert(lya_gpu_thermal_poll_ms(1,490000)==200);

 r=(struct lya_gpu_resources){.requested_khz=139000,.max_khz=720000,
                            .clock_ready=true,.enabled=true,.headroom_enabled=true};
 temperature=60000;
 assert(!lya_gpu_clock_set_rate(&r.clock,720000000,0)&&r.rate_khz==682000);
 temperature=65000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==586000&&!r.headroom_fallback);
 temperature=68000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000&&!r.headroom_fallback);
 temperature=69000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000&&!r.headroom_fallback);
 temperature=70000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==139000&&r.headroom_fallback);
 temperature=65000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000&&r.headroom_fallback);
 r.headroom_fallback=false;
 temperature=66000;
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000&&r.headroom_fallback);
 temperature=85000;
 assert(lya_gpu_cooling_set(&c,0)==-EOVERFLOW&&r.faulted&&shutdowns==7);

 r=(struct lya_gpu_resources){.requested_khz=720000,.max_khz=720000,.clock_ready=true,
                            .enabled=true,.headroom_enabled=true,.headroom_recover=true};
 jiffies=100;
 temperature=67000;
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000&&r.headroom_fallback);
 assert(!r.headroom_recover_after);
 assert(!lya_gpu_cooling_set(&c,0)&&r.headroom_recover_after==2100&&r.headroom_fallback);
 jiffies=2099;
 assert(!lya_gpu_cooling_set(&c,0)&&r.headroom_fallback);
 temperature=68000;
 jiffies=2100;
 assert(!lya_gpu_cooling_set(&c,0)&&!r.headroom_recover_after&&r.headroom_fallback);
 temperature=67000;
 jiffies=3000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.headroom_recover_after==5000&&r.headroom_fallback);
 jiffies=5000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000&&!r.headroom_fallback);
 assert(!r.headroom_recover_after&&r.headroom_recoveries==1);
 temperature=70000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==139000&&r.headroom_fallback);
 temperature=67000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==139000&&!r.headroom_recover_after);
 temperature=65000;
 jiffies=~0UL-1000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.headroom_recover_after==999);
 jiffies=998;
 assert(!lya_gpu_cooling_set(&c,0)&&r.headroom_fallback&&r.headroom_recoveries==1);
 jiffies=999;
 assert(!lya_gpu_cooling_set(&c,0)&&!r.headroom_fallback&&r.headroom_recoveries==2);
 r.enabled=false;
 r.headroom_fallback=true;
 assert(!lya_gpu_cooling_set(&c,0)&&!r.headroom_recover_after&&r.headroom_fallback);

 r=(struct lya_gpu_resources){.requested_khz=720000,.max_khz=720000,.clock_ready=true,
                            .enabled=true,.headroom_enabled=true,.headroom_recover=true,
                            .headroom_feedback=true};
 jiffies=100;
 temperature=65000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==586000);cases++;
 jiffies=180;
 temperature=69000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000);cases++;
 temperature=67000;
 jiffies=979;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000);cases++;
 jiffies=980;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000&&r.feedback.raises==1);cases++;
 jiffies=1780;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000&&r.feedback.raises==2);cases++;
 temperature=68000;
 jiffies=1800;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000);cases++;
 jiffies=2600;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==415000&&r.feedback.reductions==1);cases++;
 temperature=70000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==139000&&r.headroom_fallback);cases++;
 assert(!r.feedback.reviewed_mc&&r.feedback.raises==2);cases++;
 temperature=65000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.headroom_recover_after==4600);cases++;
 jiffies=4600;
 assert(!lya_gpu_cooling_set(&c,0)&&!r.headroom_fallback&&r.headroom_recoveries==1);cases++;
 temperature=67000;
 assert(!lya_gpu_clock_set_rate(&r.clock,415000000,0)&&r.rate_khz==415000&&!r.feedback.reviewed_mc);cases++;
 jiffies=~0UL-399;
 assert(!lya_gpu_clock_set_rate(&r.clock,720000000,0)&&r.rate_khz==490000);cases++;
 jiffies=399;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==490000);cases++;
 jiffies=400;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000);cases++;
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000&&r.headroom_fallback);cases++;
 temperature=85000;
 assert(lya_gpu_cooling_set(&c,0)==-EOVERFLOW&&r.faulted&&shutdowns==8);cases++;
 assert(!r.lock);
 r=(struct lya_gpu_resources){.requested_khz=720000,.max_khz=720000,
                             .clock_ready=true,.enabled=true,.stock_cooling=true};
 temperature=79999;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==720000);
 temperature=80000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==682000);
 temperature=81000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==586000);
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000);
 temperature=82000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.thermal_limited&&r.rate_khz==139000);
 temperature=77001;
 assert(!lya_gpu_cooling_set(&c,0)&&r.thermal_limited&&r.rate_khz==139000);
 temperature=77000;
 assert(!lya_gpu_cooling_set(&c,0)&&!r.thermal_limited&&r.rate_khz==720000);
 temperature=85000;
 assert(lya_gpu_cooling_set(&c,0)==-EOVERFLOW&&r.faulted&&!r.lock);
 r=(struct lya_gpu_resources){.requested_khz=720000,.max_khz=720000,
                             .clock_ready=true,.enabled=true,.stock_cooling=true,
                             .stock_smoothing=true};
 temperature=77999;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==720000);
 temperature=78000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==682000);
 temperature=77999;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==682000);
 temperature=76000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==720000);
 temperature=79000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==644000);
 temperature=78000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==644000);
 temperature=81000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000);
 temperature=79001;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==538000);
 temperature=79000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.rate_khz==644000);
 temperature=82000;
 assert(!lya_gpu_cooling_set(&c,0)&&r.thermal_limited&&r.rate_khz==139000);
 temperature=77001;
 assert(!lya_gpu_cooling_set(&c,0)&&r.thermal_limited&&r.rate_khz==139000);
 temperature=77000;
 assert(!lya_gpu_cooling_set(&c,0)&&!r.thermal_limited&&r.rate_khz==682000);
 assert(!lya_gpu_cooling_set(&c,1)&&r.rate_khz==139000);
 temperature=85000;
 assert(lya_gpu_cooling_set(&c,0)==-EOVERFLOW&&r.faulted&&!r.lock);
 printf("GPU_THERMAL_POLICY_CASES=%u\nGPU_COOLING_CALLBACKS_PASS\n",cases);
 return 0;
}
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compile_tree(overlays, name):
    tree = WORK/name
    for path, data in overlays.items():
        dest = tree/path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    dt = subprocess.run(['dtc', '-I', 'dts', '-O', 'dtb',
                         '-i', str(tree/'arch/arm64/boot/dts/hisilicon'),
                         '-i', str(KERNEL/'arch/arm64/boot/dts/hisilicon'),
                         '-o', str(WORK/(name+'.dtb')), str(tree/PATHS[-1])],
                        capture_output=True, text=True)
    (WORK/(name+'.log')).write_text(dt.stdout+dt.stderr)
    assert dt.returncode == 0, dt.stderr
    return fdt_nodes((WORK/(name+'.dtb')).read_bytes())


def check_stock_ipa(overlays, base):
    trial = overlays.copy()
    cpu_trial = overlays.copy()
    smoothing_trial = overlays.copy()
    overlays = overlays.copy()
    fragment, inputs = prepare(overlays, gpu=True, gpu_max_mhz=720, stock_ipa=True)
    assert all(f'CONFIG_{option}=y\n' in fragment for option in IPA_OPTIONS)
    nodes = compile_tree(overlays, 'stock-ipa')
    for sensor, name in enumerate(('usb_port', 'charger', 'rfboard', 'ir', 'shell_frame'), 7):
        zone = '/thermal-zones/'+name
        assert zone not in base
        assert nodes[zone]['thermal-sensors'] == nodes['/lya-thermal']['phandle'] + struct.pack('>I', sensor)
        assert nodes[zone]['polling-delay'] == nodes[zone]['polling-delay-passive'] == bytes(4)
        assert not any(path.startswith(zone+'/') for path in nodes)
    expected_tables = {
        '/lya-cpu-opp-0': (11, 30_000, 135_000),
        '/lya-cpu-opp-1': (12, 118_000, 542_000),
        '/lya-cpu-opp-2': (13, 306_000, 1_226_000),
        '/opp-table-gpu': (11, 239_000, 2_625_000),
    }
    for table, (count, minimum, maximum) in expected_tables.items():
        points = sorted((p['opp-hz'], struct.unpack('>I', p['opp-microwatt'])[0])
                        for k, p in nodes.items() if k.startswith(table+'/opp-'))
        assert len(points) == count and points[0][1] == minimum and points[-1][1] == maximum
        assert all(low[1] < high[1] for low, high in zip(points, points[1:]))
        assert all('opp-microvolt' not in p for k, p in nodes.items() if k.startswith(table+'/opp-'))
    actors = [nodes[name]['phandle'] + struct.pack('>II', 0xffffffff, 0xffffffff)
              for name in ('/cpus/cpu@0', '/cpus/cpu@400', '/cpus/cpu@600', '/gpu@e82c0000')]
    for name, sensor, start, target in (('soc_thermal', 5, 55000, 80000), ('board_thermal', 6, 30000, 75000)):
        zone = '/thermal-zones/'+name
        assert nodes[zone]['thermal-sensors'] == nodes['/lya-thermal']['phandle'] + struct.pack('>I', sensor)
        for key, value in (('sustainable-power', 4500), ('polling-delay', 200), ('polling-delay-passive', 50)):
            assert nodes[zone][key] == struct.pack('>I', value)
        assert nodes[zone+'/trips/activation']['temperature'] == struct.pack('>I', start)
        assert nodes[zone+'/trips/target']['temperature'] == struct.pack('>I', target)
        mapping = nodes[zone+'/cooling-maps/actors']
        assert mapping['trip'] == nodes[zone+'/trips/target']['phandle']
        assert mapping['cooling-device'] == b''.join(actors)
        assert mapping['contribution'] == struct.pack('>I', 1024)
    for path, props in base.items():
        if path.startswith('/thermal-zones/'):
            assert nodes[path] == props, path
    prepare(trial, gpu=True, gpu_max_mhz=720, stock_ipa=True, stock_gpu_cooling=True)
    candidate = compile_tree(trial, 'stock-gpu-cooling')
    gpu_path = '/lya-gpu-power'
    assert candidate[gpu_path]['huawei,stock-gpu-cooling'] == b''
    gpu_cells = candidate[gpu_path]['phandle'] + struct.pack('>II', 0, 1)
    for zone, passive, critical in (('cluster0', 70000, 105000), ('cluster1', 70000, 105000),
                                    ('gpu', 82000, 85000), ('battery', 42000, None)):
        path = '/thermal-zones/' + zone
        assert candidate[path + '/trips/passive']['temperature'] == struct.pack('>I', passive)
        if critical:
            assert candidate[path + '/trips/critical']['temperature'] == struct.pack('>I', critical)
        gpu_trip = 'passive'
        if zone.startswith('cluster'):
            gpu_trip = 'gpu-passive'
            trip = candidate[path + '/trips/' + gpu_trip]
            assert trip['temperature'] == struct.pack('>I', 80000)
            assert trip['hysteresis'] == struct.pack('>I', 5000)
            cpu_map = candidate[path + '/cooling-maps/all-cpu-domains']
            assert cpu_map['trip'] == candidate[path + '/trips/passive']['phandle']
            cpu_cells = [candidate['/cpus/cpu@' + cpu]['phandle'] + struct.pack('>II', 0xffffffff, 0xffffffff)
                         for cpu in ('0', '400', '600')]
            assert cpu_map['cooling-device'] == b''.join(cpu_cells)
        gpu_map = candidate[path + '/cooling-maps/gpu-frequency']
        assert gpu_map['trip'] == candidate[path + '/trips/' + gpu_trip]['phandle']
        assert gpu_map['cooling-device'] == gpu_cells
    _, cpu_inputs = prepare(cpu_trial, gpu=True, gpu_max_mhz=720, stock_ipa=True,
                            stock_gpu_cooling=True, stock_cpu_cooling=True)
    cpu_nodes = compile_tree(cpu_trial, 'stock-cpu-cooling')
    expected = {path: props.copy() for path, props in candidate.items()}
    expected['/lya-cpu-vote-clock']['huawei,stock-cpu-cooling'] = b''
    for zone in ('cluster0', 'cluster1'):
        path = '/thermal-zones/' + zone
        cpus = [cpu_nodes['/cpus/cpu@' + cpu]['phandle'] for cpu in ('0', '400', '600')]
        path_map = path + '/cooling-maps/'
        expected[path_map + 'all-cpu-domains']['cooling-device'] = b''.join(
            phandle + struct.pack('>II', 0, 1) for phandle in cpus)
        expected[path_map + 'cpu-fallback'] = {
            'trip': cpu_nodes[path + '/trips/gpu-passive']['phandle'],
            'cooling-device': b''.join(phandle + struct.pack('>II', state, state)
                                       for phandle, state in zip(cpus, (10, 11, 12))),
        }
    assert cpu_nodes == expected
    inputs.extend(p for p in cpu_inputs if p not in inputs)
    prepare(smoothing_trial, gpu=True, gpu_max_mhz=720, stock_ipa=True,
            stock_gpu_cooling=True, stock_cpu_cooling=True, stock_gpu_smoothing=True)
    expected[gpu_path]['huawei,stock-gpu-smoothing'] = b''
    assert compile_tree(smoothing_trial, 'stock-gpu-smoothing') == expected
    return inputs


def check_scene_aware(config, original):
    source = GPU/'governor_lya_scene_aware.c'
    text = source.read_text()
    overlays = original.copy()
    makefile = (KERNEL/DEVFREQ_MAKEFILE).read_bytes()
    overlays[DEVFREQ_MAKEFILE] = makefile
    prepare(overlays, gpu=True, gpu_max_mhz=720, scene_aware=True)
    assert overlays['drivers/devfreq/'+source.name] == source.read_bytes()
    assert overlays[DEVFREQ_MAKEFILE] == makefile+b'\nobj-y += governor_lya_scene_aware.o\n'
    definitions = '\n'.join(re.findall(r'^#define LYA_SCENE_[^\n]+', text, re.M))
    history = re.search(r'struct lya_scene_history \{.*?\n\};', text, re.S)[0]
    request = re.search(r'static unsigned long lya_scene_request\(.*?\n\}', text, re.S)[0]
    stub = '''#include <assert.h>
#include <stdint.h>
#include <stdio.h>
typedef uint64_t u64;
#define min(a, b) ((a) < (b) ? (a) : (b))
#define max(a, b) ((a) > (b) ? (a) : (b))
#define div_u64(a, b) ((a) / (b))
static u64 mul_u64_u64_div_u64(u64 a, u64 b, u64 divisor)
{
    return (__uint128_t)a * b / divisor;
}
struct devfreq_dev_status {
    unsigned long current_frequency, busy_time, total_time;
};
'''
    main = '''
int main(void)
{
    struct lya_scene_history history = {0};
    struct devfreq_dev_status status = {0};
    const unsigned long frequencies[] = {139000000, 277000000, 490000000, 644000000, 720000000};
    unsigned long samples[500];

    assert(lya_scene_request(&history, &status) == 277000000 && !history.count);
    for (unsigned int i = 0; i < 500; i++) {
        unsigned long current = frequencies[(i * 13 + i / 21) % 5];
        unsigned int busy = (i * 17 + 85) % 109;
        unsigned int util = busy > 100 ? 100 : busy;
        unsigned long expected = current;

        status = (struct devfreq_dev_status){current, busy, 100};
        samples[i] = current * util;
        if (i >= 9) {
            unsigned long aggregate = 0;
            unsigned int threshold = current <= 208000000 ? 80 : current <= 586000000 ? 90 : 98;

            for (unsigned int j = i - 9; j <= i; j++)
                aggregate += samples[j];
            expected = (aggregate / 10) / threshold;
        }
        if (util > 85 && expected < 277000000)
            expected = 277000000;
        assert(lya_scene_request(&history, &status) == expected);
    }
    printf("LYA_SCENE_AWARE_CASES=501\\n");
}
'''
    fixture = WORK/'scene-aware.c'
    fixture.write_text(stub+definitions+'\n'+history+'\n'+request+main)
    binary = WORK/'scene-aware'
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                    str(fixture), '-o', str(binary)], check=True)
    result = subprocess.run([str(binary)], check=True, capture_output=True, text=True)
    assert result.stdout.strip() == 'LYA_SCENE_AWARE_CASES=501'
    compiled = compile_object(source, WORK/'governor_lya_scene_aware.o', 'drivers/devfreq', configuration=config)
    return source, {'simulated_samples': 501, 'arm64': compiled}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stock-ipa', action='store_true',
                        help='Also validate the power allocator against the captured EMUI 9 device tree')
    parser.add_argument('--scene-aware', action='store_true', help='Also check the stock scene 0 governor')
    args = parser.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    original = {name: (KERNEL/name).read_bytes() for name in PATHS+GPU_PATHS+PANFROST_PATHS}
    overlays = original.copy()
    fragment, inputs = prepare(overlays, diagnostic=True, gpu=True, gpu_max_mhz=490)
    assert 'CONFIG_HUAWEI_LYA_GPU_THERMAL=y' in fragment
    assert DEVFREQ_MAKEFILE not in overlays
    source = (GPU/'lya-gpu-resources.c').read_text()
    names = ('lya_gpu_release_cpu_budget', 'lya_gpu_cpu_budget_policy_event', 'lya_gpu_update_cpu_budget',
             'lya_gpu_update_headroom', 'lya_gpu_check_temperature', 'lya_gpu_apply_vote',
             'lya_gpu_clock_set_rate', 'lya_gpu_cooling_max',
             'lya_gpu_cooling_get', 'lya_gpu_cooling_set')
    test = WORK/'callbacks.c'
    test.write_text(FIXTURE+'\n'.join(function(source, name) for name in names)+MAIN)
    command = ['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
               '-fsanitize=address,undefined', '-fno-sanitize-recover=undefined', '-I'+str(GPU),
               str(test), '-o', str(WORK/'callbacks')]
    subprocess.run(command, check=True)
    result = subprocess.run([str(WORK/'callbacks')], check=True, capture_output=True, text=True)
    assert 'GPU_COOLING_CALLBACKS_PASS' in result.stdout
    # Compile modified owner and consumer without modifying retained sources.
    tree = WORK/'overlay'
    nodes = compile_tree(overlays, tree.name)
    config = ROOT/'work/lya-wifi-private-build/.config'
    compiled = {}
    for name in ('lya-gpu-resources', 'lya-usb-voltage'):
        path = tree/('drivers/soc/hisilicon/'+name+'.c')
        item = compile_object(path, WORK/(name+'.o'), 'drivers/soc/hisilicon', configuration=config,
                              include_overrides=(tree/'include',))
        item['command'].append('-DCONFIG_HUAWEI_LYA_GPU_THERMAL=1')
        subprocess.run(item['command'], cwd=item['cwd'], capture_output=True, check=True)
        item['object_sha256'] = sha(WORK/(name+'.o'))
        item['isolated_macro_overrides'] = ['-DCONFIG_HUAWEI_LYA_GPU_THERMAL=1']
        compiled[name] = item
    gpu_source = overlays[GPU_PATHS[0]].decode()
    assert 'if (!lya_gpu_diag_probe_allowed(dev))\n\t\treturn -EPROBE_DEFER;' in gpu_source
    cpu_id = 0
    for cluster, (count, weight) in enumerate(((4, 446), (2, 995), (2, 1000))):
        for core in range(count):
            entry = nodes[f'/cpus/cpu-map/cluster{cluster}/core{core}']
            cpu = nodes[f'/cpus/cpu@{cpu_id * 0x100:x}']
            assert entry['cpu'] == cpu['phandle']
            assert cpu['capacity-dmips-mhz'] == struct.pack('>I', weight)
            cpu_id += 1
    gpu = nodes['/lya-gpu-power']
    assert gpu['#cooling-cells'] == struct.pack('>I', 2)
    assert gpu['huawei,max-gpu-opp-khz'] == struct.pack('>I', 490000)
    assert nodes['/gpu@e82c0000']['operating-points-v2'] == nodes['/opp-table-gpu']['phandle']
    rates = [struct.unpack('>Q', props['opp-hz'])[0] for name, props in nodes.items()
             if name.startswith('/opp-table-gpu/opp-')]
    reference = json.loads((ROOT/'reports/ack-gpu-208-reference.json').read_text())
    assert [khz for khz, _ in reference['emui9_live_dtb']['gpu_opps_khz_microvolts']] == [
        mhz * 1000 for mhz in GPU_OPPS_MHZ]
    assert rates == [mhz * 1_000_000 for mhz in GPU_OPPS_MHZ if mhz <= 490]
    for zone in ('cluster0', 'cluster1', 'gpu', 'battery'):
        value = nodes['/thermal-zones/'+zone+'/cooling-maps/gpu-frequency']['cooling-device']
        assert value == gpu['phandle']+struct.pack('>II', 0, 1)
    if args.stock_ipa:
        inputs.extend(check_stock_ipa(original, nodes))
    inputs.extend((Path(__file__).resolve(), ROOT/'scripts/ack_compile_object.py', config))
    report = {'status': 'gpu_cooling_callbacks_faults_votes_dt_and_arm64_host_verified',
              'hardware_tested': False, 'enabled_kernel_link_tested': False,
              'thermal_policy_cases': 3319, 'gpu_probe_gate_preserved': True,
              'headroom_recovery_checked': True,
              'headroom_feedback_checked': True,
              'votes_khz': [mhz * 1000 for mhz in GPU_OPPS_MHZ], 'voltage_control_added': False,
              'stock_ipa_four_actors_both_zones_and_47_opp_powers': args.stock_ipa,
              'command': command, 'stdout': result.stdout, 'arm64': compiled,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs}}
    if args.scene_aware:
        source, report['stock_scene_aware'] = check_scene_aware(config, original)
        report['inputs'][str(source.relative_to(ROOT))] = sha(source)
        print('LYA_SCENE_AWARE_501_SAMPLES_AND_ARM64_PASS')
    (ROOT/'reports/ack-gpu-thermal-host.json').write_text(json.dumps(report, indent=2)+'\n')
    print(result.stdout.strip())
    print('GPU_THERMAL_DT_AND_ARM64_API_CHECKS_PASS')


if __name__ == '__main__':
    main()
