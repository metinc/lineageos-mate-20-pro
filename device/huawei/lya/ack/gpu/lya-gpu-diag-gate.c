// SPDX-License-Identifier: GPL-2.0-only
/* Optional boot-time probe gate for the combined LYA GPU/display diagnostic.
 * A separate PID1 supervisor must verify recovery and arm its watchdog before
 * setting this root-only parameter. It does not itself establish that proof.
 */
#include <linux/device.h>
#include <linux/errno.h>
#include <linux/module.h>
#include <linux/moduleparam.h>
#include <linux/of.h>
#include <linux/string.h>
#include <linux/lya-gpu-diag-gate.h>

static bool armed;
static int lya_gpu_diag_arm(const char *value, const struct kernel_param *kp)
{
	if (!sysfs_streq(value, "1"))
		return -EINVAL;
	WRITE_ONCE(*(bool *)kp->arg, true);
	return 0;
}
static const struct kernel_param_ops lya_gpu_diag_param_ops = {
	.set = lya_gpu_diag_arm,
	.get = param_get_bool,
};
module_param_cb(armed, &lya_gpu_diag_param_ops, &armed, 0600);
MODULE_PARM_DESC(armed, "Permit explicitly gated LYA GPU/display diagnostic probes");

bool lya_gpu_diag_probe_allowed(struct device *dev)
{
	return dev && (!of_property_read_bool(dev->of_node, "huawei,diagnostic-defer-until-armed") ||
		       READ_ONCE(armed));
}
EXPORT_SYMBOL_GPL(lya_gpu_diag_probe_allowed);
MODULE_LICENSE("GPL");
