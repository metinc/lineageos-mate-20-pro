#!/usr/bin/env python3
"""Exercise the actual DSS hard IRQ handler against a mock W1C controller."""
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[1]
source = (root/'device/huawei/lya/ack/display/lya-dss-irq.c').read_text()
start = source.index('static u32 lya_dss_irq_sources(')
end = source.index('\nint lya_dss_irq_register(', start)
fixture = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
typedef uint32_t u32;
typedef uint64_t u64;
typedef int irqreturn_t;
#define IRQ_NONE 0
#define IRQ_HANDLED 1
#define LYA_DSS_GLOBAL_STATUS 0x224
#define LYA_DSS_GLOBAL_LDI (1U << 16)
#define LYA_DSS_LDI_STATUS 0x248
#define LYA_DSS_LDI_MASK 0x24c
#define LYA_DSS_IRQ_UNDERFLOW (1U<<2)
#define LYA_DSS_IRQ_EVENTS ((1U<<1)|(1U<<7)|(1U<<8)|(1U<<12))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,y) ((x)=(y))
#define CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE 1
struct lya_dss_irq_event { u32 events; u64 timestamp_ns; };
struct lya_dss_irq { unsigned char *global, *ldi, *trace_rdma; int listeners; void *dev; int observe_underflow, underflow_seen; };
static unsigned writes, calls, traces, warnings, diagnostic_reads;
static bool trace_on;
static const void *diagnostic_register;
static u32 event_bits, trace_events, trace_address;
static u32 readl(void *p) {
    if (p == diagnostic_register)
        diagnostic_reads++;
    return *(u32 *)p;
}
static bool tracing_is_on(void) { return trace_on; }
static unsigned char *ldi_base;
static void writel(u32 v, void *p) { if (p == ldi_base + LYA_DSS_LDI_MASK) *(u32 *)p=v; else *(u32 *)p &= ~v; writes++; }
#define dev_warn(dev,...) do { (void)(dev); warnings++; } while (0)
static u64 ktime_get_ns(void) { return 123; }
static void trace_capture(const char *fmt, u32 events, u32 address) {
    (void)fmt; traces++; trace_events=events; trace_address=address;
}
#define trace_printk(...) trace_capture(__VA_ARGS__)
static void atomic_notifier_call_chain(int *head, unsigned long v, void *p) {
    struct lya_dss_irq_event *e = p;
    (void)head; calls++; assert(e->timestamp_ns == 123); assert(e->events == v);
    event_bits = v;
}
''' + source[start:end] + r'''
int main(void) {
    u32 g[256] = {0}, l[256] = {0}, rdma[256] = {0};
    struct lya_dss_irq d = { .global=(unsigned char *)g, .ldi=(unsigned char *)l };
    ldi_base = (unsigned char *)l;
    u32 *gs = &g[LYA_DSS_GLOBAL_STATUS / 4], *ls = &l[LYA_DSS_LDI_STATUS / 4];
    assert(lya_dss_irq_handle(1, &d) == IRQ_NONE && !writes && !calls);
    *gs = LYA_DSS_GLOBAL_LDI;
    assert(lya_dss_irq_handle(1, &d) == IRQ_HANDLED && writes == 1 && !calls);
    *gs = LYA_DSS_GLOBAL_LDI | 4;
    *ls = (1U << 1) | (1U << 12) | (1U << 3);
    assert(lya_dss_irq_handle(1, &d) == IRQ_HANDLED);
    assert(calls == 1 && event_bits == ((1U << 1) | (1U << 12)));
    assert(*ls == (1U << 3) && *gs == 4 && writes == 3);
    assert(!traces);
    d.trace_rdma = (unsigned char *)rdma;
    diagnostic_register = &rdma[0x60/4];
    rdma[0x60/4] = 0x12345000;
    *gs = LYA_DSS_GLOBAL_LDI; *ls = (1U << 7);
    assert(lya_dss_irq_handle(1, &d) == IRQ_HANDLED && !traces && calls == 2);
    assert(!diagnostic_reads && event_bits == (1U << 7));
    trace_on = true;
    *gs = LYA_DSS_GLOBAL_LDI; *ls = (1U << 7);
    assert(lya_dss_irq_handle(1, &d) == IRQ_HANDLED && traces == 1 && calls == 3);
    assert(diagnostic_reads == 1);
    assert(trace_events == (1U << 7) && trace_address == 0x12345000);
    *gs = LYA_DSS_GLOBAL_LDI; *ls = LYA_DSS_IRQ_UNDERFLOW;
    assert(lya_dss_irq_handle(1, &d) == IRQ_HANDLED && !warnings && !d.underflow_seen);
    assert(*ls == LYA_DSS_IRQ_UNDERFLOW);
    d.observe_underflow=1;
    *gs = LYA_DSS_GLOBAL_LDI; *ls |= (1U << 7);
    assert(lya_dss_irq_handle(1, &d) == IRQ_HANDLED);
    assert(warnings == 1 && d.underflow_seen && (l[LYA_DSS_LDI_MASK/4] & LYA_DSS_IRQ_UNDERFLOW));
    assert(!(*ls & LYA_DSS_IRQ_UNDERFLOW) && event_bits == (LYA_DSS_IRQ_UNDERFLOW | (1U<<7)));
    *gs = LYA_DSS_GLOBAL_LDI; *ls = LYA_DSS_IRQ_UNDERFLOW | (1U<<1);
    assert(lya_dss_irq_handle(1, &d) == IRQ_HANDLED && warnings == 1);
    assert(*ls == LYA_DSS_IRQ_UNDERFLOW && event_bits == (1U<<1));
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-dss-irq-') as temp:
    src, binary = Path(temp)/'test.c', Path(temp)/'test'
    src.write_text(fixture)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
                    '-pedantic', str(src), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('DSS IRQ handler: source selection, stale latch and W1C isolation passed')
