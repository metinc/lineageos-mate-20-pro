/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-trustedcore-cfc-core.h"

struct event { u64 value; unsigned int offset; unsigned char kind, block; };
enum fault { NORMAL, IDLE_STUCK_LOW, ENABLE_STUCK_IDLE, STOP_STUCK_RUNNING,
	FLUSH_STUCK, FIFO_NOT_READY };
struct fixture {
	u32 regs[LYA_TC_CFC_BLOCKS][0x1000 / 4];
	struct event log[1024];
	unsigned int events, delays;
	enum fault fault;
};
static struct fixture a, b, *current_fixture;
static u64 audit_begin, audit_end;

static void record(struct fixture *f, unsigned int kind,
		   enum lya_tc_cfc_block block, unsigned int offset, u64 value)
{
	struct event *entry;

	assert(f->events < 1024);
	entry = &f->log[f->events++];
	entry->kind = kind; entry->block = block; entry->offset = offset; entry->value = value;
}

static u32 read32(void *context, enum lya_tc_cfc_block block, unsigned int offset)
{
	struct fixture *f = context;
	u32 value;

	assert(block < LYA_TC_CFC_BLOCKS && offset < 0x1000 && !(offset & 3));
	if (block == LYA_TC_CLUSTER_ETF && offset == 0x304 && f->fault != FLUSH_STUCK) {
		f->regs[block][offset / 4] &= ~0x40U;
		f->regs[block][0x00c / 4] = f->fault == FIFO_NOT_READY ? 0 : 4;
	}
	value = f->regs[block][offset / 4];
	if (block == LYA_TC_ETM && offset == 0x00c && f->fault == IDLE_STUCK_LOW)
		value &= ~1U;
	record(f, 'R', block, offset, value);
	return value;
}

static void write32(void *context, enum lya_tc_cfc_block block, unsigned int offset, u32 value)
{
	struct fixture *f = context;

	assert(block < LYA_TC_CFC_BLOCKS && offset < 0x1000 && !(offset & 3));
	if (offset != 0xfb0)
		assert(f->regs[block][0xfb0 / 4] == 0xc5acce55);
	record(f, 'W', block, offset, value);
	f->regs[block][offset / 4] = value;
	if (block == LYA_TC_ETM && offset == 0x004) {
		if ((value & 1) && f->fault != ENABLE_STUCK_IDLE)
			f->regs[block][0x00c / 4] = 0;
		if (!(value & 1) && f->fault != STOP_STUCK_RUNNING)
			f->regs[block][0x00c / 4] = 1;
	}
}

static void write64(void *context, enum lya_tc_cfc_block block, unsigned int offset, u64 value)
{
	struct fixture *f = context;

	assert(block < LYA_TC_CFC_BLOCKS && offset <= 0xff8 && !(offset & 7));
	assert(f->regs[block][0xfb0 / 4] == 0xc5acce55);
	record(f, 'Q', block, offset, value);
	f->regs[block][offset / 4] = value;
	f->regs[block][offset / 4 + 1] = value >> 32;
}

static void sync_data(void *context) { record(context, 'M', 0, 0, 0); }
static void sync_instruction(void *context) { record(context, 'I', 0, 0, 0); }
static void relax_io(void *context) { ++((struct fixture *)context)->delays; }
static struct lya_tc_cfc_io io_for(struct fixture *f)
{
	return (struct lya_tc_cfc_io) { f, read32, write32, write64,
		sync_data, sync_instruction, relax_io, 4 };
}

static void decode(void *address, enum lya_tc_cfc_block *block, unsigned int *offset)
{
	uintptr_t delta = (uintptr_t)address - (uintptr_t)current_fixture->regs;

	assert(delta < sizeof(current_fixture->regs));
	*block = delta / 0x1000; *offset = delta % 0x1000;
}
static u32 legacy_read32(void *address)
{
	enum lya_tc_cfc_block block; unsigned int offset;
	decode(address, &block, &offset); return read32(current_fixture, block, offset);
}
static void legacy_write32(u32 value, void *address)
{
	enum lya_tc_cfc_block block; unsigned int offset;
	decode(address, &block, &offset); write32(current_fixture, block, offset, value);
}
static void legacy_write64(u64 value, void *address)
{
	enum lya_tc_cfc_block block; unsigned int offset;
	decode(address, &block, &offset); write64(current_fixture, block, offset, value);
}
#define BIT(n) (1U << (n))
#define __iomem
#define readl_relaxed(addr) legacy_read32(addr)
#define __raw_readl(addr) legacy_read32(addr)
#define writel_relaxed(value, addr) legacy_write32(value, addr)
#define writeq_relaxed(value, addr) legacy_write64(value, addr)
#define mb() sync_data(current_fixture)
#define isb() sync_instruction(current_fixture)
#define dev_err(...) ((void)0)
#define __cfc_audit_start (*(int *)(uintptr_t)audit_begin)
#define __cfc_audit_stop (*(int *)(uintptr_t)audit_end)
struct coresight_platform_data { int cpu; };
struct cfc_coresight_drvdata { void *base; struct coresight_platform_data *pdata; void *dev; };
#include "legacy-cfc.h"

static void initialize(struct fixture *f, int running, u32 funnel_bits)
{
	memset(f, 0, sizeof(*f));
	f->regs[LYA_TC_ETM][0x00c / 4] = !running;
	f->regs[LYA_TC_ETM][0x004 / 4] = running;
	f->regs[LYA_TC_CLUSTER_FUNNEL][0] = funnel_bits;
	f->regs[LYA_TC_TOP_FUNNEL][0] = funnel_bits ^ 0xf0;
}

