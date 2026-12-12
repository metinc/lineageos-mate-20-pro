// SPDX-License-Identifier: GPL-2.0-only
/* Draft internal-MPHY device reset and explicitly addressed LDO15 handling. */
#include "lya-ufs-reset.h"
#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif

int lya_ufs_vcc_cycle(const struct lya_ufs_io *io, void *ctx,
		     const struct lya_ufs_vcc_policy *p,
		     struct lya_ufs_vcc_result *result)
{
	unsigned int value;
	int ret, restore, hold;

	if (!result)
		return -EINVAL;
	*result = (struct lya_ufs_vcc_result){0};
	if (!io || !io->read || !io->write || !io->delay_us || !p)
		return -EINVAL;
	if ((p->manufacturer != 0 && p->manufacturer != 0x8b6) ||
	    !(p->init_retries < 7 || p->reset_retries < p->reset_retry_max ||
	      p->powerdown))
		return 0;
	ret = io->delay_us(ctx, 10);
	if (ret)
		return ret;
	ret = io->read(ctx, LYA_UFS_PMIC, 0x24, &value);
	if (ret)
		return ret;
	/* Do not energize a rail that was already off or trust malformed data. */
	if (value > 255)
		return -EIO;
	if (!(value & 1))
		return -ENODEV;
	result->attempted = 1;
	ret = io->write(ctx, LYA_UFS_PMIC, 0x24, value & ~1U);
	/* The captured LDO15 DT requires at least 20 ms off-to-on, not 16 ms.
	 * Even a failed off write may have reached hardware, so always wait.
	 */
	hold = io->delay_us(ctx, 20000);
	result->hold_error = hold;
	if (hold)
		return ret ? ret : hold;
	result->restore_attempted = 1;
	restore = io->write(ctx, LYA_UFS_PMIC, 0x24, value);
	result->restore_error = restore;
	if (ret)
		return ret;
	if (restore)
		return restore;
	ret = io->delay_us(ctx, 200);
	if (!ret)
		result->completed = 1;
	return ret;
}

int lya_ufs_device_reset(const struct lya_ufs_io *io, void *ctx)
{
	int ret;

	if (!io || !io->write || !io->delay_us || !io->conditional_vcc_cycle)
		return -EINVAL;
	ret = io->write(ctx, LYA_UFS_SYS, 0x60, 0x10000);
	if (ret)
		return ret;
	ret = io->conditional_vcc_cycle(ctx);
	if (ret)
		return ret;
	ret = io->delay_us(ctx, 1000);
	if (ret)
		return ret;
	ret = io->write(ctx, LYA_UFS_SYS, 0x60, 0x10001);
	if (ret)
		return ret;
	return io->delay_us(ctx, 40000);
}
