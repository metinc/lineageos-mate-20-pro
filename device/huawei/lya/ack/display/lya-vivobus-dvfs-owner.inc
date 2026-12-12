/* SPDX-License-Identifier: GPL-2.0-only */
/* Included only by the existing PMCTRL/IPC owner; shares its process mutex. */
#include <linux/lya-vivobus-dvfs.h>
#include "lya-vivobus-dvfs-core.h"
int lya_vivobus_dvfs_pin(struct lya_usb_voltage *v)
{
	int ret;
	if (IS_ERR_OR_NULL(v)) return -EINVAL;
	mutex_lock(&v->mutex);
	ret = lya_vivobus_dvfs_pin_core(&v->io, &v->vivobus_dvfs);
	mutex_unlock(&v->mutex);
	if (!ret)
		dev_info(v->dev, "VIVOBUS shared DVFS command12 manually acknowledged and pinned\n");
	else
		dev_err(v->dev, "VIVOBUS shared DVFS pin failed:%d sent=%u faulted=%u\n",
			ret, v->vivobus_dvfs.sent, v->vivobus_dvfs.faulted);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_vivobus_dvfs_pin);
