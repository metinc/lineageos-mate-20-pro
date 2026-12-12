// SPDX-License-Identifier: GPL-2.0-only
/* Borrow the already-bound joint provider's map; never create a second map. */
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/of.h>
#include <linux/spmi.h>
#include "lya-ufs-pmic-ack.h"

struct regmap *lya_ufs_pmic_map(struct spmi_device *sdev)
{
	struct regmap *map;

	if (!sdev || sdev->usid != 9 || !of_machine_is_compatible("huawei,lya"))
		return ERR_PTR(-EINVAL);
	if (!device_is_bound(&sdev->dev))
		return ERR_PTR(-EPROBE_DEFER);
	map = dev_get_regmap(&sdev->dev, "lya-usb-ufs-active");
	return map ? map : ERR_PTR(-EPROBE_DEFER);
}
