// SPDX-License-Identifier: GPL-2.0-only
/* Retain the captured conditional reset policy through the regulator owner. */
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/regulator/consumer.h>
#include "lya-ufs-vcc-ack.h"

static int vcc_read(void *ctx, enum lya_ufs_space space, unsigned int reg,
		    unsigned int *value)
{
	struct regulator *vcc = ctx;
	int ret;

	if (space != LYA_UFS_PMIC || reg != 0x24)
		return -EINVAL;
	ret = regulator_is_enabled(vcc);
	if (ret < 0)
		return ret;
	*value = !!ret;
	if (!ret)
		return 0;
	ret = regulator_get_voltage(vcc);
	return ret < 0 ? ret : (ret == 2950000 ? 0 : -ERANGE);
}

static int vcc_write(void *ctx, enum lya_ufs_space space, unsigned int reg,
		     unsigned int value)
{
	if (space != LYA_UFS_PMIC || reg != 0x24 || value > 1)
		return -EINVAL;
	/* Logical framework enable counts remain unchanged during the pulse.
	 * This API rejects ordinary/shared handles; no force-disable is used.
	 */
	return regulator_hardware_enable(ctx, !!value);
}

static int vcc_delay(void *ctx, unsigned int usec)
{
	if (usec != 10 && usec != 20000 && usec != 200)
		return -EINVAL;
	if (usec == 10)
		udelay(usec);
	else
		usleep_range(usec, usec + 100);
	return 0;
}

int lya_ufs_vcc_ack_cycle(struct regulator *vcc,
		const struct lya_ufs_vcc_policy *policy, struct lya_ufs_vcc_result *result)
{
	static const struct lya_ufs_io io = {
		.read = vcc_read, .write = vcc_write, .delay_us = vcc_delay,
	};

	if (!result)
		return -EINVAL;
	if (IS_ERR_OR_NULL(vcc)) {
		*result = (struct lya_ufs_vcc_result){0};
		return -EINVAL;
	}
	return lya_ufs_vcc_cycle(&io, vcc, policy, result);
}
