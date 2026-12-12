// SPDX-License-Identifier: GPL-2.0-only
/* Read the LYA RT1711H cable signature without taking over Type-C policy. */
#include <linux/bitfield.h>
#include <linux/delay.h>
#include <linux/i2c.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/usb/tcpci.h>

#define LYA_RT1711H_VENDOR		0x29cf
#define LYA_RT1711H_PRODUCT		0x1711
#define LYA_RT1711H_REVISION_A		0x2170
#define LYA_RT1711H_REVISION_C		0x2172
#define LYA_RT1711H_DOUBLE_56K		0x05

struct lya_scp_cc_sample {
	u8 role, cc, power;
};

static int lya_scp_cc_read(struct i2c_client *client, struct lya_scp_cc_sample *sample)
{
	u8 registers[TCPC_POWER_STATUS - TCPC_ROLE_CTRL + 1];
	int ret;

	ret = i2c_smbus_read_i2c_block_data(client, TCPC_ROLE_CTRL, sizeof(registers), registers);
	if (ret < 0)
		return ret;
	if (ret != sizeof(registers))
		return -EIO;
	sample->role = registers[0];
	sample->cc = registers[TCPC_CC_STATUS - TCPC_ROLE_CTRL];
	sample->power = registers[TCPC_POWER_STATUS - TCPC_ROLE_CTRL];
	return 0;
}

static bool lya_scp_cable_signature(const struct lya_scp_cc_sample *sample)
{
	const u8 cc_mask = TCPC_CC_STATUS_CC1 | TCPC_CC_STATUS_CC2;
	const u8 power_mask = TCPC_POWER_STATUS_UNINIT | TCPC_POWER_STATUS_SOURCING_VBUS |
			      TCPC_POWER_STATUS_VBUS_PRES;

	if ((sample->power & power_mask) != TCPC_POWER_STATUS_VBUS_PRES ||
	    (sample->cc & TCPC_CC_STATUS_TOGGLING) ||
	    (sample->cc & cc_mask) != LYA_RT1711H_DOUBLE_56K)
		return false;
	if (sample->role & TCPC_ROLE_CTRL_DRP)
		return sample->cc & TCPC_CC_STATUS_TERM;
	return FIELD_GET(TCPC_ROLE_CTRL_CC1, sample->role) == TCPC_ROLE_CTRL_CC_RD &&
	       FIELD_GET(TCPC_ROLE_CTRL_CC2, sample->role) == TCPC_ROLE_CTRL_CC_RD;
}

static ssize_t cable_state_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct i2c_client *client = to_i2c_client(dev);
	struct lya_scp_cc_sample first, last;
	bool stable;
	int ret;

	ret = lya_scp_cc_read(client, &first);
	if (ret)
		return ret;
	usleep_range(2000, 3000);
	ret = lya_scp_cc_read(client, &last);
	if (ret)
		return ret;
	stable = first.role == last.role && first.cc == last.cc && first.power == last.power;
	return sysfs_emit(buf, "role=0x%02x cc=0x%02x power=0x%02x stable=%u double_56k=%u\n",
			  last.role, last.cc, last.power, stable,
			  stable && lya_scp_cable_signature(&last));
}
static DEVICE_ATTR_ADMIN_RO(cable_state);

static struct attribute *lya_scp_cable_attrs[] = {
	&dev_attr_cable_state.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_scp_cable);

static int lya_scp_cable_probe(struct i2c_client *client)
{
	int vendor, product, revision;

	if (!of_machine_is_compatible("huawei,lya") || client->addr != 0x4e)
		return -ENODEV;
	if (!i2c_check_functionality(client->adapter, I2C_FUNC_SMBUS_READ_WORD_DATA |
				     I2C_FUNC_SMBUS_READ_I2C_BLOCK))
		return -EOPNOTSUPP;
	vendor = i2c_smbus_read_word_data(client, TCPC_VENDOR_ID);
	if (vendor != LYA_RT1711H_VENDOR)
		return vendor < 0 ? vendor : -ENODEV;
	product = i2c_smbus_read_word_data(client, TCPC_PRODUCT_ID);
	if (product != LYA_RT1711H_PRODUCT)
		return product < 0 ? product : -ENODEV;
	revision = i2c_smbus_read_word_data(client, TCPC_BCD_DEV);
	if (revision < LYA_RT1711H_REVISION_A || revision > LYA_RT1711H_REVISION_C)
		return revision < 0 ? revision : -ENODEV;
	dev_dbg(&client->dev, "RT1711H revision 0x%04x\n", revision);
	return 0;
}

static const struct of_device_id lya_scp_cable_match[] = {
	{ .compatible = "huawei,lya-rt1711h-scp-observer" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_scp_cable_match);

static struct i2c_driver lya_scp_cable_driver = {
	.driver = {
		.name = "lya-scp-cable",
		.of_match_table = lya_scp_cable_match,
		.dev_groups = lya_scp_cable_groups,
	},
	.probe = lya_scp_cable_probe,
};
builtin_i2c_driver(lya_scp_cable_driver);

MODULE_LICENSE("GPL");
