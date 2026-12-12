/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include "lya-ufs-sequence.h"
struct trace { unsigned int calls, fail, pmic_writes, vcc, reg_read; };
static int next(struct trace *t) { ++t->calls; return t->calls == t->fail ? -5 : 0; }
static int wr(void *v, enum lya_ufs_space s, unsigned int r, unsigned int x) {
 struct trace *t=v; if (s==LYA_UFS_PMIC) { if (t->pmic_writes==0) assert(r==0x43 && x==0); if(t->pmic_writes==1) assert(r==0x2e3 && x==0); if(t->pmic_writes==2) assert(r==0x43 && x==1); ++t->pmic_writes; } return next(t); }
static int upd(void *v, enum lya_ufs_space s, unsigned int r, unsigned int c, unsigned int x) { (void)s;(void)r;(void)c;(void)x;return next(v); }
static int delay(void *v, unsigned int n) { assert(n==10 || n==1000 || n==10000); return next(v); }
static int vcc(void *v) { struct trace *t=v; ++t->vcc; return next(t); }
static int rd(void *v, enum lya_ufs_space s, unsigned int r, unsigned int *out) { struct trace *t=v;assert(s==LYA_UFS_SYS && r==0x7c);*out=t->reg_read;return next(t); }
static int clock_init(void *v) { struct trace *t=v;assert(t->calls==0);return next(t); }
int main(void) {
 const struct lya_ufs_io io={wr,upd,delay,vcc,rd,clock_init}; struct trace t={0};
 assert(lya_ufs_cancer_soc_init(NULL,&t)==-EINVAL && t.calls==0);
 assert(lya_ufs_cancer_soc_init(&io,&t)==0); unsigned int total=t.calls;
 assert(t.pmic_writes==3 && t.vcc==1 && total>30);
 for(unsigned int n=1;n<=total;n++){struct trace x={.fail=n};assert(lya_ufs_cancer_soc_init(&io,&x)==-5);assert(x.calls==n);}
 struct trace x={.reg_read=1};assert(lya_ufs_cancer_soc_init(&io,&x)==0);assert(x.calls==total+1);
 puts("UFS sequence: callback failures stop immediately; PMIC order and conditional delay verified");
}
