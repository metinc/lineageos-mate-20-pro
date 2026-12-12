/* SPDX-License-Identifier: GPL-2.0-only */
/* Huawei Kirin 980 firmware mediates DesignWare I2C4 register access. */
#ifdef CONFIG_ARM64
#include <linux/arm-smccc.h>

/*
 * The EMUI 9 I2C4 service returns the read value in x1. The vendor
 * accessors consume no x0 status word for either operation.
 */
static int lya_i2c4_read(void *context, unsigned int reg, unsigned int *value)
{
	struct arm_smccc_res res;

	arm_smccc_1_1_smc(0xc5010000, reg, &res);
	*value = res.a1;
	return 0;
}

static int lya_i2c4_write(void *context, unsigned int reg, unsigned int value)
{
	struct arm_smccc_res res;

	arm_smccc_1_1_smc(0xc5010001, value, reg, &res);
	return 0;
}

static int lya_i2c4_check(struct dw_i2c_dev *dev)
{
	struct arm_smccc_res res;

	arm_smccc_1_1_smc(0xc5010000, DW_IC_COMP_TYPE, &res);
	if ((u32)res.a1 != DW_IC_COMP_TYPE_VALUE)
		return dev_err_probe(dev->dev, -ENODEV,
				     "secure I2C4 component %#lx (x0=%#lx)\n",
				     res.a1, res.a0);
	dev_info(dev->dev, "secure I2C4 component %#lx (x0=%#lx)\n", res.a1, res.a0);
	return 0;
}

static int lya_i2c4_request_regs(struct dw_i2c_dev *dev)
{
	static const struct regmap_config config = {
		.reg_bits = 32,
		.val_bits = 32,
		.reg_stride = 4,
		.fast_io = true,
		.reg_read = lya_i2c4_read,
		.reg_write = lya_i2c4_write,
		.max_register = DW_IC_COMP_TYPE,
	};

	dev->map = devm_regmap_init(dev->dev, NULL, NULL, &config);
	return PTR_ERR_OR_ZERO(dev->map);
}
#else
static int lya_i2c4_check(struct dw_i2c_dev *dev)
{
	return -ENODEV;
}

static int lya_i2c4_request_regs(struct dw_i2c_dev *dev)
{
	return -ENODEV;
}
#endif
