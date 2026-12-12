// SPDX-License-Identifier: GPL-2.0-only
/* Kirin980 read-only CPU thermal observer, based on Huawei LYA tsens.c.
 * Deliberately no polling or cpufreq writes: the secure service is invoked
 * only when a sysfs temperature is requested.
 */
#include <linux/arm-smccc.h>
#include <linux/device.h>
#include <linux/errno.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include "lya-cpu-temperature-convert.h"
#include "lya-cpu-temperature.h"

#define LYA_TSENS_READ 0xc5009900UL

struct lya_cpu_temp {
	struct mutex lock;
};

int lya_cpu_temperature_read(struct device *dev, unsigned int id, int *temp)
{
	struct lya_cpu_temp *sensor = dev_get_drvdata(dev);
	struct arm_smccc_res res;

	if (!sensor || !temp || id > 1)
		return -EINVAL;
	mutex_lock(&sensor->lock);
	arm_smccc_smc(LYA_TSENS_READ, id, 0, 0, 0, 0, 0, 0, &res);
	mutex_unlock(&sensor->lock);
	return lya_cpu_temperature_convert(res.a0, temp);
}


EXPORT_SYMBOL_GPL(lya_cpu_temperature_read);

int lya_gpu_temperature_read(struct device *dev, int *temp)
{
	struct lya_cpu_temp *sensor = dev_get_drvdata(dev);
	struct arm_smccc_res res;

	if (!sensor || !temp)
		return -EINVAL;
	mutex_lock(&sensor->lock);
	arm_smccc_smc(LYA_TSENS_READ, 2, 0, 0, 0, 0, 0, 0, &res);
	mutex_unlock(&sensor->lock);
	return lya_gpu_temperature_convert(res.a0, temp);
}
EXPORT_SYMBOL_GPL(lya_gpu_temperature_read);

static void lya_temp_put_device(void *data)
{
	put_device(data);
}

struct device *devm_lya_cpu_temperature_get(struct device *consumer)
{
	struct device_node *node;
	struct platform_device *pdev;
	int ret;

	node = of_parse_phandle(consumer->of_node, "huawei,cpu-temperature", 0);
	if (!node)
		return ERR_PTR(-EINVAL);
	if (!of_device_is_compatible(node, "huawei,kirin980-lya-cpu-temperature")) {
		of_node_put(node);
		return ERR_PTR(-EINVAL);
	}
	pdev = of_find_device_by_node(node);
	of_node_put(node);
	if (!pdev)
		return ERR_PTR(-EPROBE_DEFER);
	if (!platform_get_drvdata(pdev)) {
		put_device(&pdev->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	if (!device_link_add(consumer, &pdev->dev, DL_FLAG_AUTOREMOVE_CONSUMER)) {
		put_device(&pdev->dev);
		return ERR_PTR(-ENOMEM);
	}
	ret = devm_add_action_or_reset(consumer, lya_temp_put_device, &pdev->dev);
	return ret ? ERR_PTR(ret) : &pdev->dev;
}
EXPORT_SYMBOL_GPL(devm_lya_cpu_temperature_get);

static ssize_t cluster0_temp_show(struct device *dev,
				  struct device_attribute *attr, char *buf)
{
	int temp, ret = lya_cpu_temperature_read(dev, 0, &temp);

	return ret ? ret : sysfs_emit(buf, "%d\n", temp);
}
static DEVICE_ATTR_RO(cluster0_temp);

static ssize_t cluster1_temp_show(struct device *dev,
				  struct device_attribute *attr, char *buf)
{
	int temp, ret = lya_cpu_temperature_read(dev, 1, &temp);

	return ret ? ret : sysfs_emit(buf, "%d\n", temp);
}
static DEVICE_ATTR_RO(cluster1_temp);

static ssize_t gpu_temp_show(struct device *dev,
			     struct device_attribute *attr, char *buf)
{
	int temp, ret = lya_gpu_temperature_read(dev, &temp);

	return ret ? ret : sysfs_emit(buf, "%d\n", temp);
}
static DEVICE_ATTR_RO(gpu_temp);

static struct attribute *lya_cpu_temp_attrs[] = {
	&dev_attr_cluster0_temp.attr, &dev_attr_cluster1_temp.attr,
	&dev_attr_gpu_temp.attr, NULL,
};
ATTRIBUTE_GROUPS(lya_cpu_temp);

static int lya_cpu_temp_probe(struct platform_device *pdev)
{
	struct lya_cpu_temp *sensor;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(pdev->dev.of_node, "huawei,experimental-read-only"))
		return -EINVAL;
	sensor = devm_kzalloc(&pdev->dev, sizeof(*sensor), GFP_KERNEL);
	if (!sensor)
		return -ENOMEM;
	mutex_init(&sensor->lock);
	platform_set_drvdata(pdev, sensor);
	dev_info(&pdev->dev, "CPU temperature observer registered; no thermal policy\n");
	return 0;
}

static const struct of_device_id lya_cpu_temp_of_match[] = {
	{ .compatible = "huawei,kirin980-lya-cpu-temperature" }, { }
};
MODULE_DEVICE_TABLE(of, lya_cpu_temp_of_match);

static struct platform_driver lya_cpu_temp_driver = {
	.probe = lya_cpu_temp_probe,
	.driver = {
		.name = "lya-cpu-temperature",
		.of_match_table = lya_cpu_temp_of_match,
		.dev_groups = lya_cpu_temp_groups,
	},
};
module_platform_driver(lya_cpu_temp_driver);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Read-only experimental LYA CPU temperature observer");
