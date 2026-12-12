#!/usr/bin/env python3
"""Exercise the actual guard sampling function with mocked sensors and votes."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT/'device/huawei/lya/ack/cpufreq/lya-cpu-vote-clock.c').read_text()
start = source.index('static int lya_guard_sample(')
end = source.index('\nstatic unsigned long lya_guard_delay(', start)
function = source[start:end]
fixture = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stddef.h>
#include "lya-cpu-vote-guard.h"
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
struct lya_cpu_vote_state { void *sensor, *owner; struct lya_cpu_vote_guard guard; unsigned int desired_khz[3]; };
static int temperatures[2], errors[2], fail_domain, calls;
static unsigned int domains[3], votes[3];
static int lya_cpu_temperature_read(void *s, unsigned int id, int *out) {
 (void)s; *out=temperatures[id]; return errors[id];
}
static int lya_cpu_vote_set(void *owner, unsigned int id, unsigned int khz) {
 (void)owner; domains[calls]=id; votes[calls++]=khz; return (int)id==fail_domain ? -5 : 0;
}
'''+function+r'''
static void reset(void) { calls=0; fail_domain=-1; errors[0]=errors[1]=0; }
int main(void) {
 struct lya_cpu_vote_state s={.desired_khz={1613000,1671000,2304000}}; bool shutdown=false; int result;
 reset(); temperatures[0]=40000; temperatures[1]=45000;
 result=lya_guard_sample(&s,&shutdown); assert(result==0 && !shutdown && !s.guard.limited && calls==0);
 reset(); temperatures[1]=75000;
 result=lya_guard_sample(&s,&shutdown); assert(result==0 && !shutdown && s.guard.limited && calls==3);
 assert(domains[0]==0 && votes[0]==830000 && domains[1]==1 && votes[1]==826000 && domains[2]==2 && votes[2]==1460000);
 reset(); temperatures[1]=71000;
 result=lya_guard_sample(&s,&shutdown); assert(result==0 && s.guard.limited && calls==3);
 reset(); temperatures[1]=69000;
 result=lya_guard_sample(&s,&shutdown); assert(result==0 && !s.guard.limited && calls==3);
 assert(votes[0]==1613000 && votes[1]==1671000 && votes[2]==2304000);
 reset(); errors[0]=-1;
 result=lya_guard_sample(&s,&shutdown); assert(result==0 && s.guard.limited && calls==3);
 reset(); temperatures[0]=105000;
 result=lya_guard_sample(&s,&shutdown); assert(result==0 && shutdown && s.guard.limited && calls==3);
 reset(); temperatures[0]=80000; fail_domain=1;
 result=lya_guard_sample(&s,&shutdown); assert(result==-5 && s.guard.limited && calls==2);

 s=(struct lya_cpu_vote_state){.guard={.stock_cooling=1},.desired_khz={1805000,1306000,2600000}};
 reset(); temperatures[0]=74999; temperatures[1]=74000;
 assert(!lya_guard_sample(&s,&shutdown) && !shutdown && !calls);
 reset(); temperatures[1]=75000;
 assert(!lya_guard_sample(&s,&shutdown) && s.guard.limited==LYA_CPU_VOTE_WARM);
 assert(calls==3 && votes[0]==1613000 && votes[1]==1306000 && votes[2]==2304000);
 reset(); temperatures[1]=80000;
 assert(!lya_guard_sample(&s,&shutdown) && s.guard.limited==LYA_CPU_VOTE_MINIMUM);
 assert(calls==3 && votes[0]==830000 && votes[1]==826000 && votes[2]==1460000);
 reset(); temperatures[1]=77000;
 assert(!lya_guard_sample(&s,&shutdown) && s.guard.limited==LYA_CPU_VOTE_MINIMUM);
 reset(); temperatures[1]=76999;
 assert(!lya_guard_sample(&s,&shutdown) && s.guard.limited==LYA_CPU_VOTE_WARM);
 reset(); temperatures[0]=73000; temperatures[1]=72999;
 assert(!lya_guard_sample(&s,&shutdown) && s.guard.limited==LYA_CPU_VOTE_WARM);
 reset(); temperatures[0]=72999;
 assert(!lya_guard_sample(&s,&shutdown) && !s.guard.limited);
 assert(calls==3 && votes[0]==1805000 && votes[1]==1306000 && votes[2]==2600000);
 reset(); errors[0]=-1;
 assert(!lya_guard_sample(&s,&shutdown) && !shutdown && s.guard.limited==LYA_CPU_VOTE_MINIMUM);
 reset(); errors[0]=-1; temperatures[1]=105000;
 assert(!lya_guard_sample(&s,&shutdown) && shutdown && s.guard.limited==LYA_CPU_VOTE_MINIMUM);
 return 0;
}
'''
out=ROOT/'work/cpu-vote-compile';out.mkdir(parents=True,exist_ok=True)
c=out/'guard-sample-test.c';c.write_text(fixture)
b=out/'guard-sample-test'
subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'device/huawei/lya/ack/cpufreq'),str(c),'-o',str(b)],check=True)
subprocess.run([str(b)],check=True)
print('ACTUAL_CPU_THERMAL_GUARD_SAMPLE_PASS')
