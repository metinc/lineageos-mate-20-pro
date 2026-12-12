#!/usr/bin/env python3
"""Exercise actual submission orchestration with mocked register/IRQ/fence operations."""
from pathlib import Path
import subprocess,tempfile
root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/display/lya-dss-submit.c').read_text()
start=src.index('int lya_dss_submit_frame(');end=src.index('\nEXPORT_SYMBOL_GPL',start)
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <errno.h>
struct lya_dss_irq{};struct lya_dss_fence_tracker{};struct dma_fence{};struct lya_direct_io{};struct lya_direct_frame{};
static int fail,trace[12],n;
static int lya_dss_fence_submit_begin(struct lya_dss_fence_tracker *t,struct dma_fence *f){(void)t;(void)f;trace[n++]=7;return fail==6?-EINVAL:0;}
static int lya_dss_fence_submit_cancel(struct lya_dss_fence_tracker *t,struct dma_fence *f){(void)t;(void)f;trace[n++]=8;return 0;}
static int lya_dss_irq_gate_begin(struct lya_dss_irq *i){(void)i;trace[n++]=1;return fail==1?-EBUSY:0;}
static int lya_dss_direct_execute(const struct lya_direct_io *i,const struct lya_direct_frame *f){(void)i;(void)f;trace[n++]=2;return fail==2?-EINVAL:0;}
static int lya_dss_irq_gate_clear(struct lya_dss_irq *i){(void)i;trace[n++]=3;return fail==3?-EIO:0;}
static uint64_t ktime_get_ns(void){trace[n++]=4;return 123;}
static int lya_dss_fence_arm(struct lya_dss_fence_tracker *t,struct dma_fence *f,uint64_t ns){(void)t;(void)f;assert(ns==123);trace[n++]=5;return fail==4?-EINVAL:0;}
static int lya_dss_irq_gate_end(struct lya_dss_irq *i){(void)i;trace[n++]=6;return fail==5?-EIO:0;}
''' + src[start:end] + r'''
int main(void){
 struct lya_dss_irq i;struct lya_dss_fence_tracker t;struct dma_fence f;struct lya_direct_io io;struct lya_direct_frame frame;
 for(fail=0;fail<=6;fail++){
  bool programmed=true;n=0;int ret=lya_dss_submit_frame(&i,&t,&f,&io,&frame,&programmed);
  assert((ret==0)==(fail==0));assert(programmed==(fail==0 || (fail>=3 && fail<=5)));
  assert(trace[0]==7);
  if(fail==6){assert(n==1);continue;}
  assert(trace[1]==1);
  if(fail==1 || fail==2)assert(trace[n-1]==8);else assert(trace[n-1]==6);
  if(fail==0){int expected[]={7,1,2,3,4,5,6};assert(n==7);for(int x=0;x<7;x++)assert(trace[x]==expected[x]);}
  if(fail==2)assert(n==5 && trace[2]==2 && trace[3]==6);
 }
 bool p=true;assert(lya_dss_submit_frame(0,&t,&f,&io,&frame,&p)==-EINVAL && !p);
 assert(lya_dss_submit_frame(&i,&t,&f,&io,&frame,0)==-EINVAL);
}
'''
with tempfile.TemporaryDirectory(prefix='lya-submit-') as tmp:
 p=Path(tmp);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('DSS submit: gate, program, clear, fence-arm, unmask and failure states passed')
