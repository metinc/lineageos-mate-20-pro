/* SPDX-License-Identifier: GPL-2.0-only */
#include "lya-ufs-mphy-dme.h"
#include "lya-ufs-mphy-fw.h"
#include <assert.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
struct ctx { unsigned int cmd, words, fail; int fail_code; unsigned short *data; int begin, end, marked; };
static int set(void *p,unsigned int a,unsigned int v) {
 struct ctx *c=p;unsigned int i=c->cmd%5,w=c->cmd/5;
 static const unsigned int attrs[]={0x8117,0x8116,0x8119,0x8118,0x811c};
 assert(w<6144);unsigned int addr=0xc000+w, word=c->data[w];
 unsigned int expected[]={addr>>8,addr&255,word>>8,word&255,1};
 assert(a==attrs[i] && v==expected[i]);++c->cmd;
 return c->fail==c->cmd ? c->fail_code : 0;
}
static int ready(void *p) { (void)p;return 0; }
static int begin(void *p) { ((struct ctx*)p)->begin++;return 0; }
static int end(void *p) { ((struct ctx*)p)->end++;return 0; }
static int mark(void *p) { ((struct ctx*)p)->marked++;return 0; }
static int word(void *p,unsigned int a,unsigned int v) {
 static const struct lya_mphy_dme_ops ops={.set=set};struct ctx *c=p;
 int ret=lya_mphy_dme_write_word(&ops,c,a,v);if (!ret)c->words++;return ret;
}
int main(int argc,char **argv) {
 assert(argc==2);FILE *f=fopen(argv[1],"rb");assert(f);unsigned short data[6144];
 for(unsigned int i=0;i<6144;i++){int lo=fgetc(f),hi=fgetc(f);assert(lo!=EOF&&hi!=EOF);data[i]=(unsigned short)(lo|(hi<<8));}
 assert(fgetc(f)==EOF);fclose(f);
 struct lya_mphy_fw_ops ops={ready,begin,word,end,mark};struct ctx c={.data=data};
 assert(lya_mphy_load_fw(&ops,&c,data,6144)==0);assert(c.cmd==30720&&c.words==6144&&c.begin==1&&c.end==1&&c.marked==1);
 for(unsigned int i=1;i<=5;i++){struct ctx x={.data=data,.fail=i,.fail_code=-ETIMEDOUT};assert(lya_mphy_load_fw(&ops,&x,data,6144)==-ETIMEDOUT);assert(x.cmd==i&&x.end==1&&!x.marked);}
 struct ctx x={.data=data,.fail=15362,.fail_code=7};assert(lya_mphy_load_fw(&ops,&x,data,6144)==-EREMOTEIO);assert(x.cmd==15362&&x.end==1&&!x.marked);
 const struct lya_mphy_dme_ops dme={.set=set};assert(lya_mphy_dme_write_word(&dme,&x,0x10000,0)==-EINVAL);assert(lya_mphy_dme_write_word(&dme,&x,0,0x10000)==-EINVAL);
 puts("M-PHY DME: 30720 commands using extracted firmware; ordering, error and cleanup checks passed");
}
