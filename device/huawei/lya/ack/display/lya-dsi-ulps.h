/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSI_ULPS_H
#define LYA_DSI_ULPS_H
#include "lya-dsi-command.h"
/* Kirin980 four-lane DPHY, command mode. Caller has stopped LDI, serialized
 * commands and retained host clocks. Rails/PHY configuration remain owned.
 * Huawei v501 data-before-clock ULPS ordering, with fatal bounded timeouts.
 */
struct lya_dsi_ulps {
	unsigned int lpclk;
	unsigned int active;
};

#define LYA_DPHY_DATA_STOP 0xa90U
#define LYA_DPHY_ALL_STOP (LYA_DPHY_DATA_STOP | 4U)
#define LYA_DPHY_DATA_ACTIVE 0x1520U
#define LYA_DPHY_ALL_ACTIVE (LYA_DPHY_DATA_ACTIVE | 8U)

static inline int lya_dsi_phy_poll(const struct lya_dsi_io *io,
				 unsigned int mask, unsigned int expected)
{
	unsigned int i;
	for (i = 0; i < 100; i++) {
		if ((io->read(io->ctx, 0xb0) & mask) == expected)
			return 0;
		io->delay_us(io->ctx, 10);
	}
	return -ETIMEDOUT;
}

static inline int lya_dsi_ulps_host(const struct lya_dsi_io *io)
{
	if (io->read(io->ctx, 0) != 0x01201210 ||
	    !(io->read(io->ctx, 4) & 1) ||
	    !(io->read(io->ctx, 0x34) & 1) ||
	    (io->read(io->ctx, 0xa4) & 3) != 3)
		return -ENODEV;
	return 0;
}

static inline int lya_dsi_ulps_enter(const struct lya_dsi_io *io, struct lya_dsi_ulps *s)
{
	int ret;
	if (s->active)
		return 0;
	ret = lya_dsi_ulps_host(io);
	if (ret)
		return ret;
	if (io->read(io->ctx, 0xa8))
		return -EINVAL;
	ret = lya_dsi_poll(io, 0x15, 0x15);
	if (ret)
		return ret;
	ret = lya_dsi_phy_poll(io, LYA_DPHY_DATA_STOP | LYA_DPHY_ALL_ACTIVE | 1U,
			       LYA_DPHY_DATA_STOP | LYA_DPHY_ALL_ACTIVE | 1U);
	if (ret)
		return ret;
	s->lpclk = io->read(io->ctx, 0x94);
	/* Pull down automatic/HS clock requests only after data lanes stop. */
	io->write(io->ctx, 0x94, s->lpclk & ~3U);
	ret = lya_dsi_phy_poll(io, LYA_DPHY_ALL_STOP, LYA_DPHY_ALL_STOP);
	if (ret)
		return ret;
	io->write(io->ctx, 0xa8, 4); /* data request */
	ret = lya_dsi_phy_poll(io, LYA_DPHY_DATA_ACTIVE, 0);
	if (ret)
		return ret;
	io->write(io->ctx, 0xa8, 5); /* then clock request */
	ret = lya_dsi_phy_poll(io, LYA_DPHY_ALL_ACTIVE, 0);
	if (!ret)
		s->active = 1;
	return ret;
}

static inline int lya_dsi_ulps_exit(const struct lya_dsi_io *io, struct lya_dsi_ulps *s)
{
	int ret;
	if (!s->active)
		return 0;
	ret = lya_dsi_ulps_host(io);
	if (ret)
		return ret;
	if (io->read(io->ctx, 0xa8) != 5 ||
	    io->read(io->ctx, 0x94) != (s->lpclk & ~3U))
		return -EINVAL;
	ret = lya_dsi_phy_poll(io, LYA_DPHY_ALL_ACTIVE, 0);
	if (ret)
		return ret;
	io->write(io->ctx, 0xa8, 15); /* data and clock exit requests */
	ret = lya_dsi_phy_poll(io, LYA_DPHY_ALL_ACTIVE | 1U, LYA_DPHY_ALL_ACTIVE | 1U);
	if (ret)
		return ret;
	io->delay_us(io->ctx, 1000); /* DPHY wakeup interval */
	io->write(io->ctx, 0xa8, 0);
	ret = lya_dsi_phy_poll(io, LYA_DPHY_ALL_STOP, LYA_DPHY_ALL_STOP);
	if (ret)
		return ret;
	io->write(io->ctx, 0x94, s->lpclk);
	if (io->read(io->ctx, 0x94) != s->lpclk)
		return -EIO;
	/* Huawei v501 resets the packet engine after ULPS, retaining PHY setup. */
	io->write(io->ctx, 4, 0);
	io->delay_us(io->ctx, 5);
	io->write(io->ctx, 4, 1);
	ret = lya_dsi_ulps_host(io);
	if (!ret)
		ret = lya_dsi_poll(io, 0x15, 0x15);
	if (!ret)
		s->active = 0;
	return ret;
}
#endif
