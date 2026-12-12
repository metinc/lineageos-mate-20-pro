/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_LP_POLICY_H
#define LYA_BOE_LP_POLICY_H
#include "lya-boe-dpp-dbuf.h"
/* Actual V501 CONFIG_DSS_LP_USED common + primary policy. Keep duplicate
 * FBCD writes in source order. Caller owns all DSS clocks/power, IRQ/commit
 * exclusion and stopped/drained DMA. No PLL, CRG gate, memory reset, image
 * routing, calibration LUT or fence ownership is changed by this helper.
 */
static const struct lya_pipeline_field lya_boe_lp_policy[] = {
	{0x12300, 0x00000003},
	{0x07a04, 0x00000003},
	{0x09a04, 0x00000000},
	{0x02740, 0x00000000},
	{0x07820, 0x00000000},
	{0x07824, 0x00000000},
	{0x80008, 0x00000001},
	{0x09820, 0x00000000},
	{0x09824, 0x00000000},
	{0x2098c, 0x00000000},
	{0x2898c, 0x00000000},
	{0x3898c, 0x00000000},
	{0x4098c, 0x00000000},
	{0x5298c, 0x00000000},
	{0x5a964, 0x00000000},
	{0x5c964, 0x00000000},
	{0x0a508, 0x00000001},
	{0x10880, 0x00000000},
	{0x10980, 0x00000000},
	{0x10a80, 0x00000000},
	{0x10b80, 0x00000000},
	{0x10c80, 0x00000000},
	{0x10d80, 0x00000000},
	{0x101f0, 0x00000000},
	{0x101f8, 0x00000000},
	{0x200e0, 0x00000000},
	{0x2098c, 0x0000000c},
	{0x280e0, 0x00000000},
	{0x2898c, 0x0000000c},
	{0x300e0, 0x00000000},
	{0x380e0, 0x00000000},
	{0x3898c, 0x0000000c},
	{0x400e0, 0x00000000},
	{0x4098c, 0x0000000c},
	{0x500e0, 0x00000000},
	{0x510e0, 0x00000000},
	{0x520e0, 0x00000000},
	{0x5298c, 0x0000000c},
	{0x530e0, 0x00000000},
	{0x5a0e0, 0x00000000},
	{0x5a964, 0x0000000c},
	{0x5c0e0, 0x00000000},
	{0x5c964, 0x0000000c},
	{0x60348, 0x00000000},
	{0x60b48, 0x00000000},
	{0x60748, 0x00000000},
	{0x60e08, 0x00000000},
	{0x12604, 0x0401a00f},
	{0x7d258, 0x00000006},
	{0xbd258, 0x00000002},
	{0x6f128, 0x00000000},
	{0x70020, 0x00000400},
	{0x7d844, 0x00000000},
	{0x7dc7c, 0x00000000},
	{0x7d108, 0x00000000},
	{0xbd108, 0x00000000},
	{0x7d418, 0x00000000},
	{0x6d05c, 0x00000000},
	{0x6e05c, 0x00000000},
	{0xbd424, 0x00000000},
	{0xbd464, 0x00000000},
	{0xbd4a4, 0x00000000},
	{0xbd4e4, 0x00000000},
};
static inline int lya_boe_lp_policy_initialize(const struct lya_pipeline_io *io,
		struct lya_pipeline_state *state, unsigned int *bad_offset)
{
	unsigned int i;
	int ret;
	if (!state) return -EINVAL;
	if (state->faulted) return -EIO;
	if (state->staged) return -EBUSY;
	ret = lya_pipeline_guard(io);
	if (ret) return ret;
	if (io->read(io->ctx, 0x7d024) & 1) return -EBUSY;
	state->staged = 1;
	for (i=0;i<sizeof(lya_boe_lp_policy)/sizeof(lya_boe_lp_policy[0]);i++) {
		const struct lya_pipeline_field *f=&lya_boe_lp_policy[i];
		io->write(io->ctx,f->offset,f->value);
		if (io->read(io->ctx,f->offset)!=f->value) {
			if (bad_offset) *bad_offset=f->offset;
			state->faulted=1;
			return -EIO;
		}
	}
	return 0;
}
/* Read back final policy after a completed frame/drain. These clock/PM
 * registers are not asserted to share the DPP/DBUF shadow-bank semantics.
 */
static inline int lya_boe_lp_policy_check(const struct lya_pipeline_io *io,
		struct lya_pipeline_state *state, unsigned int *bad_offset)
{
	unsigned int i,j;
	int ret;
	if (!state) return -EINVAL;
	if (state->faulted) return -EIO;
	if (!state->staged) return -EINVAL;
	ret=lya_pipeline_guard(io);
	if(ret) return ret;
	for(i=0;i<sizeof(lya_boe_lp_policy)/sizeof(lya_boe_lp_policy[0]);i++) {
		const struct lya_pipeline_field *f=&lya_boe_lp_policy[i];
		for(j=i+1;j<sizeof(lya_boe_lp_policy)/sizeof(lya_boe_lp_policy[0]);j++)
			if(lya_boe_lp_policy[j].offset==f->offset) break;
		if(j<sizeof(lya_boe_lp_policy)/sizeof(lya_boe_lp_policy[0])) continue;
		if(io->read(io->ctx,f->offset)!=f->value) {
			if(bad_offset) *bad_offset=f->offset;
			state->faulted=1;
			return -EIO;
		}
	}
	state->staged=0;
	return 0;
}
#endif
