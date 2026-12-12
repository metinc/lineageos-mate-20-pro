// SPDX-License-Identifier: GPL-2.0-only
/* Kirin980's firmware-mediated byte SPMI service, using the normal SPMI core. */
#include <linux/arm-smccc.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/property.h>
#include <linux/spinlock.h>

#include "hisi-spmi-secure-abi.h"

struct lya_secure_spmi {
	spinlock_t lock;
	bool allow_writes;
};

static u64 lya_spmi_call(void *context, u32 function, u8 sid,
			 u16 address, u8 value)
{
	struct arm_smccc_res result;

	arm_smccc_smc(function, sid, address, value, 0, 0, 0, 0, &result);
	return result.a0;
}

static int lya_spmi_read(struct spmi_controller *ctrl, u8 opcode, u8 sid,
			 u16 address, u8 *buf, size_t len)
{
	struct lya_secure_spmi *priv = spmi_controller_get_drvdata(ctrl);
	unsigned long flags;
	int ret;

	spin_lock_irqsave(&priv->lock, flags);
	ret = lya_spmi_transfer(lya_spmi_call, NULL, priv->allow_writes, false,
				opcode, sid, address, buf, NULL, len);
	spin_unlock_irqrestore(&priv->lock, flags);
	return ret;
}

static int lya_spmi_write(struct spmi_controller *ctrl, u8 opcode, u8 sid,
			  u16 address, const u8 *buf, size_t len)
{
	struct lya_secure_spmi *priv = spmi_controller_get_drvdata(ctrl);
	unsigned long flags;
	int ret;

	spin_lock_irqsave(&priv->lock, flags);
	ret = lya_spmi_transfer(lya_spmi_call, NULL, priv->allow_writes, true,
				opcode, sid, address, NULL, buf, len);
	spin_unlock_irqrestore(&priv->lock, flags);
	return ret;
}

static int lya_spmi_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct spmi_controller *ctrl;
	struct lya_secure_spmi *priv;
	int ret;

	ctrl = devm_spmi_controller_alloc(dev, sizeof(*priv));
	if (IS_ERR(ctrl))
		return PTR_ERR(ctrl);
	priv = spmi_controller_get_drvdata(ctrl);
	spin_lock_init(&priv->lock);
	priv->allow_writes = device_property_read_bool(dev, "hisilicon,allow-writes");
	ctrl->read_cmd = lya_spmi_read;
	ctrl->write_cmd = lya_spmi_write;
	/* No MMIO mapping, bus reset, firmware probe, IRQ setup, or cmd callback. */
	ret = devm_spmi_controller_add(dev, ctrl);
	if (ret)
		return dev_err_probe(dev, ret, "cannot register secure SPMI controller\n");
	dev_info(dev, "secure SPMI %s\n",
		 priv->allow_writes ? "writes explicitly enabled" : "read-only");
	return 0;
}

static const struct of_device_id lya_spmi_match[] = {
	{ .compatible = "hisilicon,kirin980-spmi-secure" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_spmi_match);

static struct platform_driver lya_spmi_driver = {
	.probe = lya_spmi_probe,
	.driver = {
		.name = "kirin980-spmi-secure",
		.of_match_table = lya_spmi_match,
	},
};
module_platform_driver(lya_spmi_driver);

MODULE_DESCRIPTION("Kirin980 secure firmware SPMI controller");
MODULE_LICENSE("GPL");
