/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "lya-cfc-clock-core.h"

struct fixture {
	u32 divider;
	unsigned int parents, volts, gets, writes;
	int parent_error, voltage_error, release_error;
	bool drift;
	char order[16];
	unsigned int events;
};
static void event(struct fixture *f, char what) { assert(f->events < 16); f->order[f->events++] = what; }
static u32 read_reg(void *context, enum lya_gate_block block, unsigned int offset)
{
	struct fixture *f = context;
	assert(block == LYA_GATE_CRG && offset == 0x0ec);
	return f->divider;
}
static void forbidden_write(void *context, enum lya_gate_block block, unsigned int offset, u32 value)
{
	(void)block; (void)offset; (void)value;
	++((struct fixture *)context)->writes;
	assert(false);
}
static void delay(void *context) { (void)context; }
static int parent_get(void *context)
{
	struct fixture *f = context; event(f,'P');
	if (f->parent_error) return f->parent_error;
	++f->parents; return 0;
}
static void parent_put(void *context)
{
	struct fixture *f = context; assert(f->parents); event(f,'p'); --f->parents;
}
static int voltage_get(void *context)
{
	struct fixture *f = context; event(f,'V'); ++f->gets;
	if (f->voltage_error) return f->voltage_error;
	++f->volts;
	if (f->drift) f->divider = 0;
	return 0;
}
static int voltage_put(void *context)
{
	struct fixture *f = context; event(f,'v'); assert(f->volts);
	if (f->release_error) return f->release_error;
	--f->volts; return 0;
}
int main(void)
{
	for (unsigned int scenario = 0; scenario < 6; ++scenario) {
		struct fixture f = { .divider = 0x2000 };
		struct lya_gate_lease lease = { 0 };
		struct lya_gate_io io = { &f,read_reg,forbidden_write,delay };
		struct lya_gate_dependencies dep = { &f,parent_get,parent_put,voltage_get,voltage_put };
		if (scenario == 1) f.divider = 0;
		if (scenario == 2) f.parent_error = -EBUSY;
		if (scenario == 3) f.voltage_error = -ETIMEDOUT;
		if (scenario == 4) f.drift = true;
		if (scenario == 5) f.release_error = -EIO;
		int ret = lya_cfc_clock_prepare(&io,&dep,&lease);
		if (scenario == 0 || scenario == 5) {
			assert(ret == 0 && f.parents == 1 && f.volts == 1);
			unsigned int events = f.events;
			assert(lya_cfc_clock_prepare(&io,&dep,&lease) == 0 && f.events == events);
			ret = lya_cfc_clock_unprepare(&dep,&lease);
			if (scenario == 0) {
				assert(!ret && !f.parents && !f.volts);
				assert(f.events == 4 && !memcmp(f.order,"PVvp",4));
			} else {
				assert(ret == -EIO && lease.poisoned && f.parents == 1 && f.volts == 1);
			}
		} else {
			assert(ret < 0);
			if (scenario <= 2) assert(!f.parents && !f.volts && !lease.poisoned);
			else assert(lease.poisoned && f.parents == 1);
		}
		if (lease.poisoned) {
			unsigned int events = f.events;
			assert(lya_cfc_clock_prepare(&io,&dep,&lease) == -EIO);
			assert(lya_cfc_clock_unprepare(&dep,&lease) == -EIO);
			assert(events == f.events);
		}
		assert(!f.writes);
	}
	puts("CFC_CLOCK_PASS scenarios=6 clock_register_writes=0");
	return 0;
}
