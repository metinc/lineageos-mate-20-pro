/* SPDX-License-Identifier: GPL-2.0-only */
#include "lya-ufs-reset.h"
#include <assert.h>
#include <errno.h>
#include <stdio.h>
struct fixture {
 unsigned int value, calls, fail, writes, address[3], data[3];
 int reset;
};
static int step(struct fixture *f) {return ++f->calls==f->fail ? -EIO : 0;}
static int read_reg(void *ctx,enum lya_ufs_space s,unsigned int a,unsigned int *v) {
 struct fixture *f=ctx;assert(s==LYA_UFS_PMIC&&a==0x24);*v=f->value;return step(f);
}
static int write_reg(void *ctx,enum lya_ufs_space s,unsigned int a,unsigned int v) {
 struct fixture *f=ctx;assert(f->writes<3);
 if(f->reset)assert(s==LYA_UFS_SYS&&a==0x60&&(v==0x10000||v==0x10001));
 else assert(s==LYA_UFS_PMIC&&a==0x24&&v<=255);
 f->address[f->writes]=a;f->data[f->writes++]=v;return step(f);
}
static int delay(void *ctx,unsigned int n) {assert(n==10||n==20000||n==200||n==1000||n==40000);return step(ctx);}
static int vcc(void *ctx) {return step(ctx);}
int main(void) {
 const struct lya_ufs_io io={.write=write_reg,.read=read_reg,.delay_us=delay,.conditional_vcc_cycle=vcc};
 struct lya_ufs_vcc_policy p={.manufacturer=0,.init_retries=0};struct lya_ufs_vcc_result r;
 for(unsigned int val=1;val<=255;val+=2){struct fixture f={.value=val};assert(lya_ufs_vcc_cycle(&io,&f,&p,&r)==0);assert(r.attempted&&r.completed&&!r.restore_error);assert(f.writes==2&&f.data[0]==(val&~1U)&&f.data[1]==val);}
 for(unsigned int fail=1;fail<=6;fail++){struct fixture f={.value=0x11,.fail=fail};assert(lya_ufs_vcc_cycle(&io,&f,&p,&r)==-EIO);assert(!r.completed);if(fail==3)assert(f.writes==2&&f.data[1]==0x11&&r.restore_attempted);if(fail==4)assert(f.writes==1&&r.hold_error==-EIO&&!r.restore_attempted);if(fail==5)assert(r.restore_error==-EIO);}
 for(unsigned int man=0;man<3;man++)for(unsigned int init=6;init<=7;init++)for(unsigned int reset=2;reset<=3;reset++)for(int down=0;down<=1;down++){
  p=(struct lya_ufs_vcc_policy){.manufacturer=man==0?0:man==1?0x8b6:0x1ad,.init_retries=init,.reset_retries=reset,.reset_retry_max=3,.powerdown=down};
  struct fixture f={.value=1};int want=(man<2)&&(init<7||reset<3||down);assert(lya_ufs_vcc_cycle(&io,&f,&p,&r)==0);assert(!!r.completed==want);if(!want)assert(f.calls==0);
 }
 p=(struct lya_ufs_vcc_policy){0};struct fixture off={0};assert(lya_ufs_vcc_cycle(&io,&off,&p,&r)==-ENODEV&&off.writes==0);
 struct fixture invalid={.value=256};assert(lya_ufs_vcc_cycle(&io,&invalid,&p,&r)==-EIO&&invalid.writes==0);
 for(unsigned int fail=0;fail<=5;fail++){struct fixture f={.fail=fail,.reset=1};int ret=lya_ufs_device_reset(&io,&f);assert(ret==(fail?-EIO:0));assert(f.calls==(fail?fail:5));if(fail&&fail<4)assert(f.writes==1);}
 puts("UFS reset/VCC: 128 register values, 24 policy cases, six VCC failures and reset failures passed");
}
