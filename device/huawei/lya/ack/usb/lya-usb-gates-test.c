/* SPDX-License-Identifier: GPL-2.0-only */
/* Tests execute production inline transactions, with adversarial register IO. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "lya-usb-gates-core.h"

static unsigned int assertions, cases;
#define CHECK(x) do { assertions++; if (!(x)) { \
 fprintf(stderr, "line %u: %s\n", __LINE__, #x); exit(1); } } while (0)
struct fixture {
 const struct lya_gate_desc *d;
 struct lya_gate_io io;
 struct lya_gate_dependencies dep;
 struct lya_gate_lease lease;
 u32 regs[3][1024];
 unsigned int writes, reads, delays, dropped, poison_after;
 int parents, volts, fail_parent, fail_voltage, fail_release;
 char events[64]; unsigned int nevents;
};
static void event(struct fixture *f, char c)
{
 CHECK(f->nevents + 1 < sizeof(f->events));
 f->events[f->nevents++] = c;
}
static u32 read_reg(void *arg, enum lya_gate_block block, unsigned int offset)
{
 struct fixture *f = arg;
 u32 value;
 CHECK(block == f->d->block);
 CHECK(offset == f->d->latch || offset == f->d->status);
 f->reads++;
 value = f->regs[block][offset / 4];
 if (f->poison_after && f->writes >= f->poison_after && !(f->reads & 1))
  value ^= f->d->mask;
 return value;
}
static void write_reg(void *arg, enum lya_gate_block block, unsigned int offset, u32 value)
{
 struct fixture *f = arg;
 const struct lya_gate_desc *d = f->d;
 bool enabled;
 CHECK(block == d->block);
 CHECK(offset == d->set || offset == d->clear);
 if (d->hiword) {
  CHECK((value >> 16) == d->mask);
  CHECK((value & 65535) == 0 || (value & 65535) == d->mask);
  enabled = !!(value & d->mask);
 } else {
  CHECK(value == d->mask);
  enabled = offset == d->set;
 }
 f->writes++;
 CHECK(f->writes < 32);
 event(f, enabled ? '+' : '-');
 if (f->dropped & (1U << f->writes))
  return;
 if (enabled) {
  f->regs[block][d->latch / 4] |= d->mask;
  if (!d->shared_status_mask)
   f->regs[block][d->status / 4] |= d->mask;
 } else {
  f->regs[block][d->latch / 4] &= ~d->mask;
  if (!d->shared_status_mask)
   f->regs[block][d->status / 4] &= ~d->mask;
 }
}
static void delay(void *arg) { ((struct fixture *)arg)->delays++; }
static int parent_get(void *arg)
{
 struct fixture *f = arg;
 event(f, 'P');
 if (f->fail_parent) return -ENODEV;
 f->parents++; CHECK(f->parents == 1); return 0;
}
static void parent_put(void *arg)
{
 struct fixture *f = arg;
 event(f, 'p'); CHECK(f->parents == 1); f->parents--;
}
static int voltage_get(void *arg)
{
 struct fixture *f = arg;
 event(f, 'V');
 if (f->fail_voltage) return -ERANGE;
 f->volts++; CHECK(f->volts == 1); return 0;
}
static int voltage_put(void *arg)
{
 struct fixture *f = arg;
 event(f, 'v'); CHECK(f->volts == 1);
 if (f->fail_release) return -EIO;
 f->volts--; return 0;
}
static void init(struct fixture *f, unsigned int id)
{
 unsigned int block, offset;
 memset(f, 0, sizeof(*f));
 f->d = &lya_gate_descs[id];
 for (block = 0; block < 3; block++)
  for (offset = 0; offset < 1024; offset++)
   f->regs[block][offset] = 0xa5a5a5a5U & ~f->d->mask;
 f->io = (struct lya_gate_io) { f, read_reg, write_reg, delay };
 f->dep = (struct lya_gate_dependencies) { f, parent_get, parent_put, voltage_get, voltage_put };
 cases++;
}
static int prepare(struct fixture *f, bool voltage)
{
 return lya_gate_prepare(&f->io, f->d, &f->dep, &f->lease, voltage);
}
static int release(struct fixture *f)
{
 return lya_gate_unprepare(&f->io, f->d, &f->dep, &f->lease);
}
static void neighbors(const struct fixture *f)
{
 unsigned int block, offset;
 for (block = 0; block < 3; block++)
  for (offset = 0; offset < 1024; offset++)
   CHECK((f->regs[block][offset] & ~f->d->mask) == (0xa5a5a5a5U & ~f->d->mask));
}
static void gate_cases(unsigned int id)
{
 struct fixture f;
 unsigned int writes;
 bool top = id == 5;
 init(&f, id);
 CHECK(prepare(&f, top) == 0);
 CHECK(f.lease.gate.held && f.lease.gate.changed && !f.lease.gate.faulted);
 CHECK(f.parents == 1 && f.volts == (int)top);
 CHECK(release(&f) == 0);
 CHECK(!f.lease.gate.held && !f.lease.pin_held && !f.lease.voltage_held);
 CHECK(f.parents == 0 && f.volts == 0);
 CHECK(!strcmp(f.events, top ? "VP+-vp" : "P+-p"));
 CHECK(f.writes == 2 && f.delays == 0);
 CHECK(release(&f) == 0 && f.writes == 2); neighbors(&f);

 init(&f, id);
 f.regs[f.d->block][f.d->latch / 4] |= f.d->mask;
 f.regs[f.d->block][f.d->status / 4] |= f.d->mask;
 CHECK(prepare(&f, top) == (f.d->shared ? 0 : -EBUSY));
 CHECK(!f.lease.gate.changed && !f.writes);
 if (f.d->shared) CHECK(release(&f) == 0);
 CHECK(f.parents == 0 && f.volts == 0 && !f.writes);
 CHECK(f.regs[f.d->block][f.d->latch / 4] & f.d->mask); neighbors(&f);

 init(&f, id); f.dropped = 1U << 1;
 CHECK(prepare(&f, top) == -ETIMEDOUT);
 CHECK(!f.lease.gate.held && !f.lease.gate.faulted);
 CHECK(f.parents == 0 && f.volts == 0 && f.delays == 100);
 CHECK(f.writes == 2); neighbors(&f);

 init(&f, id); f.poison_after = 1; f.dropped = 1U << 2;
 CHECK(prepare(&f, top) == -ETIMEDOUT);
 CHECK(f.lease.gate.held && f.lease.gate.faulted);
 CHECK(f.parents == 1 && f.volts == (int)top && f.delays == 200);
 writes = f.writes;
 CHECK(release(&f) == -EIO && f.writes == writes);
 CHECK(prepare(&f, top) == -EIO && f.writes == writes);
 CHECK(f.parents == 1 && f.volts == (int)top); neighbors(&f);

 init(&f, id);
 CHECK(prepare(&f, top) == 0); f.dropped = 1U << 2;
 CHECK(release(&f) == -ETIMEDOUT);
 CHECK(f.lease.gate.held && !f.lease.gate.faulted && f.parents == 1);
 CHECK(f.volts == (int)top && f.writes == 3 && f.delays == 100);
 /* CCF may call prepare again after an unprepare failure: reuse retained pin. */
 CHECK(prepare(&f, top) == 0 && f.parents == 1 && f.volts == (int)top);
 CHECK(f.writes == 3);
 CHECK(release(&f) == 0 && f.parents == 0 && f.volts == 0); neighbors(&f);

 init(&f, id); CHECK(prepare(&f, top) == 0); f.poison_after = 2;
 CHECK(release(&f) == -ETIMEDOUT);
 CHECK(f.lease.gate.held && f.lease.gate.faulted && f.parents == 1);
 CHECK(f.volts == (int)top && f.delays == 200); neighbors(&f);

 init(&f, id); f.fail_parent = 1;
 CHECK(prepare(&f, top) == -ENODEV);
 CHECK(f.parents == 0 && f.volts == 0 && !f.writes);
 CHECK(!strcmp(f.events, top ? "VPv" : "P"));

 if (!f.d->hiword) {
  init(&f, id); f.regs[f.d->block][f.d->status / 4] |= f.d->mask;
  CHECK(prepare(&f, top) == -EIO && !f.writes && f.parents == 0);
 }
 if (f.d->shared) {
  init(&f, id);
  f.regs[f.d->block][f.d->latch / 4] |= f.d->mask;
  f.regs[f.d->block][f.d->status / 4] |= f.d->mask;
  CHECK(prepare(&f, top) == 0);
  f.regs[f.d->block][f.d->latch / 4] &= ~f.d->mask;
  CHECK(release(&f) == -EIO && f.lease.gate.faulted && f.parents == 1);
  CHECK(!f.writes);
 }
}
static void socp_cases(void)
{
 struct fixture f;
 const u32 ap_vote = 1U << 28;
 const u32 modem_vote = 1U << 29;
 const u32 shared_status = 1U << 26;

 init(&f, LYA_GATE_DESC_SOCP);
 f.regs[LYA_GATE_CRG][0x018 / 4] = ap_vote | modem_vote;
 f.regs[LYA_GATE_CRG][0x01c / 4] = shared_status;
 CHECK(prepare(&f, false) == 0 && !f.lease.gate.changed && !f.writes);
 CHECK(release(&f) == 0 && !f.writes);
 CHECK(f.regs[LYA_GATE_CRG][0x018 / 4] == (ap_vote | modem_vote));

 init(&f, LYA_GATE_DESC_SOCP);
 f.regs[LYA_GATE_CRG][0x018 / 4] = modem_vote;
 f.regs[LYA_GATE_CRG][0x01c / 4] = shared_status;
 CHECK(prepare(&f, false) == 0 && f.lease.gate.changed && f.writes == 1);
 CHECK(f.regs[LYA_GATE_CRG][0x018 / 4] == (ap_vote | modem_vote));
 CHECK(release(&f) == 0 && f.writes == 2 && !f.parents);
 CHECK(f.regs[LYA_GATE_CRG][0x018 / 4] == modem_vote);
 CHECK(f.regs[LYA_GATE_CRG][0x01c / 4] == shared_status);

 init(&f, LYA_GATE_DESC_SOCP);
 f.regs[LYA_GATE_CRG][0x018 / 4] = ap_vote;
 f.regs[LYA_GATE_CRG][0x01c / 4] = ap_vote;
 CHECK(prepare(&f, false) == -EIO && !f.writes && !f.parents);

 init(&f, LYA_GATE_DESC_SOCP);
 f.regs[LYA_GATE_CRG][0x018 / 4] = 0;
 f.regs[LYA_GATE_CRG][0x01c / 4] = 0;
 CHECK(prepare(&f, false) == -ETIMEDOUT);
 CHECK(f.writes == 2 && !f.parents && !f.lease.gate.held);
 CHECK(f.regs[LYA_GATE_CRG][0x018 / 4] == 0);
}
static void voltage_cases(void)
{
 struct fixture f;
 init(&f, 5); f.fail_voltage = 1;
 CHECK(prepare(&f, true) == -ERANGE && !f.writes && f.parents == 0 && f.volts == 0);
 CHECK(!strcmp(f.events, "V"));
 init(&f, 5); f.fail_parent = f.fail_release = 1;
 CHECK(prepare(&f, true) == -ENODEV && f.lease.poisoned);
 CHECK(f.volts == 1 && !f.parents && !f.writes);
 CHECK(prepare(&f, true) == -EIO && !f.writes);
 init(&f, 5); f.dropped = 1U << 1; f.fail_release = 1;
 CHECK(prepare(&f, true) == -ETIMEDOUT && f.lease.poisoned);
 CHECK(f.volts == 1 && !f.parents && !f.lease.gate.held);
 init(&f, 5); CHECK(prepare(&f, true) == 0); f.fail_release = 1;
 CHECK(release(&f) == -EIO && f.lease.poisoned);
 CHECK(f.volts == 1 && f.parents == 1 && !f.lease.gate.held);
 CHECK(prepare(&f, true) == -EIO && f.writes == 2);
 f.fail_release = 0;
 CHECK(release(&f) == 0 && f.volts == 0 && f.parents == 0);
 CHECK(prepare(&f, true) == -EIO); /* failure poison never clears silently */
}
static u32 pll0(unsigned int ref, unsigned int fb, unsigned int p1, unsigned int p2)
{
 return 1 | ref << 2 | fb << 8 | p1 << 20 | p2 << 23;
}
static void pll_cases(void)
{
 u32 c0 = pll0(1, 43, 1, 1), c1 = (1U << 26) | 0x3aaaaa;
 unsigned int ref, p1, p2, status;
 cases++;
 CHECK(lya_gates_pll_rate(c0, c1, 7, 38400000) == 1659999998);
 CHECK(lya_gates_pll_rate(c0, c1 | (1U << 24), 7, 38400000) == 1651200000);
 CHECK(lya_gates_pll_rate(c0, c1, 7, 24000000) == 0);
 CHECK(lya_gates_pll_rate(c0 ^ 1, c1, 7, 38400000) == 0);
 CHECK(lya_gates_pll_rate(c0 | 2, c1, 7, 38400000) == 0);
 CHECK(lya_gates_pll_rate(c0, c1 & ~(1U << 26), 7, 38400000) == 0);
 for (status = 0; status < 16; status++)
  CHECK(!!lya_gates_pll_rate(c0, c1, status, 38400000) == (status == 7));
 CHECK(lya_gates_pll_rate(c0, c1, 0xfffffff7U, 38400000) == 1659999998);
 CHECK(lya_gates_pll_rate(pll0(0, 43, 1, 1), c1, 7, 38400000) == 0);
 CHECK(lya_gates_pll_rate(pll0(1, 0, 1, 1), c1, 7, 38400000) == 0);
 CHECK(lya_gates_pll_rate(pll0(1, 43, 0, 1), c1, 7, 38400000) == 0);
 CHECK(lya_gates_pll_rate(pll0(1, 43, 1, 0), c1, 7, 38400000) == 0);
 for (ref = 1; ref <= 63; ref++)
  for (p1 = 1; p1 <= 7; p1++)
   for (p2 = 1; p2 <= 7; p2++) {
    u64 expected = (38400000ULL * 4095ULL) / (ref * p1 * p2);
    CHECK(lya_gates_pll_rate(pll0(ref, 4095, p1, p2), 5U << 24, 7, 38400000) == expected);
   }
}
int main(void)
{
 unsigned int id;
 for (id = 0; id < sizeof(lya_gate_descs) / sizeof(lya_gate_descs[0]); id++)
  if (id != LYA_GATE_DESC_SOCP) gate_cases(id);
 socp_cases(); voltage_cases(); pll_cases();
 printf("{\"result\":\"pass\",\"cases\":%u,\"assertions\":%u}\n", cases, assertions);
 return 0;
}
