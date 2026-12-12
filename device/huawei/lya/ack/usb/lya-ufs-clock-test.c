/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include "lya-ufs-clock-core.h"

struct model {
	u32 latch, status, divisor, original;
	unsigned int writes, drop, delays, pins, parent_fail, change_on_pin, corrupt_div;
};
static u32 rd(void *arg, enum lya_gate_block block, unsigned int reg)
{
	struct model *m = arg;
	assert(block == LYA_GATE_SC);
	switch (reg) {
	case 0x1b8: return m->latch;
	case 0x1bc: return m->status;
	case 0x274: return m->divisor;
	default: assert(0); return 0;
	}
}
static void wr(void *arg, enum lya_gate_block block, unsigned int reg, u32 value)
{
	struct model *m = arg;
	assert(block == LYA_GATE_SC);
	unsigned int index = m->writes++;
	if (reg == 0x274) {
		assert(value == 0x003f0007);
		assert(!(m->latch & (1U << 14)) && !(m->status & (1U << 14)));
		m->divisor = (m->divisor & ~63U) | (m->corrupt_div ? 6 : 7);
	} else {
		assert((reg == 0x1b0 || reg == 0x1b4) && value == (1U << 14));
		if (!(m->drop & (1U << index))) {
			if (reg == 0x1b0) { m->latch |= value; m->status |= value; }
			else { m->latch &= ~value; m->status &= ~value; }
		}
	}
	/* USB2 bit18 and every other shared bit must survive all operations. */
	assert((m->latch & ~(1U << 14)) == (m->original & ~(1U << 14)));
	assert((m->status & ~(1U << 14)) == (m->original & ~(1U << 14)));
}
static void delay(void *arg) { ((struct model *)arg)->delays++; }
static int pin(void *arg)
{
	struct model *m = arg;
	if (m->parent_fail) return -EAGAIN;
	m->pins++;
	if (m->change_on_pin) m->divisor ^= 1;
	return 0;
}
static void unpin(void *arg)
{
	struct model *m = arg;
	assert(m->pins); m->pins--;
}
static struct model init(bool on)
{
	u32 bits = 0xa5a50000 | (on ? 1U << 14 : 0);
	return (struct model){.latch=bits, .status=bits, .original=bits, .divisor=0x80000107};
}
static int prepare(struct model *m, struct lya_gate_lease *s)
{
	struct lya_gate_io io={m,rd,wr,delay};
	struct lya_gate_dependencies deps={.context=m,.parent_get=pin,.parent_put=unpin};
	return lya_ufs_clock_prepare(&io,&deps,s);
}
static int release(struct model *m, struct lya_gate_lease *s)
{
	struct lya_gate_io io={m,rd,wr,delay};
	struct lya_gate_dependencies deps={.context=m,.parent_get=pin,.parent_put=unpin};
	return lya_ufs_clock_unprepare(&io,&deps,s);
}
int main(void)
{
	unsigned int cases=0;
	for (unsigned int on=0;on<2;on++) {
		struct model m=init(on); struct lya_gate_lease s={0};
		assert(prepare(&m,&s)==0 && m.writes==3 && m.pins==1);
		assert(prepare(&m,&s)==0 && m.writes==3 && m.pins==1);
		assert(release(&m,&s)==0 && m.pins==0 && m.latch==m.original);
		assert(release(&m,&s)==0 && !m.pins);
		assert(prepare(&m,&s)==0 && m.pins==1);
		assert(release(&m,&s)==0 && !m.pins); cases++;
		for (unsigned int mask=0;mask<32;mask++) {
			m=init(on); m.drop=mask; s=(struct lya_gate_lease){0};
			int result=prepare(&m,&s);
			if (result) {
				assert(result==-ETIMEDOUT && s.poisoned && s.gate.faulted && m.pins==1);
				unsigned int writes=m.writes;
				assert(prepare(&m,&s)==-EIO && release(&m,&s)==-EIO && m.writes==writes);
			} else {
				result=release(&m,&s);
				if (result) assert(m.pins==1 && s.gate.held);
				else assert(m.pins==0 && m.latch==m.original);
			}
			assert(m.delays<=300 && m.writes<=5); cases++;
		}
		m=init(on); s=(struct lya_gate_lease){0}; m.corrupt_div=1;
		assert(prepare(&m,&s)==-EIO && s.poisoned && m.pins==1); cases++;
		m=init(on); s=(struct lya_gate_lease){0}; m.parent_fail=1;
		assert(prepare(&m,&s)==-EAGAIN && !m.writes && !m.pins && !s.poisoned); cases++;
		m=init(on); s=(struct lya_gate_lease){0}; m.change_on_pin=1;
		assert(prepare(&m,&s)==-EAGAIN && !m.writes && !m.pins && !s.poisoned); cases++;
		m=init(on); s=(struct lya_gate_lease){0}; m.status^=1U<<14;
		assert(prepare(&m,&s)==-EIO && !m.writes && !m.pins); cases++;
		m=init(on); s=(struct lya_gate_lease){0};
		assert(prepare(&m,&s)==0); m.divisor^=1;
		assert(release(&m,&s)==-EIO && m.pins==1 && s.poisoned); cases++;
	}
	for (unsigned int value=0;value<512;value++) {
		if ((value&0x13f)==0x107) continue;
		struct model m=init(true); struct lya_gate_lease s={0}; m.divisor=value;
		assert(prepare(&m,&s)==-ERANGE && !m.writes && !m.pins && !s.poisoned); cases++;
	}
	printf("{\"result\":\"pass\",\"cases\":%u}\n", cases);
}