static void assert_locked(struct fixture *f)
{
	for (unsigned int block = 0; block < LYA_TC_CFC_BLOCKS; ++block)
		assert(f->regs[block][0xfb0 / 4] == 0);
}

static void reference_start_stop(void)
{
	struct coresight_platform_data pdata = { .cpu = 0 };
	struct cfc_coresight_drvdata dev[LYA_TC_CFC_BLOCKS];
	for (unsigned int block = 0; block < LYA_TC_CFC_BLOCKS; ++block)
		dev[block] = (struct cfc_coresight_drvdata) { current_fixture->regs[block], &pdata, NULL };
	cfc_coresight_funnel_prepare(&dev[LYA_TC_TOP_FUNNEL], 0);
	cfc_coresight_etf_prepare(&dev[LYA_TC_CLUSTER_ETF], 0);
	cfc_coresight_funnel_prepare(&dev[LYA_TC_CLUSTER_FUNNEL], 0);
	cfc_coresight_etm_prepare(&dev[LYA_TC_ETM], 0);
	cfc_coresight_etm_flush(&dev[LYA_TC_ETM]);
	cfc_coresight_etf_flush(&dev[LYA_TC_CLUSTER_ETF]);
}

int main(void)
{
	unsigned int traces = 0, failures = 0;
	u32 patterns[] = { 0, 0xffffffff, 0x12345678, 0x800000fe };
	u64 ranges[] = { 0x1000ULL, 0xffffffc008080000ULL, 0xffffff8000200000ULL };
	for (unsigned int running = 0; running < 2; ++running)
		for (unsigned int pattern = 0; pattern < 4; ++pattern)
			for (unsigned int range = 0; range < 3; ++range) {
				struct lya_tc_cfc_state state = { 0 };
				struct lya_tc_cfc_io io = io_for(&a);
				initialize(&a, running, patterns[pattern]);
				initialize(&b, running, patterns[pattern]);
				audit_begin = ranges[range]; audit_end = audit_begin + 0x400;
				assert(lya_tc_cfc_start(&io, &state, audit_begin, audit_end) == 0);
				assert(state.active && !state.faulted);
				unsigned int events = a.events;
				assert(lya_tc_cfc_start(&io, &state, audit_begin, audit_end) == -EBUSY);
				assert(a.events == events);
				assert(lya_tc_cfc_stop(&io, &state) == 0);
				assert(!state.active && !state.faulted);
				current_fixture = &b;
				reference_start_stop();
				assert(a.events == b.events);
				assert(memcmp(a.log, b.log, a.events * sizeof(a.log[0])) == 0);
				assert(memcmp(a.regs, b.regs, sizeof(a.regs)) == 0);
				assert_locked(&a); ++traces;
			}

	for (enum fault fault = IDLE_STUCK_LOW; fault <= FIFO_NOT_READY; ++fault) {
		struct lya_tc_cfc_state state = { 0 };
		struct lya_tc_cfc_io io = io_for(&a);
		initialize(&a, 0, 0);
		if (fault == IDLE_STUCK_LOW || fault == ENABLE_STUCK_IDLE) {
			a.fault = fault;
			assert(lya_tc_cfc_start(&io, &state, 0x1000, 0x2000) == -ETIMEDOUT);
		} else {
			assert(lya_tc_cfc_start(&io, &state, 0x1000, 0x2000) == 0);
			a.fault = fault;
			assert(lya_tc_cfc_stop(&io, &state) == -ETIMEDOUT);
		}
		assert(state.faulted && !state.active);
		if (fault != ENABLE_STUCK_IDLE)
			assert(a.regs[LYA_TC_CLUSTER_ETF][0x020 / 4] == 1);
		unsigned int events = a.events;
		assert(lya_tc_cfc_start(&io, &state, 0x1000, 0x2000) == -EIO);
		assert(lya_tc_cfc_stop(&io, &state) == -EIO);
		assert(events == a.events && a.delays <= 2 * io.poll_limit);
		assert_locked(&a); ++failures;
	}
	{
		struct lya_tc_cfc_state state = { 0 };
		struct lya_tc_cfc_io io = io_for(&a), bad = io;
		initialize(&a, 0, 0);
		assert(lya_tc_cfc_start(&io, &state, 0, 0x1000) == -EINVAL);
		assert(lya_tc_cfc_start(&io, &state, 0x2000, 0x1000) == -EINVAL);
		assert(lya_tc_cfc_start(&io, &state, 0x1000, 0x1000) == -EINVAL);
		assert(lya_tc_cfc_start(&io, &state, 0x1001, 0x2000) == -EINVAL);
		assert(lya_tc_cfc_start(&io, &state, 0x1000, 0x2001) == -EINVAL);
		assert(lya_tc_cfc_start(NULL, &state, 0x1000, 0x2000) == -EINVAL);
		assert(lya_tc_cfc_start(&io, NULL, 0x1000, 0x2000) == -EINVAL);
		bad.poll_limit = 0;
		assert(lya_tc_cfc_start(&bad, &state, 0x1000, 0x2000) == -EINVAL);
		bad = io; bad.sync_instruction = NULL;
		assert(lya_tc_cfc_start(&bad, &state, 0x1000, 0x2000) == -EINVAL);
		assert(lya_tc_cfc_stop(&io, &state) == -EINVAL);
		assert(a.events == 0);
	}
	printf("TRUSTEDCORE_CFC_PASS reference_traces=%u timeout_cases=%u invalid_cases=10\n", traces, failures);
	return 0;
}
