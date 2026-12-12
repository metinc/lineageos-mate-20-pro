// SPDX-License-Identifier: GPL-2.0-only
/* Register adapter only; no probe, resource acquisition or DT registration. */
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/lockdep.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>
#include "lya-ufs-soc-ack.h"
#include "lya-ufs-vcc-ack.h"

static bool sys_allowed(unsigned int reg)
{
	switch (reg) {
	case 0x04: case 0x08: case 0x0c: case 0x10: case 0x14:
	case 0x18: case 0x1c: case 0x50: case 0x5c: case 0x60:
	case 0x64: case 0x7c: case 0xec: case 0xf4:
		return true;
	default:
		return false;
	}
}

static int soc_write(void *ctx, enum lya_ufs_space space,
		     unsigned int reg, unsigned int value)
{
	struct lya_ufs_soc_ack *soc = ctx;

	switch (space) {
	case LYA_UFS_SYS:
		if (!sys_allowed(reg))
			return -EINVAL;
		writel(value, soc->sys + reg);
		return 0;
	case LYA_UFS_SCTRL:
		/* Shared clock registers are owned exclusively by the CCF provider. */
		return -EINVAL;
	case LYA_UFS_PMIC:
		if ((reg != 0x43 && reg != 0x2e3) || value > 255)
			return -EINVAL;
		return regmap_write(soc->pmic, reg, value);
	default:
		return -EINVAL;
	}
}

static int soc_read(void *ctx, enum lya_ufs_space space,
		    unsigned int reg, unsigned int *value)
{
	struct lya_ufs_soc_ack *soc = ctx;

	if (space == LYA_UFS_SYS && sys_allowed(reg)) {
		*value = readl(soc->sys + reg);
		return 0;
	}
	return -EINVAL;
}

static int soc_update(void *ctx, enum lya_ufs_space space,
		      unsigned int reg, unsigned int clear, unsigned int set)
{
	unsigned int value;
	int ret;

	/* All inherited RMWs are in the variant-owned SYSCTRL mapping. */
	if (space != LYA_UFS_SYS)
		return -EINVAL;
	ret = soc_read(ctx, space, reg, &value);
	return ret ? ret : soc_write(ctx, space, reg, (value & ~clear) | set);
}

static int soc_delay(void *ctx, unsigned int usec)
{
	if (!usec || usec > 40000)
		return -EINVAL;
	if (usec < 20)
		udelay(usec);
	else
		usleep_range(usec, usec + 100);
	return 0;
}

static int soc_vcc(void *ctx);
static int soc_clock_init(void *ctx)
{
	struct lya_ufs_soc_ack *soc = ctx;
	int ret, health;

	ret = lya_ufs_subsystem_clock_health(soc->subsystem_clock);
	if (ret || soc->subsystem_clock_held)
		return ret;
	ret = clk_prepare_enable(soc->subsystem_clock);
	if (!ret)
		soc->subsystem_clock_held = true;
	health = lya_ufs_subsystem_clock_health(soc->subsystem_clock);
	return ret ? ret : health;
}
static const struct lya_ufs_io soc_io = {
	.write = soc_write,
	.read = soc_read,
	.update = soc_update,
	.delay_us = soc_delay,
	.conditional_vcc_cycle = soc_vcc,
	.subsystem_clock_init = soc_clock_init,
};

static int soc_vcc(void *ctx)
{
	struct lya_ufs_soc_ack *soc = ctx;

	return lya_ufs_vcc_ack_cycle(soc->vcc, &soc->vcc_policy, &soc->vcc_result);
}

static int validate(struct lya_ufs_soc_ack *soc)
{
	if (!soc || IS_ERR_OR_NULL(soc->sys) || IS_ERR_OR_NULL(soc->subsystem_clock) ||
	    IS_ERR_OR_NULL(soc->pmic) || IS_ERR_OR_NULL(soc->vcc) || !soc->lifecycle_lock ||
	    !mutex_is_locked(soc->lifecycle_lock))
		return -EINVAL;
	lockdep_assert_held(soc->lifecycle_lock);
	might_sleep();
	return 0;
}

int lya_ufs_soc_ack_init(struct lya_ufs_soc_ack *soc)
{
	int ret = validate(soc);

	if (ret)
		return ret;
	if (soc->faulted)
		return -EUCLEAN;
	/* A failed operation can have partially reached hardware. */
	soc->faulted = true;
	ret = lya_ufs_cancer_soc_init(&soc_io, soc);
	if (!ret)
		soc->faulted = false;
	return ret;
}

int lya_ufs_soc_ack_device_reset(struct lya_ufs_soc_ack *soc)
{
	bool prior_fault;
	int ret = validate(soc);

	if (ret)
		return ret;
	if (!soc->subsystem_clock_held ||
	    lya_ufs_subsystem_clock_health(soc->subsystem_clock))
		return -EUCLEAN;
	prior_fault = soc->faulted;
	soc->faulted = true;
	ret = lya_ufs_device_reset(&soc_io, soc);
	/* Device reset cannot repair an earlier partial SoC/clock sequence. */
	if (!ret)
		soc->faulted = prior_fault;
	return ret;
}

int lya_ufs_soc_ack_clocks_release(struct lya_ufs_soc_ack *soc)
{
	int ret = validate(soc);

	if (ret)
		return ret;
	ret = lya_ufs_subsystem_clock_health(soc->subsystem_clock);
	if (ret)
		goto fault;
	if (!soc->subsystem_clock_held)
		return 0;
	clk_disable_unprepare(soc->subsystem_clock);
	soc->subsystem_clock_held = false;
	ret = lya_ufs_subsystem_clock_health(soc->subsystem_clock);
fault:
	if (ret)
		soc->faulted = true;
	return ret;
}
