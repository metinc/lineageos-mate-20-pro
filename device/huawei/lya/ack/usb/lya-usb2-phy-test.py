#!/usr/bin/env python3
"""Compile the production USB2 transaction and fault-inject its MMIO callbacks."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

TEST = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-usb2-phy-core.h"

struct model {
    u32 regs[3][1024], initial[3][1024];
    unsigned operations, fail_at, writes, misc_reads, clk_mask, ccf_mask, supply_refs;
    unsigned stages, total_delay, cases;
    bool effect_on_error, permanent_error, fail_triggered, hold_reset;
    bool health_fault;
    int retained_prepare, retained_disable;
};
static bool fail(struct model *m) {
    m->operations++;
    if (m->fail_at && (m->operations == m->fail_at ||
        (m->permanent_error && m->operations >= m->fail_at))) {
        m->fail_triggered = true;
        return true;
    }
    return false;
}
static void access(struct model *m, unsigned bank) {
    if (bank != LYA_U2_MISC) return;
    assert(m->regs[0][0xc/4] & BIT(25));
    assert((m->regs[0][0x4c/4] & 3) == 3);
    assert(!(m->regs[0][0x98/4] & 0xc0));
}
static int rd(void *ctx, unsigned bank, u32 off, u32 *v) {
    struct model *m = ctx;
    assert(bank < 3 && !(off & 3) && off < 0x1000);
    access(m, bank);
    if (bank == LYA_U2_MISC) m->misc_reads++;
    if (fail(m)) return -EIO;
    *v = m->regs[bank][off/4];
    return 0;
}
static u32 mask(unsigned bank, u32 off) {
    if (bank == LYA_U2_SC) {
        if (off == 0x600) return BIT(5)|BIT(6)|BIT(8)|BIT(9);
        if (off == 0x604) return ~0U;
        if (off == 0x608 || off == 0x618) return BIT(0);
        if (off == 0x60c) return BIT(3)|BIT(4)|BIT(12);
    }
    if (bank == LYA_U2_MISC) {
        if (off == 0) return BIT(6)|BIT(7);
        if (off == 4) return BIT(1);
        if (off == 0x7c) return 0xf0;
        if (off == 0xa0) return BIT(8)|BIT(1);
    }
    assert(0); return 0;
}
static int wr(void *ctx, unsigned bank, u32 off, u32 v) {
    struct model *m = ctx;
    bool error;
    assert(bank < 3 && off < 0x1000);
    access(m, bank);
    m->writes++;
    if (bank == LYA_U2_CRG) {
        assert((off == 0x90 || off == 0x94) && v == 0xc0);
    } else {
        assert(!((v ^ m->regs[bank][off/4]) & ~mask(bank, off)));
        if (bank == LYA_U2_SC && off == 0x60c && !(v & BIT(12)))
            assert(m->supply_refs == 1);
        if (bank == LYA_U2_MISC && off == 0xa0)
            assert(!(v & BIT(1))); /* combo never released */
    }
    error = fail(m);
    if (!error || m->effect_on_error) {
        if (bank == LYA_U2_CRG) {
            if (off == 0x90) {
                m->regs[0][0x98/4] |= 0xc0;
                m->regs[2][0xa0/4] &= ~(BIT(8)|BIT(1));
            } else if (!m->hold_reset) m->regs[0][0x98/4] &= ~0xc0;
        } else m->regs[bank][off/4] = v;
    }
    return error ? -EIO : 0;
}
static int clk(void *ctx, unsigned clock, bool on) {
    struct model *m = ctx;
    u32 bit;
    bool retain_on = on && (int)clock == m->retained_prepare;
    bool retain_off = !on && (int)clock == m->retained_disable;
    assert(clock < 4);
    if (fail(m)) return -EIO; /* provider rolls back failed prepare */
    if (on) {
        assert(!(m->clk_mask & BIT(clock)));
        m->clk_mask |= BIT(clock);
        if (!retain_on) m->ccf_mask |= BIT(clock);
    } else {
        assert(m->clk_mask & BIT(clock));
        assert(m->ccf_mask & BIT(clock));
        assert((m->regs[0][0x98/4] & 0xc0) == 0xc0);
        assert(!(m->regs[1][0x618/4] & 1));
        m->ccf_mask &= ~BIT(clock);
        if (!retain_off) m->clk_mask &= ~BIT(clock);
    }
    bit = clock == 0 ? BIT(25) : clock == 1 ? BIT(1) : BIT(0);
    if (clock == 3) {
        if (on || retain_off) { m->regs[1][0x1b8/4] |= BIT(18); m->regs[1][0x1bc/4] |= BIT(18); }
        else { m->regs[1][0x1b8/4] &= ~BIT(18); m->regs[1][0x1bc/4] &= ~BIT(18); }
    } else {
        unsigned en = clock == 0 ? 0x8/4 : 0x48/4;
        unsigned st = clock == 0 ? 0xc/4 : 0x4c/4;
        if (on || retain_off) { m->regs[0][en] |= bit; m->regs[0][st] |= bit; }
        else { m->regs[0][en] &= ~bit; m->regs[0][st] &= ~bit; }
    }
    if (retain_on || retain_off) m->health_fault = true;
    return retain_on ? -EIO : 0;
}
static int supply(void *ctx, bool on) {
    struct model *m = ctx;
    if (fail(m)) return -EIO;
    if (on) { assert(!m->supply_refs); m->supply_refs++; }
    else {
        assert(!m->clk_mask);
        assert(m->supply_refs == 1);
        assert((m->regs[0][0x98/4] & 0xc0) == 0xc0);
        m->supply_refs--;
    }
    return 0;
}
static int voltage(void *ctx) { return fail(ctx) ? -EIO : 3200000; }
static int health(void *ctx) { return ((struct model *)ctx)->health_fault ? -EUCLEAN : 0; }
static void delay(void *ctx, unsigned us) { ((struct model *)ctx)->total_delay += us; }
static void stage(void *ctx, unsigned st) { ((struct model *)ctx)->stages |= BIT(st); }
static const struct lya_u2_io io = {rd, wr, clk, supply, voltage, health, delay, stage};
static void init(struct model *m, struct lya_u2_state *s) {
    memset(m, 0, sizeof(*m)); memset(s, 0, sizeof(*s));
    m->retained_prepare = m->retained_disable = -1;
    for (unsigned b=0;b<3;b++) for(unsigned i=0;i<1024;i++)
        m->regs[b][i] = 0xa55a33ccU ^ (i << 16);
    m->regs[0][8/4] &= ~BIT(25); m->regs[0][12/4] &= ~BIT(25);
    m->regs[0][0x48/4] &= ~3; m->regs[0][0x4c/4] &= ~3;
    m->regs[0][0x98/4] |= 0xc0;
    m->regs[1][0x618/4] &= ~(BIT(0)|BIT(5)|BIT(6)|BIT(7));
    m->regs[1][0x1b8/4] &= ~BIT(18); m->regs[1][0x1bc/4] &= ~BIT(18);
    m->regs[1][0x60c/4] |= BIT(12);
    m->regs[2][0xa0/4] &= ~(BIT(1)|BIT(8));
    memcpy(m->initial, m->regs, sizeof(m->regs));
    s->io=&io; s->ctx=m; s->eye=0x00fdfee4;
}
static void restored(struct model *m, struct lya_u2_state *s) {
    assert(!s->active && !s->leased && !s->clocks && !s->supplied);
    assert(!m->clk_mask && !m->ccf_mask && !m->supply_refs);
    for (unsigned i=0;i<5;i++) assert(m->regs[1][lya_u2_sc_offsets[i]/4] ==
                                     m->initial[1][lya_u2_sc_offsets[i]/4]);
    assert(!memcmp(m->regs[0], m->initial[0], sizeof(m->regs[0])));
}
int main(void) {
    struct model m;
    struct lya_u2_state s;
    unsigned cases=0, start_ops, total_ops;
    init(&m,&s); assert(!lya_u2_start(&s)); start_ops=m.operations;
    assert(s.active && s.clocks==4 && s.supplied && m.clk_mask==15);
    assert(m.total_delay >= 10500 && m.stages == (BIT(1)|BIT(2)|BIT(3)));
    assert(!(m.regs[2][0xa0/4]&BIT(1)) && (m.regs[2][0xa0/4]&BIT(8)));
    assert((m.regs[2][4/4]&2) && !(m.regs[2][0x7c/4]&0xf0));
    assert(m.regs[1][0x604/4] == 0x00fdfee4);
    assert(!lya_u2_start(&s)); assert(m.operations==start_ops);
    assert(!lya_u2_stop(&s)); total_ops=m.operations; restored(&m,&s); cases++;
    /* Every operation in successful enable/disable, before/after-effect errors. */
    for(unsigned n=1;n<=total_ops;n++) for(unsigned effect=0;effect<2;effect++) {
        init(&m,&s); m.fail_at=n; m.effect_on_error=effect;
        int r=lya_u2_start(&s);
        if(!r) r=lya_u2_stop(&s);
        assert(m.fail_triggered);
        if(s.faulted) { assert(lya_u2_start(&s)==-EIO); }
        else { assert(r || n>start_ops); restored(&m,&s); }
        cases++;
    }
    /* A persistent MMIO/readback failure cannot claim successful cleanup. */
    for(unsigned n=20;n<start_ops;n++) {
        init(&m,&s); m.fail_at=n; m.permanent_error=true;
        assert(lya_u2_start(&s)<0); assert(!s.active);
        if(s.leased) assert(s.faulted && s.cleanup_error);
        cases++;
    }
    /* Each inherited owner/gate refuses with zero hardware/resource writes. */
    const unsigned bad[][3] = {{0,8,25},{0,12,25},{0,0x48,0},{0,0x48,1},
      {0,0x4c,0},{0,0x4c,1},{0,0x98,6},{0,0x98,7},{1,0x618,0},
      {1,0x618,5},{1,0x618,6},{1,0x618,7},{1,0x1b8,18},{1,0x1bc,18}};
    for(unsigned i=0;i<sizeof(bad)/sizeof(bad[0]);i++) {
        init(&m,&s); m.regs[bad[i][0]][bad[i][1]/4] ^= BIT(bad[i][2]);
        assert(lya_u2_start(&s)==-EBUSY);
        assert(!m.writes && !m.misc_reads && !m.clk_mask && !m.supply_refs);
        cases++;
    }
    init(&m,&s); m.hold_reset=true;
    assert(lya_u2_start(&s)==-ETIMEDOUT); restored(&m,&s);
    assert(!m.misc_reads); cases++;
    for(int clock=0;clock<4;clock++) {
        init(&m,&s); m.retained_prepare=clock;
        assert(lya_u2_start(&s)==-EIO);
        assert(s.faulted && s.cleanup_error==-EUCLEAN && s.clocks==(unsigned)clock);
        assert(m.ccf_mask==BIT(clock)-1 && m.clk_mask==(BIT(clock+1)-1));
        assert(s.supplied && m.supply_refs==1);
        assert((m.regs[0][0x98/4]&0xc0)==0xc0);
        assert(!(m.regs[1][0x618/4]&1)); cases++;
        init(&m,&s); assert(!lya_u2_start(&s)); m.retained_disable=clock;
        assert(lya_u2_stop(&s)==-EUCLEAN);
        assert(s.faulted && s.clocks==(unsigned)clock);
        assert(m.ccf_mask==BIT(clock)-1 && m.clk_mask==(BIT(clock+1)-1));
        assert(s.supplied && m.supply_refs==1); cases++;
    }
    printf("{\"status\":\"passed\",\"cases\":%u,\"enable_operations\":%u,"
           "\"enable_disable_operations\":%u}\n",cases,start_ops,total_ops);
}
'''

ADAPTER_PREFIX = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define __iomem
#include "lya-usb2-phy-core.h"
struct lya_usb2_phy { void *base[3]; };
static unsigned reads, writes;
static u32 readl(void *p) { reads++; return *(u32 *)p; }
static void writel(u32 v, void *p) { writes++; *(u32 *)p=v; }
'''

ADAPTER_SUFFIX = r'''
int main(void) {
    u32 mem[3][1024]={{0}}, value;
    struct lya_usb2_phy p={{mem[0],mem[1],mem[2]}};
    unsigned cases=0;
    /* Actual adapter's complete allowlist, including every unaligned offset. */
    for(unsigned bank=0;bank<5;bank++) for(unsigned off=0;off<4096;off++) {
        bool allowed = (bank==0 && (off==8||off==12||off==0x48||off==0x4c||off==0x98)) ||
          (bank==1 && (off==0x1b8||off==0x1bc||off==0x600||off==0x604||off==0x608||off==0x60c||off==0x610||off==0x618)) ||
          (bank==2 && (off==0||off==4||off==0x7c||off==0xa0||off==0x30||off==0x34||off==0x3c));
        assert(lya_usb2_read_allowed(bank,off)==allowed);
        if(!allowed) { reads=0; assert(lya_usb2_read(&p,bank,off,&value)==-EINVAL); assert(!reads); }
        cases++;
    }
    /* Each access gate protects the MMIO path both for reads and writes. */
    for(unsigned bit=0;bit<5;bit++) {
        mem[0][12/4]=BIT(25); mem[0][0x4c/4]=3; mem[0][0x98/4]=0;
        if(bit==0) mem[0][12/4]=0;
        if(bit==1) mem[0][0x4c/4]&=~1;
        if(bit==2) mem[0][0x4c/4]&=~2;
        if(bit==3) mem[0][0x98/4]|=BIT(6);
        if(bit==4) mem[0][0x98/4]|=BIT(7);
        writes=0;
        assert(lya_usb2_read(&p,2,0,&value)==-EHOSTDOWN);
        assert(lya_usb2_write(&p,2,0,0xc0)==-EHOSTDOWN && !writes); cases++;
    }
    mem[0][12/4]=BIT(25); mem[0][0x4c/4]=3; mem[0][0x98/4]=0;
    const unsigned entries[][3]={{1,0x600,0x360},{1,0x604,0xffffffff},
      {1,0x608,1},{1,0x60c,0x1018},{1,0x618,1},{2,0,0xc0},{2,4,2},
      {2,0x7c,0xf0},{2,0xa0,0x102},{1,0x610,0x1e},{2,0x30,0x300},{2,0x34,1}};
    for(unsigned i=0;i<sizeof(entries)/sizeof(entries[0]);i++) {
        unsigned bank=entries[i][0],off=entries[i][1],mask=entries[i][2];
        assert(lya_usb2_write_mask(bank,off)==mask);
        for(unsigned bit=0;bit<32;bit++) {
            mem[bank][off/4]=0; writes=0;
            bool allowed=(mask & BIT(bit)) && !(bank==2 && off==0xa0 && bit==1);
            int ret=lya_usb2_write(&p,bank,off,BIT(bit));
            assert(ret == (allowed ? 0 : -EPERM));
            assert(writes == (allowed ? 1U:0U)); cases++;
        }
    }
    for(unsigned bank=0;bank<5;bank++) for(unsigned off=0;off<4096;off+=4) {
        bool allowed=bank==0 ? off==0x90||off==0x94 : lya_usb2_write_mask(bank,off)!=0;
        if(!allowed) { writes=0; assert(lya_usb2_write(&p,bank,off,0)==-EINVAL); assert(!writes); }
        cases++;
    }
    assert(!lya_usb2_write(&p,0,0x90,0xc0));
    assert(!lya_usb2_write(&p,0,0x94,0xc0));
    for(unsigned bit=0;bit<32;bit++) {
        writes=0;
        assert(lya_usb2_write(&p,0,0x90,BIT(bit))==-EINVAL);
        assert(!writes); cases++;
    }
    /* Exercise core too so production static functions are not unused. */
    (void)lya_u2_start; (void)lya_u2_stop;
    printf("{\"status\":\"passed\",\"cases\":%u}\n",cases);
}
'''

CLOCK_PREFIX = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define __iomem
#include "lya-usb2-phy-core.h"
struct clk { unsigned id, refs, disable_calls; };
struct lya_usb2_phy {
    void *base[3]; struct clk *clocks[4]; bool clock_fault;
};
static struct lya_usb2_phy *current;
static int bad_prepare, bad_disable, provider_fault;
static unsigned supply_refs;
static u32 readl(void *p) { return *(u32 *)p; }
static unsigned long clk_get_rate(struct clk *c) {
    return c->id < 2 ? 237142857 : 19200000;
}
static void gate(struct clk *c, bool on) {
    unsigned bank = c->id==3 ? 1:0;
    unsigned off = c->id==0 ? 8 : c->id==3 ? 0x1b8 : 0x48;
    unsigned bit = c->id==0 ? BIT(25) : c->id==3 ? BIT(18) : c->id==1 ? 2:1;
    u32 *mem = current->base[bank];
    if(on) { mem[off/4]|=bit;mem[(off+4)/4]|=bit; }
    else { mem[off/4]&=~bit;mem[(off+4)/4]&=~bit; }
}
static int clk_prepare_enable(struct clk *c) {
    gate(c,true);
    if((int)c->id == bad_prepare) { provider_fault=-EUCLEAN;return -EIO; }
    c->refs++;return 0;
}
static void clk_disable_unprepare(struct clk *c) {
    assert(c->refs); c->refs--; c->disable_calls++;
    if((int)c->id==bad_disable) provider_fault=-EUCLEAN;
    else gate(c,false);
}
static int lya_usb_clocks_health(struct clk *c) { assert(c==current->clocks[0]);return provider_fault; }
'''

CLOCK_SUFFIX = r'''
static int clock_read(void *ctx,unsigned bank,u32 off,u32 *v) {
    struct lya_usb2_phy *p=ctx;
    if(bank==2) {
        u32 *r=p->base[0];
        assert(r[12/4]&BIT(25));assert((r[0x4c/4]&3)==3);assert(!(r[0x98/4]&0xc0));
    }
    *v=*(u32 *)(p->base[bank]+off);return 0;
}
static int clock_write(void *ctx,unsigned bank,u32 off,u32 v) {
    struct lya_usb2_phy *p=ctx;u32 *r=p->base[0];
    if(bank==0 && off==0x90) {
        r[0x98/4]|=v;*((u32 *)(p->base[2]+0xa0))&=~0x102U;
    } else if(bank==0 && off==0x94) r[0x98/4]&=~v;
    else *((u32 *)(p->base[bank]+off))=v;
    return 0;
}
static int clock_supply(void *ctx,bool on) {
    (void)ctx;
    if(on) supply_refs++;else {assert(supply_refs);supply_refs--;}
    return 0;
}
static int clock_voltage(void *ctx) { (void)ctx;return 3200000; }
static void clock_delay(void *ctx,unsigned us) { (void)ctx;(void)us; }
static void clock_stage(void *ctx,unsigned st) { (void)ctx;(void)st; }
static const struct lya_u2_io clock_io = {
    clock_read,clock_write,lya_usb2_clock,clock_supply,clock_voltage,
    lya_usb2_health,clock_delay,clock_stage
};
static void setup(struct lya_usb2_phy *p,struct lya_u2_state *s,
                  u32 mem[3][1024],struct clk clks[4]) {
    memset(mem,0,3*1024*sizeof(u32));mem[0][0x98/4]=0xc0;
    memset(p,0,sizeof(*p));memset(s,0,sizeof(*s));memset(clks,0,4*sizeof(*clks));
    for(unsigned i=0;i<3;i++)p->base[i]=mem[i];
    for(unsigned i=0;i<4;i++){clks[i].id=i;p->clocks[i]=&clks[i];}
    s->io=&clock_io;s->ctx=p;s->eye=0x00fdfee4;
    current=p;bad_prepare=bad_disable=-1;provider_fault=0;supply_refs=0;
}
int main(void) {
    struct lya_usb2_phy p;struct lya_u2_state s;
    struct clk clks[4];u32 mem[3][1024];unsigned cases=0;
    setup(&p,&s,mem,clks);assert(!lya_u2_start(&s));assert(!lya_u2_stop(&s));
    assert(!supply_refs);for(unsigned i=0;i<4;i++)assert(!clks[i].refs);cases++;
    for(int bad=0;bad<4;bad++) {
        setup(&p,&s,mem,clks);bad_prepare=bad;
        assert(lya_u2_start(&s)==-EIO);assert(s.faulted&&s.cleanup_error==-EUCLEAN);
        assert(s.clocks==(unsigned)bad && supply_refs==1);
        for(int i=0;i<4;i++) {
            assert(clks[i].refs==(i<bad?1U:0U));
            assert(!clks[i].disable_calls); /* No CCF put of failed prepare. */
        }
        assert((mem[0][0x98/4]&0xc0)==0xc0 && !(mem[1][0x618/4]&1));cases++;
        setup(&p,&s,mem,clks);assert(!lya_u2_start(&s));bad_disable=bad;
        assert(lya_u2_stop(&s)==-EUCLEAN);assert(s.faulted&&supply_refs==1);
        assert(s.clocks==(unsigned)bad);
        for(int i=0;i<4;i++) {
            assert(clks[i].refs==(i<bad?1U:0U));
            assert(clks[i].disable_calls==(i>=bad?1U:0U));
        }
        /* Failed void unprepare consumed that CCF ref; earlier ones remain. */
        assert(p.clock_fault);assert(lya_u2_start(&s)==-EIO);cases++;
    }
    setup(&p,&s,mem,clks);provider_fault=-EUCLEAN;
    assert(lya_u2_start(&s)==-EUCLEAN && !s.leased && !supply_refs);cases++;
    printf("{\"status\":\"passed\",\"cases\":%u,"
           "\"exact_adapter_callbacks_composed_with_production_core\":true}\n",cases);
}
'''


def extract_function(source, name):
    match = re.search(r"^static [^\n]*\b" + re.escape(name) + r"\(", source, re.M)
    if not match:
        raise ValueError("missing actual source function " + name)
    start = source.index("{", match.start())
    depth = 1
    pos = start + 1
    while depth:
        depth += (source[pos] == "{") - (source[pos] == "}")
        pos += 1
    return source[match.start():pos] + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", type=Path)
    args = ap.parse_args()
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix="lya-usb2-test-") as td:
        d = Path(td)
        (d / "linux").mkdir()
        (d / "linux/types.h").write_text("#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32;\n")
        (d / "linux/bitops.h").write_text("#define BIT(n) (1U << (n))\n")
        (d / "linux/errno.h").write_text("#include <asm-generic/errno.h>\n")
        (d / "test.c").write_text(TEST)
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2",
                        "-I" + str(d), "-I" + str(here), str(d / "test.c"),
                        "-o", str(d / "test")], check=True)
        result = json.loads(subprocess.check_output([str(d / "test")], text=True))
        source = (here / "lya-usb2-phy.c").read_text()
        functions = "\n".join(extract_function(source, name) for name in (
            "lya_usb2_misc_accessible", "lya_usb2_read_allowed", "lya_usb2_read",
            "lya_usb2_write_mask", "lya_usb2_write"))
        bc = (here / "lya-usb2-bc12.h").read_text()
        bc_defines = bc[bc.index('#define LYA_BC_CTRL0'):bc.index('/* SESSION')]
        (d / "adapter.c").write_text(ADAPTER_PREFIX + bc_defines + functions + ADAPTER_SUFFIX)
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                        "-I" + str(d), "-I" + str(here), str(d / "adapter.c"),
                        "-o", str(d / "adapter")], check=True)
        result["actual_adapter_mmio_functions"] = json.loads(
            subprocess.check_output([str(d / "adapter")], text=True))
        functions = "\n".join(extract_function(source, name) for name in (
            "lya_usb2_clock", "lya_usb2_health"))
        (d / "clock.c").write_text(CLOCK_PREFIX + functions + CLOCK_SUFFIX)
        subprocess.run(["cc", "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-O2",
                        "-I" + str(d), "-I" + str(here), str(d / "clock.c"),
                        "-o", str(d / "clock")], check=True)
        result["actual_adapter_ccf_retention"] = json.loads(
            subprocess.check_output([str(d / "clock")], text=True))
    result["source_sha256"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted(here.glob("lya-usb2-*")) if p.is_file()}
    result["scope"] = "Actual production transaction and exact adapter MMIO functions compiled against mocks; complete kernel adapter/glue build and hardware remain separate gates."
    rendered = json.dumps(result, indent=2) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(rendered)
    print(rendered, end="")


if __name__ == "__main__":
    main()
