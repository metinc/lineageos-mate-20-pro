// SPDX-License-Identifier: GPL-2.0-only
/* Hardware-independent M-PHY firmware upload control, no hardware backend. */
#include "lya-ufs-mphy-fw.h"
#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif

int lya_mphy_load_fw(const struct lya_mphy_fw_ops *ops, void *ctx,
		     const unsigned short *words, unsigned int count)
{
	unsigned int i;
	int ret, end_ret;

	if (!ops || !ops->wait_sram_ready || !ops->begin_transfer ||
	    !ops->write_word || !ops->end_transfer || !ops->mark_loaded ||
	    !words || !count || count > 0x4000)
		return -EINVAL;

	ret = ops->wait_sram_ready(ctx);
	if (ret)
		return ret;
	ret = ops->begin_transfer(ctx);
	if (ret)
		return ret;
	for (i = 0; i < count; ++i) {
		ret = ops->write_word(ctx, 0xc000 + i, words[i]);
		if (ret)
			break;
	}
	end_ret = ops->end_transfer(ctx);
	if (ret)
		return ret;
	if (end_ret)
		return end_ret;
	return ops->mark_loaded(ctx);
}
