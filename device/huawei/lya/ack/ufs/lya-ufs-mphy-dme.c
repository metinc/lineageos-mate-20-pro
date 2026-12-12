// SPDX-License-Identifier: GPL-2.0-only
/* Kirin980 M-PHY CR port access using an injected, serialized DME transport. */
#include "lya-ufs-mphy-dme.h"
#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif

static int dme_set(const struct lya_mphy_dme_ops *ops, void *ctx,
		   unsigned int attr, unsigned int value)
{
	int ret = ops->set(ctx, attr, value);

	return ret > 0 ? -EREMOTEIO : ret;
}

int lya_mphy_dme_write_word(const struct lya_mphy_dme_ops *ops, void *ctx,
			    unsigned int address, unsigned int value)
{
	static const unsigned int attributes[] = { 0x8117, 0x8116, 0x8119, 0x8118, 0x811c };
	unsigned int values[5];
	unsigned int i;
	int ret;

	if (!ops || !ops->set || address > 0xffff || value > 0xffff)
		return -EINVAL;
	values[0] = address >> 8;
	values[1] = address & 0xff;
	values[2] = value >> 8;
	values[3] = value & 0xff;
	values[4] = 1;
	for (i = 0; i < 5; ++i) {
		ret = dme_set(ops, ctx, attributes[i], values[i]);
		if (ret)
			return ret;
	}
	return 0;
}


int lya_mphy_dme_read_word(const struct lya_mphy_dme_ops *ops, void *ctx,
                           unsigned int address, unsigned int *value)
{
	unsigned int hi, lo;
	int ret;

	if (!ops || !ops->set || !ops->get || !value || address>0xffff)
		return -EINVAL;
	ret=dme_set(ops,ctx,0x8117,address>>8);
	if (ret) return ret;
	ret=dme_set(ops,ctx,0x8116,address&0xff);
	if (ret) return ret;
	ret=dme_set(ops,ctx,0x811c,0);
	if (ret) return ret;
	ret=ops->get(ctx,0x811b,&hi);
	if (ret) return ret>0?-EREMOTEIO:ret;
	if (hi>255) return -EIO;
	ret=ops->get(ctx,0x811a,&lo);
	if (ret) return ret>0?-EREMOTEIO:ret;
	if (lo>255) return -EIO;
	*value=(hi<<8)|lo;
	return 0;
}
