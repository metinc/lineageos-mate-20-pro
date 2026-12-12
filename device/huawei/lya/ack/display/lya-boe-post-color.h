/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_POST_COLOR_H
#define LYA_BOE_POST_COLOR_H
#include "lya-boe-dpp-dbuf.h"
/* Installed sharpness/dither path: Huawei CSC10B pair + newer dither profile.
 * Four EMUI9 dither values differ; newer settings match pinned EMUI12 MMIO
 * instructions. Gamma/XCC/HIACE/filter calibration is owned separately.
 */
struct lya_post_color_field { unsigned int offset, mask, value; };
static const struct lya_post_color_field lya_boe_post_color[] = {
	{0x70340, 0xffffffff, 0x00000002},
	{0x70300, 0xffffffff, 0x00000000},
	{0x70304, 0xffffffff, 0x00000000},
	{0x70308, 0xffffffff, 0x00000000},
	{0x7030c, 0xffffffff, 0x00000200},
	{0x70310, 0xffffffff, 0x00000200},
	{0x70314, 0xffffffff, 0x00000000},
	{0x70318, 0xffffffff, 0x00000d9b},
	{0x7031c, 0xffffffff, 0x00002dc6},
	{0x70320, 0xffffffff, 0x0000049f},
	{0x70324, 0xffffffff, 0x0001f8ab},
	{0x70328, 0xffffffff, 0x0001e755},
	{0x7032c, 0xffffffff, 0x00002000},
	{0x70330, 0xffffffff, 0x00002000},
	{0x70334, 0xffffffff, 0x0001e2ef},
	{0x70338, 0xffffffff, 0x0001fd11},
	{0x7033c, 0xffffffff, 0x00000001},
	{0x70440, 0xffffffff, 0x00000000},
	{0x70400, 0xffffffff, 0x00000600},
	{0x70404, 0xffffffff, 0x00000600},
	{0x70408, 0xffffffff, 0x00000000},
	{0x7040c, 0xffffffff, 0x00000000},
	{0x70410, 0xffffffff, 0x00000000},
	{0x70414, 0xffffffff, 0x00000000},
	{0x70418, 0xffffffff, 0x00004000},
	{0x7041c, 0xffffffff, 0x00000000},
	{0x70420, 0xffffffff, 0x000064ca},
	{0x70424, 0xffffffff, 0x00004000},
	{0x70428, 0xffffffff, 0x0001f403},
	{0x7042c, 0xffffffff, 0x0001e20a},
	{0x70430, 0xffffffff, 0x00004000},
	{0x70434, 0xffffffff, 0x000076c2},
	{0x70438, 0xffffffff, 0x00000000},
	{0x7043c, 0xffffffff, 0x00000001},
	{0x70200, 0x0000003f, 0x00000005},
	{0x70204, 0x0000001f, 0x0000000b},
	{0x70208, 0x00ffffff, 0x00080080},
	{0x7020c, 0x00000fff, 0x00000080},
	{0x70210, 0x3fffffff, 0x02008020},
	{0x70214, 0x00ffffff, 0x00100100},
	{0x70218, 0x00000fff, 0x00000000},
	{0x7021c, 0x3fffffff, 0x00010040},
	{0x70220, 0x0fffffff, 0x00000000},
	{0x70224, 0x3fffffff, 0x00000000},
	{0x70228, 0xffffffff, 0x5d7f91b3},
	{0x7022c, 0xffffffff, 0x6e4ca280},
	{0x70230, 0x00000001, 0x00000001},
	{0x70234, 0xffffffff, 0x6495fc13},
	{0x70238, 0xffffffff, 0x27e5db75},
	{0x7023c, 0xffffffff, 0x69036280},
	{0x70240, 0x7fffffff, 0x7478d47c},
	{0x70244, 0xffffffff, 0x36f5325d},
	{0x70248, 0xffffffff, 0x90757906},
	{0x7024c, 0xffffffff, 0xbba85f01},
	{0x70250, 0x7fffffff, 0x74b34461},
	{0x70254, 0xffffffff, 0x76435c64},
	{0x70258, 0xffffffff, 0x4989003f},
	{0x7025c, 0xffffffff, 0xa2ea34c6},
	{0x70260, 0x7fffffff, 0x4cad42cb},
	{0x70264, 0x0000000f, 0x00000009},
	{0x70268, 0x00007fff, 0x00000421},
	{0x7026c, 0x00007fff, 0x00000701},
	{0x70270, 0x00007fff, 0x00000421},
	{0x70274, 0xffffffff, 0x6d92b7db},
	{0x70278, 0x0000ffff, 0x00002448},
	{0x7027c, 0xffffffff, 0x6d92b7db},
	{0x70280, 0x0000ffff, 0x00002448},
	{0x70284, 0xffffffff, 0x6d92b7db},
	{0x70288, 0x0000ffff, 0x00002448},
	{0x70298, 0x00000007, 0x00000000},
	{0x7029c, 0x0fffffff, 0x01232134},
	{0x702a0, 0x0000000f, 0x00000001},
	{0x702a4, 0xffffffff, 0xffff0000},
	{0x702a8, 0xffffffff, 0x00000000},
	{0x702ac, 0xffffffff, 0xffffffff},
	{0x702b0, 0xffffffff, 0x00000000},
	{0x702b4, 0xffffffff, 0xffffffff},
	{0x702b8, 0xffffffff, 0xffff0000},
};
static inline int lya_boe_post_color_initialize(const struct lya_pipeline_io *io,
		struct lya_pipeline_state *state, unsigned int *bad)
{
	unsigned int i;
	int ret,end;
	if (!state) return -EINVAL;
	if (state->faulted) return -EIO;
	if (state->staged) return -EBUSY;
	ret=lya_pipeline_guard(io);if(ret) return ret;
	if ((io->read(io->ctx,0x7d024)&1) || (io->read(io->ctx,0x70000)&1)) return -EBUSY;
	state->staged=1;
	ret=lya_pipeline_view(io,0x70000,1);
	if(ret && bad) *bad=0x70000;
	for(i=0;!ret && i<sizeof(lya_boe_post_color)/sizeof(lya_boe_post_color[0]);i++) {
		const struct lya_post_color_field *f=&lya_boe_post_color[i];
		io->write(io->ctx,f->offset,(io->read(io->ctx,f->offset)&~f->mask)|f->value);
		if ((io->read(io->ctx,f->offset)&f->mask)!=f->value) {
			if(bad) *bad=f->offset;
			ret=-EIO;
		}
	}
	end=lya_pipeline_view(io,0x70000,0);
	if(end) {ret=end;if(bad) *bad=0x70000;}
	if(ret) state->faulted=1;
	return ret;
}
static inline int lya_boe_post_color_check_active(const struct lya_pipeline_io *io,
		struct lya_pipeline_state *state,unsigned int *bad)
{
	unsigned int i;
	int ret;
	if (!state) return -EINVAL;
	if(state->faulted) return -EIO;
	if(!state->staged) return -EINVAL;
	ret=lya_pipeline_guard(io);if(ret) return ret;
	if(io->read(io->ctx,0x70000)&1) {state->faulted=1;return -EIO;}
	for(i=0;i<sizeof(lya_boe_post_color)/sizeof(lya_boe_post_color[0]);i++) {
		const struct lya_post_color_field *f=&lya_boe_post_color[i];
		if((io->read(io->ctx,f->offset)&f->mask)!=f->value) {
			if(bad) *bad=f->offset;
			state->faulted=1;return -EIO;
		}
	}
	state->staged=0;
	return 0;
}
#endif
