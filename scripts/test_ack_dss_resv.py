#!/usr/bin/env python3
"""Exercise the real reservation helper with mocked kernel primitives."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / 'device/huawei/lya/ack/display/lya-dss-resv.c').read_text()
start = src.index('static int lya_resv_fence_error(')
end = src.index('\nEXPORT_SYMBOL_GPL', start)
retain_start = src.index('int lya_dss_resv_retain(')
retain_end = src.index('\nEXPORT_SYMBOL_GPL', retain_start)
code = r'''
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((intptr_t)(p))
#define DMA_RESV_USAGE_WRITE 1
#define DMA_RESV_USAGE_READ 2
struct dma_fence {int refs, signaled;};
struct dma_resv {int locked, published;};
struct dma_resv_iter {int index;};
struct lya_dss_fence_tracker {int pending;};
static struct dma_fence read_f, write_f, child_f;
struct dma_fence_unwrap {struct dma_fence *chain; int index;};
static int fail, trace[16], n, status_calls;
static bool retain_case;
#define dma_resv_for_each_fence(c, r, usage, f) \
 for ((void)(r), (void)(usage), (c)->index=0, (f)=&write_f; \
      (c)->index++ == 0; (f)=NULL)
static int dma_fence_get_status(struct dma_fence *f) {
 if(retain_case)return f->signaled;
 if(f==&child_f)return fail==7?-EIO:0;
 assert(f==&write_f);status_calls++;return (fail==5 || (fail==6 && status_calls==2))?-EIO:0;
}
#define dma_fence_unwrap_for_each(f, c, h) \
 for ((void)(h), (c)->chain=NULL, (c)->index=0, (f)=&child_f; \
      (c)->index++ == 0; (f)=NULL)
static struct dma_fence *lya_dss_fence_begin(struct lya_dss_fence_tracker *t) {
 trace[n++]=1;if(fail==1)return ERR_PTR(-EBUSY);t->pending=1;read_f.refs=2;return &read_f;
}
static int dma_resv_lock_interruptible(struct dma_resv *r, void *ctx) {
 (void)ctx;trace[n++]=2;if(fail==2)return -EINTR;r->locked=1;return 0;
}
static int dma_resv_get_singleton(struct dma_resv *r,int usage,struct dma_fence **f) {
 assert(r->locked && !r->published && usage==DMA_RESV_USAGE_WRITE);trace[n++]=3;
 if(fail==3)return -ENOMEM;
 write_f.refs++;*f=&write_f;return 0;
}
static int dma_resv_reserve_fences(struct dma_resv *r,unsigned count) {
 assert(r->locked && count==1);trace[n++]=4;return fail==4?-ENOMEM:0;
}
static void dma_resv_add_fence(struct dma_resv *r,struct dma_fence *f,int usage) {
 assert(r->locked && usage==DMA_RESV_USAGE_READ && f==&read_f);trace[n++]=5;r->published=1;f->refs++;
}
static void dma_resv_unlock(struct dma_resv *r) {assert(r->locked);trace[n++]=6;r->locked=0;}
static void dma_fence_put(struct dma_fence *f) {if(f)f->refs--;}
static int lya_dss_fence_abort_unsubmitted(struct lya_dss_fence_tracker *t,struct dma_fence *f) {
 assert(t->pending && f==&read_f);trace[n++]=7;t->pending=0;f->signaled=1;f->refs--;return 0;
}
''' + src[start:end] + '\n' + src[retain_start:retain_end] + r'''
int main(void) {
 for(fail=0;fail<=7;fail++) {
  struct dma_resv r={0};struct lya_dss_fence_tracker t={0};
  struct dma_fence *producer=(void *)1,*read=(void *)1;
  read_f=(struct dma_fence){0};write_f=(struct dma_fence){0};n=0;status_calls=0;
  int ret=lya_dss_resv_prepare(&r,&t,&producer,&read);
  assert((ret==0)==(fail==0));assert(!r.locked);
  if(!fail) {
   int expected[]={1,2,3,4,5,6};assert(n==6);
   for(int i=0;i<n;i++)assert(trace[i]==expected[i]);
   assert(producer==&write_f && read==&read_f && r.published && t.pending);
   assert(read_f.refs==3 && write_f.refs==1);
  } else {
   assert(!producer && !read && !r.published && !t.pending);
   assert(!read_f.refs && !write_f.refs);
   if(fail>1)assert(read_f.signaled && trace[n-1]==7);
  }
 }
 struct dma_resv r={0};struct lya_dss_fence_tracker t={0};struct dma_fence *f=0;
 assert(lya_dss_resv_prepare(&r,&t,&f,&f)==-EINVAL);
 assert(lya_dss_resv_prepare(&r,&t,0,&f)==-EINVAL);
 retain_case=true;fail=0;n=0;
 read_f.signaled=0;write_f.signaled=1;child_f.signaled=1;
 assert(!lya_dss_resv_retain(&r,&read_f) && r.published && !r.locked);
 n=0;r.published=0;write_f.signaled=0;
 assert(lya_dss_resv_retain(&r,&read_f)==-EAGAIN && !r.published && !r.locked);
 n=0;write_f.signaled=1;child_f.signaled=-EIO;
 assert(lya_dss_resv_retain(&r,&read_f)==-EIO && !r.published && !r.locked);
 n=0;write_f.signaled=1;child_f.signaled=0;
 assert(lya_dss_resv_retain(&r,&read_f)==-EAGAIN && !r.published && !r.locked);
 child_f.signaled=1;n=0;fail=2;
 assert(lya_dss_resv_retain(&r,&read_f)==-EINTR && !r.locked);
 n=0;fail=4;
 assert(lya_dss_resv_retain(&r,&read_f)==-ENOMEM && !r.published && !r.locked);
 fail=0;
 n=0;read_f.signaled=1;
 assert(lya_dss_resv_retain(&r,&read_f)==-EINVAL && !r.published);
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-resv-') as tmp:
    p = Path(tmp)
    (p / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    str(p / 'test.c'), '-o', str(p / 'test')], check=True)
    subprocess.run([str(p / 'test')], check=True)
print('DSS dma-resv: atomic producer snapshot, read fence publication and failures passed')
