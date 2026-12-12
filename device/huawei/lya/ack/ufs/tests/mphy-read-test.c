/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include "lya-ufs-mphy-dme.h"
struct fixture {unsigned int addr,word,n,fail,malformed;int error;};
static int set(void *p,unsigned int a,unsigned int v){struct fixture*f=p;static const unsigned int attrs[]={0x8117,0x8116,0x811c};unsigned int values[]={f->addr>>8,f->addr&255,0};assert(f->n<3&&a==attrs[f->n]&&v==values[f->n]);return ++f->n==f->fail?f->error:0;}
static int get(void *p,unsigned int a,unsigned int*v){struct fixture*f=p;assert(f->n==3||f->n==4);assert(a==(f->n==3?0x811b:0x811a));*v=f->n==3?f->word>>8:f->word&255;if(f->n+1==f->malformed)*v=256;return ++f->n==f->fail?f->error:0;}
int main(void){const struct lya_mphy_dme_ops ops={.set=set,.get=get};unsigned int addresses[]={0,0xffff,0x401e},words[]={0,0xffff,0x1234};
 for(unsigned int a=0;a<3;a++)for(unsigned int w=0;w<3;w++){struct fixture f={.addr=addresses[a],.word=words[w]};unsigned int value=0xdead;assert(lya_mphy_dme_read_word(&ops,&f,f.addr,&value)==0&&value==f.word&&f.n==5);}
 for(unsigned int n=1;n<=5;n++)for(unsigned int positive=0;positive<=1;positive++){struct fixture f={.addr=0x401e,.word=0x1234,.fail=n,.error=positive?7:-ETIMEDOUT};unsigned int value=0xdead;assert(lya_mphy_dme_read_word(&ops,&f,f.addr,&value)==(positive?-EREMOTEIO:-ETIMEDOUT));assert(f.n==n&&value==0xdead);}
 for(unsigned int n=4;n<=5;n++){struct fixture f={.malformed=n};unsigned int value=0xdead;assert(lya_mphy_dme_read_word(&ops,&f,0,&value)==-EIO&&f.n==n&&value==0xdead);}
 struct fixture f={0};unsigned int value;assert(lya_mphy_dme_read_word(&ops,&f,0x10000,&value)==-EINVAL&&f.n==0);
 puts("MPHY_CR_READ_PASS byte order, failure cutoff, malformed byte and output atomicity");}
