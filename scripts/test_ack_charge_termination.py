#!/usr/bin/env python3
"""Exercise real EOC timing, signed-current qualification and DONE retention."""
import hashlib,json,os,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-charger-eoc-v1';HEADER=ROOT/'device/huawei/lya/ack/battery/lya-charge-termination.h'
TEST=r'''
#include <assert.h>
#include <stdio.h>
#include "lya-charge-termination.h"
static unsigned int cases;
static int update(struct lya_charge_termination *p,int cv,int uv,int current,int average,int enable,int limited,int done,unsigned long long seconds) {
 cases++;return lya_charge_termination_update(p,enable,uv,cv,current,average,160000,limited,done,seconds);
}
static struct lya_charge_termination arm(int cv) {
 struct lya_charge_termination p={0};
 for(int second=0;second<=30;second+=5)
  assert(update(&p,cv,cv*1000-20000,-100000,-100000,1,0,0,second)==(second>=30));
 return p;
}
int main(void) {
 const int currents[]={-160001,-160000,-159999,-100000,0,9999,10000,20000};
 const int offsets[]={-100001,-100000,-99999,-99000,-27000,-20000,-1000,0};
 for(int cv=4200;cv<=4400;cv+=200)for(unsigned v=0;v<sizeof(offsets)/sizeof(offsets[0]);v++)
  for(unsigned int a=0;a<sizeof(currents)/sizeof(currents[0]);a++)
   for(unsigned int b=0;b<sizeof(currents)/sizeof(currents[0]);b++) {
    struct lya_charge_termination p={0};
    int eligible=offsets[v]>-100000&&currents[a]>-160000&&currents[a]<10000&&currents[b]>-160000&&currents[b]<10000;
    for(int second=0;second<=40;second+=5)
     assert(update(&p,cv,cv*1000+offsets[v],currents[a],currents[b],1,0,0,second)==(eligible&&second>=30));
   }
 for(int cv=4200;cv<=4400;cv+=200) {
  struct lya_charge_termination p=arm(cv);
  /* Actual DONE survives normal rest voltage, never invents it from SOC. */
  assert(update(&p,cv,cv*1000-32000,0,0,1,0,1,35));
  assert(update(&p,cv,cv*1000-100000,0,0,1,0,1,40));
  assert(!update(&p,cv,cv*1000-100001,0,0,1,0,1,45)&&!p.tracking&&!p.armed);
  p=arm(cv);assert(!update(&p,cv,cv*1000-100001,0,0,1,0,0,35));
  p=arm(cv);assert(update(&p,cv,cv*1000-67000,41416,42000,1,0,1,35));
  p=arm(cv);assert(!update(&p,cv,cv*1000,0,-160000,1,0,1,35));
  p=arm(cv);assert(!update(&p,cv,cv*1000,0,0,0,0,1,35));
  p=arm(cv);assert(update(&p,cv,cv*1000,41000,20000,1,1,1,35));
  assert(!update(&p,cv,cv*1000,41000,20000,1,1,0,40)&&!p.armed);
  p=arm(cv);assert(!update(&p,cv,cv*1000,0,0,1,0,1,41));
  p=arm(cv);assert(!update(&p,cv,cv*1000,0,0,1,0,1,29));
  p=arm(cv);assert(!update(&p,cv==4200?4400:4200,cv*1000,0,0,1,0,1,35));
  p=(struct lya_charge_termination){0};
  for(int second=0;second<=40;second+=5)
   assert(!update(&p,cv,cv*1000,0,0,1,0,1,second)&&!p.tracking&&!p.armed);
  /* Hardware leaving DONE starts a new taper window during recharge. */
  p=arm(cv);assert(update(&p,cv,cv*1000-27000,0,0,1,0,1,35)&&p.done);
  for(int second=40;second<=70;second+=5)
   assert(update(&p,cv,cv*1000-27000,-100000,-100000,1,0,0,second)==(second==70));
  assert(!p.done);
  /* One bad taper sample resets the entire elapsed qualification interval. */
  p=(struct lya_charge_termination){0};
  for(int second=0;second<=25;second+=5)assert(!update(&p,cv,cv*1000,-100000,-100000,1,0,0,second));
  assert(!update(&p,cv,cv*1000,-200000,-100000,1,0,0,30));
  for(int second=35;second<=65;second+=5)assert(update(&p,cv,cv*1000,-100000,-100000,1,0,0,second)==(second==65));
 }
 printf("CHARGE_TERMINATION_CASES=%u\n",cases);
}
'''
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 OUT.mkdir(exist_ok=True);source=OUT/'termination.c';source.write_text(TEST)
 command=['cc','-std=c11','-Wall','-Wextra','-Werror','-fsanitize=address,undefined','-fno-sanitize-recover=undefined','-I'+str(HEADER.parent),str(source),'-o',str(OUT/'termination')]
 subprocess.run(command,check=True);result=subprocess.run([str(OUT/'termination')],capture_output=True,text=True,check=True,env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
 report=dict(status='signed_current_taper_elapsed_qualification_and_done_retention_host_passed',hardware_tested=False,command=command,stdout=result.stdout,inputs={str(p.relative_to(ROOT)):sha(p)for p in [Path(__file__).resolve(),HEADER]})
 (ROOT/'reports/ack-charge-termination-host.json').write_text(json.dumps(report,indent=2)+'\n');print(result.stdout.strip())
if __name__=='__main__':main()
