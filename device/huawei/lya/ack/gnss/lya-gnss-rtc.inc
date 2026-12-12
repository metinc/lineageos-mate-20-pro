/* SPDX-License-Identifier: GPL-2.0-only */
#if IS_BUILTIN(CONFIG_SPMI)
#include <linux/of.h>
#include <linux/spmi.h>
#include <linux/unaligned.h>

#define LYA_PMIC_RTC_SECONDS	0x6000

static ssize_t lya_gnss_ext_rtc_show(struct kobject *kobj, struct kobj_attribute *attr, char *buf)
{
	struct device_node *clock, *node;
	struct spmi_device *pmic;
	__le32 first, second;
	int attempt, ret = -EAGAIN;

	clock = of_find_compatible_node(NULL, NULL, "huawei,lya-bfgx-uart-clock");
	if (!clock)
		return -ENODEV;
	node = of_parse_phandle(clock, "hisilicon,pmic", 0);
	of_node_put(clock);
	if (!node)
		return -ENODEV;
	pmic = spmi_find_device_by_of_node(node);
	of_node_put(node);
	if (!pmic)
		return -ENODEV;
	if (pmic->usid != 9) {
		put_device(&pmic->dev);
		return -ENODEV;
	}

	/* Secure SPMI reads each byte separately. Reject a snapshot torn at rollover. */
	for (attempt = 0; attempt < 3; attempt++) {
		ret = spmi_ext_register_readl(pmic, LYA_PMIC_RTC_SECONDS, (u8 *)&first, sizeof(first));
		if (ret)
			break;
		ret = spmi_ext_register_readl(pmic, LYA_PMIC_RTC_SECONDS, (u8 *)&second, sizeof(second));
		if (ret)
			break;
		if (first == second) {
			/* The stock ARM64 sysfs ABI writes an eight-byte unsigned long. */
			put_unaligned_le64(le32_to_cpu(second), buf);
			ret = sizeof(__le64);
			break;
		}
		ret = -EAGAIN;
	}
	put_device(&pmic->dev);
	return ret;
}

static struct kobj_attribute g_hisi_gnss_ext_rtc =
	__ATTR(gnss_ext_rtc, 0444, lya_gnss_ext_rtc_show, NULL);
#endif
