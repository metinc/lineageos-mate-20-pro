#!/usr/bin/env python3
"""Exercise the optional fence trace iterator and its reference ownership."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
src = (root / 'device/huawei/lya/ack/display/lya-dss-hold.inc').read_text()
start = src.index('#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE')
end = src.index('\nstatic int lya_diag_prepare_fb', start)
code = r'''
#include <assert.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
typedef uint32_t u32;
#define CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE 1
struct dma_fence {unsigned long context, seqno; int refs, count;};
struct dma_fence_unwrap {struct dma_fence *chain; int index;};
static struct dma_fence child[70];
static int prints, locks;
static void rcu_read_lock(void) {locks++;}
static void rcu_read_unlock(void) {locks--;}
static void dma_fence_put(struct dma_fence *f) {assert(f && f->refs>0);f->refs--;}
static const char *dma_fence_driver_name(struct dma_fence *f) {(void)f;return "gpu";}
static const char *dma_fence_timeline_name(struct dma_fence *f) {(void)f;return "test";}
static int trace_printk(const char *fmt, ...) {(void)fmt;prints++;return 0;}
static struct dma_fence *first(struct dma_fence *head,struct dma_fence_unwrap *c) {
 c->chain=head;c->index=0;head->refs++;
 if (head->count) return &child[0];
 dma_fence_put(c->chain);c->chain=NULL;return NULL;
}
static struct dma_fence *next(struct dma_fence_unwrap *c) {
 if (++c->index < c->chain->count) return &child[c->index];
 dma_fence_put(c->chain);c->chain=NULL;return NULL;
}
#define dma_fence_unwrap_for_each(f,c,h) for ((f)=first((h),(c));(f);(f)=next(c))
''' + src[start:end] + r'''
int main(void) {
 struct dma_fence h={.context=1,.seqno=2,.refs=1};
 lya_diag_trace_fence("selected",NULL);assert(!prints && !locks && h.refs==1);
 int counts[]={0,1,63,64,70}, expected[]={0,1,63,65,65};
 for (int i=0;i<5;i++) {
  prints=0;h.count=counts[i];lya_diag_trace_fence("selected",&h);
  assert(prints==expected[i] && locks==0 && h.refs==1);
 }
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-fence-trace-') as tmp:
    path = Path(tmp)
    (path / 'test.c').write_text(code)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    str(path / 'test.c'), '-o', str(path / 'test')], check=True)
    subprocess.run([str(path / 'test')], check=True)
print('FENCE_TRACE_ITERATOR_OWNERSHIP_PASSED')
