// SPDX-License-Identifier: GPL-2.0-only
/*
 * Kirin980 "cancer" internal-MPHY sequence extracted from Huawei 4.9
 * ufs-cancer.c:ufs_soc_init. Not connected to hardware. The VCC callback must
 * implement Huawei's conditional policy; it is not an unconditional toggle.
 * Idle sleep vote and the subsequent M-PHY / UFS HCI setup are not included.
 */
#include "lya-ufs-sequence.h"
#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif

#define SYS LYA_UFS_SYS
#define PMIC LYA_UFS_PMIC
#define BIT(n) (1U << (n))
#define TRY(x) do { int ret = (x); if (ret) return ret; } while (0)

int lya_ufs_cancer_soc_init(const struct lya_ufs_io *io, void *ctx)
{
	unsigned int val;

	if (!io || !io->write || !io->update || !io->delay_us ||
	    !io->conditional_vcc_cycle || !io->read || !io->subsystem_clock_init)
		return -EINVAL;

	TRY(io->subsystem_clock_init(ctx));
	TRY(io->update(ctx, SYS, 0xec, BIT(28), 0));
	TRY(io->update(ctx, SYS, 0xec, BIT(27), 0));
	TRY(io->write(ctx, SYS, 0x64, BIT(0)));
	TRY(io->write(ctx, SYS, 0x7c, BIT(16)));
	TRY(io->update(ctx, SYS, 0x04, 0, BIT(0)));
	TRY(io->delay_us(ctx, 10));
	TRY(io->update(ctx, SYS, 0x0c, 0, BIT(8)));
	TRY(io->update(ctx, SYS, 0x10, BIT(24), 0));
	TRY(io->update(ctx, SYS, 0x10, 0x3ff, 0x226));
	TRY(io->write(ctx, SYS, 0xf4, 0x4300));
	TRY(io->update(ctx, SYS, 0x18, 0, 0x3f));
	TRY(io->update(ctx, SYS, 0x5c, 0, 0x3f0000));
	TRY(io->update(ctx, SYS, 0x14, 0, BIT(4)));
	TRY(io->update(ctx, SYS, 0x04, BIT(16), 0));
	TRY(io->update(ctx, SYS, 0x08, BIT(0), 0));
	TRY(io->update(ctx, SYS, 0x0c, BIT(16), 0));
	TRY(io->write(ctx, SYS, 0x7c, BIT(17) | BIT(1)));
	TRY(io->update(ctx, SYS, 0x1c, 0, BIT(0)));
	TRY(io->delay_us(ctx, 1000));
	TRY(io->update(ctx, SYS, 0x10, 0, BIT(24)));
	TRY(io->write(ctx, SYS, 0x60, BIT(16)));
	TRY(io->conditional_vcc_cycle(ctx));
	TRY(io->write(ctx, PMIC, 0x43, 0));
	TRY(io->write(ctx, PMIC, 0x2e3, 0));
	TRY(io->write(ctx, PMIC, 0x43, 1));
	TRY(io->delay_us(ctx, 1000));
	TRY(io->write(ctx, SYS, 0x60, BIT(16) | BIT(0)));
	TRY(io->delay_us(ctx, 10000));
	TRY(io->update(ctx, SYS, 0x08, BIT(16), 0));
	TRY(io->update(ctx, SYS, 0x50, 0, BIT(1)));
	TRY(io->write(ctx, SYS, 0x7c, BIT(16) | BIT(0)));
	TRY(io->read(ctx, SYS, 0x7c, &val));
	if (val & BIT(0))
		TRY(io->delay_us(ctx, 1000));
	return 0;
}
