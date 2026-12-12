/* SPDX-License-Identifier: GPL-2.0-only */
#include "lya-ufs-mphy-fw.h"
#include <assert.h>
#include <errno.h>
#include <stdio.h>
struct fixture { int fail; unsigned int written, begin, end, marked; };
static int wait_ready(void *p) { return ((struct fixture *)p)->fail==1 ? -ETIMEDOUT : 0; }
static int begin(void *p) { struct fixture *f=p; ++f->begin;return f->fail==2 ? -EIO : 0; }
static int write_word(void *p,unsigned int a,unsigned int v) {
 struct fixture *f=p; assert(a==0xc000+f->written); assert(v==((f->written*37u)&0xffff));
 ++f->written; return f->fail==3 && f->written==3072 ? -EIO : 0;
}
static int end(void *p) { struct fixture *f=p;++f->end;return f->fail==4 ? -EIO : 0; }
static int end_fail(void *p) { struct fixture *f=p;++f->end;return -ENOSPC; }
static int mark(void *p) { struct fixture *f=p;++f->marked;return f->fail==5 ? -EIO : 0; }
int main(void) {
 const struct lya_mphy_fw_ops ops={wait_ready,begin,write_word,end,mark};
 unsigned short words[6144]; for(unsigned int i=0;i<6144;i++)words[i]=(i*37u)&0xffff;
 struct fixture f={0}; assert(lya_mphy_load_fw(&ops,&f,words,6144)==0);
 assert(f.written==6144 && f.begin==1 && f.end==1 && f.marked==1);
 for(int mode=1;mode<=5;mode++) {struct fixture x={.fail=mode};
  int e=lya_mphy_load_fw(&ops,&x,words,6144);assert(e==(mode==1?-ETIMEDOUT:-EIO));
  assert(x.end==(mode>=3));assert(x.marked==(mode==5));
  if(mode==3)assert(x.written==3072);
 }
 struct lya_mphy_fw_ops dual=ops; dual.end_transfer=end_fail;
 struct fixture both={.fail=3};assert(lya_mphy_load_fw(&dual,&both,words,6144)==-EIO);assert(both.end==1 && both.marked==0);
 struct fixture x={0};assert(lya_mphy_load_fw(&ops,&x,words,0)==-EINVAL);
 assert(lya_mphy_load_fw(&ops,&x,words,0x4001)==-EINVAL);assert(x.begin==0);
 puts("MPHY loader: 6144 words, error propagation and transfer cleanup verified");
}
