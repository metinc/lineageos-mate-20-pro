/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_DPHY_H
#define LYA_BOE_DPHY_H
#include "lya-dsi-command.h"
#include "lya-dsi-ulps.h"
#include "lya-boe-dphy-profile.h"
/* Cold PHY building block, not a host initializer. Caller must stop/drain LDI,
 * finish panel sleep, retain clocks/voltage ownership and power the host down.
 * Success leaves the command engine off and HS requests disabled.
 */
static inline int lya_dphy_checked_write(const struct lya_dsi_io *io,
		unsigned int offset, unsigned int value, unsigned int mask)
{
	io->write(io->ctx, offset, value);
	return (io->read(io->ctx, offset) & mask) == (value & mask) ? 0 : -EIO;
}

static inline int lya_dphy_update(const struct lya_dsi_io *io,
		unsigned int offset, unsigned int mask, unsigned int value)
{
	return lya_dphy_checked_write(io, offset,
		(io->read(io->ctx, offset) & ~mask) | (value & mask), mask);
}

static inline int lya_dphy_test_code(const struct lya_dsi_io *io,
		unsigned int address, unsigned int value)
{
	int ret;

	ret = lya_dphy_checked_write(io, 0xb8, address, 0x100ff);
	if (!ret) ret = lya_dphy_checked_write(io, 0xb4, 2, 3);
	if (!ret) ret = lya_dphy_checked_write(io, 0xb4, 0, 3);
	if (!ret) ret = lya_dphy_checked_write(io, 0xb8, value, 0x100ff);
	if (!ret) ret = lya_dphy_checked_write(io, 0xb4, 2, 3);
	if (!ret) ret = lya_dphy_checked_write(io, 0xb4, 0, 3);
	return ret;
}

static inline unsigned int lya_dphy_reduce(unsigned int value)
{
	return value ? value - 1 : 0;
}

static inline int lya_boe_dphy_program(const struct lya_dsi_io *io,
		const struct lya_boe_dphy_profile *p)
{
	const unsigned int pll[][2] = {
		{0x10042, 0x21}, {0x10046, p->rg_cp | (p->rg_lpf_r << 4)},
		{0x10048, p->rg_0p8v | (p->rg_2p5g << 1) | (p->rg_320m << 2) | (p->rg_band_sel << 3)},
		{0x10049, p->rg_pre_div}, {0x1004a, p->rg_div},
		{0x1004f, 0xf0}, {0x10050, 0xc0}, {0x10051, 0x22},
		{0x10053, p->rg_vrefsel_vcm}, {0x10054, 3}, {0x1004b, 1},
	};
	const unsigned int clock[] = {p->clk_pre_delay, p->clk_post_delay,
		p->clk_t_lpx, p->clk_t_hs_prepare, p->clk_t_hs_zero, p->clk_t_hs_trial};
	const unsigned int data[] = {p->data_pre_delay, p->data_post_delay,
		p->data_t_lpx, p->data_t_hs_prepare, p->data_t_hs_zero, p->data_t_hs_trial};
	unsigned int i, j;
	int ret;

	for (i = 0; i < sizeof(pll) / sizeof(pll[0]); i++) {
		ret = lya_dphy_test_code(io, pll[i][0], pll[i][1]);
		if (ret) return ret;
	}
	/* Transmission property includes all five physical lane slots. */
	for (i = 0; i < 5; i++) {
		ret = lya_dphy_test_code(io, 0x10077 + (i << 5), 0x43);
		if (ret) return ret;
	}
	for (i = 0; i < 6; i++) {
		ret = lya_dphy_test_code(io, 0x100b0 + i, lya_dphy_reduce(clock[i]));
		if (ret) return ret;
	}
	/* Data lane slots 0,1,3,4: slot 2 belongs to the clock lane. */
	for (i = 0; i < 5; i++) {
		if (i == 2) continue;
		for (j = 0; j < 6; j++) {
			ret = lya_dphy_test_code(io, 0x10070 + (i << 5) + j,
				lya_dphy_reduce(data[j]));
			if (ret) return ret;
		}
	}
	return 0;
}

static inline int lya_dphy_cold_preflight(const struct lya_dsi_io *io)
{
	if (!io || !io->read || !io->write || !io->delay_us)
		return -EINVAL;
	if (io->read(io->ctx, 0) != 0x01201210)
		return -ENODEV;
	if ((io->read(io->ctx, 4) & 1) || (io->read(io->ctx, 0x94) & 3))
		return -EBUSY;
	return 0;
}

static inline int lya_boe_dphy_hold_reset(const struct lya_dsi_io *io)
{
	int ret = lya_dphy_cold_preflight(io);

	if (!ret) ret = lya_dphy_checked_write(io, 0xa0, 0, 0xf);
	if (!ret) ret = lya_dphy_checked_write(io, 0xa8, 0, 0xf);
	return ret;
}

static inline int lya_boe_dphy_start(const struct lya_dsi_io *io, unsigned int rate)
{
	struct lya_boe_dphy_profile p;
	unsigned int i;
	int ret = lya_boe_dphy_calculate(rate, &p);

	if (ret) return ret;
	ret = lya_dphy_cold_preflight(io);
	if (ret) return ret;
	if ((io->read(io->ctx, 0xa0) & 0xf) || io->read(io->ctx, 0xa8))
		return -EBUSY;
	ret = lya_dphy_update(io, 0xa4, 3, 3);
	if (!ret) ret = lya_dphy_update(io, 8, 0xffff, p.clk_division | (p.clk_division << 8));
	if (!ret) ret = lya_dphy_checked_write(io, 0xb4, 0, 3);
	if (!ret) ret = lya_dphy_checked_write(io, 0xb4, 1, 3);
	if (!ret) ret = lya_dphy_checked_write(io, 0xb4, 0, 3);
	if (!ret) ret = lya_boe_dphy_program(io, &p);
	if (!ret) ret = lya_dphy_checked_write(io, 0xa0, 0xf, 0xf);
	if (ret) goto failed;
	/* Huawei allows half a second for PLL lock and lane stop. Both are fatal
	 * prerequisites here, including the clock lane with HS disabled. */
	for (i = 0; i < 500; i++) {
		if ((io->read(io->ctx, 0xb0) & 0xa95) == 0xa95)
			break;
		io->delay_us(io->ctx, 1000);
	}
	if (i == 500) {
		ret = -ETIMEDOUT;
		goto failed;
	}
	ret = lya_dphy_update(io, 0xa4, 0xff00, p.phy_stop_wait_time << 8);
	if (!ret) ret = lya_dphy_update(io, 0x98, 0x3ff03ff,
		p.clk_lane_lp2hs_time | (p.clk_lane_hs2lp_time << 16));
	if (!ret) ret = lya_dphy_update(io, 0xf4, 0x7fff, 0x7fff);
	if (!ret) ret = lya_dphy_update(io, 0x9c, 0x3ff03ff,
		p.data_lane_lp2hs_time | (p.data_lane_hs2lp_time << 16));
	if (!ret) ret = lya_dphy_update(io, 0xfc, 1, 0);
	if (!ret) return 0;
failed:
	/* Never release an uncertain PHY or turn on the packet engine. */
	if (lya_dphy_checked_write(io, 0xa0, 0, 0xf))
		return -EIO;
	return ret;
}

static inline int lya_boe_dphy_adopt(const struct lya_dsi_io *io, unsigned int rate)
{
	struct lya_boe_dphy_profile p;
	unsigned int clock_time, data_time, expected_clock, expected_data;
	int ret = lya_boe_dphy_calculate(rate, &p);

	if (ret) return ret;
	ret = lya_dsi_ulps_host(io);
	if (ret) return ret;
	clock_time = io->read(io->ctx, 0x98) & 0x3ff03ff;
	data_time = io->read(io->ctx, 0x9c) & 0x3ff03ff;
	expected_clock = p.clk_lane_lp2hs_time | (p.clk_lane_hs2lp_time << 16);
	expected_data = p.data_lane_lp2hs_time | (p.data_lane_hs2lp_time << 16);
	/* Installed firmware adds eight byte-clock cycles to both LP-to-HS
	 * waits. Accept that paired inherited variant, without saving it for
	 * replay: cold start programs the complete Huawei source profile. */
	if (!((clock_time == expected_clock && data_time == expected_data) ||
	      (clock_time == expected_clock + 8 && data_time == expected_data + 8)))
		return -ENODEV;
	if (io->read(io->ctx, 0xa8) || (io->read(io->ctx, 0xa0) & 15) != 15 ||
	    (io->read(io->ctx, 0x94) & 3) != 3 ||
	    (io->read(io->ctx, 8) & 0xffff) != (p.clk_division | (p.clk_division << 8)) ||
	    (io->read(io->ctx, 0xa4) & 0xff03) != ((p.phy_stop_wait_time << 8) | 3) ||
	    (io->read(io->ctx, 0xf4) & 0x7fff) != 0x7fff || (io->read(io->ctx, 0xfc) & 1))
		return -ENODEV;
	return 0;
}

static inline int lya_boe_dphy_sleep(const struct lya_dsi_io *io,
				    const struct lya_dsi_ulps *ulps)
{
	int ret;

	if (!ulps->active || io->read(io->ctx, 0xa8) != 5 ||
	    io->read(io->ctx, 0x94) != (ulps->lpclk & ~3U))
		return -EINVAL;
	ret = lya_dsi_ulps_host(io);
	if (!ret) ret = lya_dphy_update(io, 4, 1, 0);
	if (!ret) ret = lya_boe_dphy_hold_reset(io);
	return ret;
}

static inline int lya_boe_dphy_resume(const struct lya_dsi_io *io,
				     struct lya_dsi_ulps *ulps, unsigned int rate)
{
	int ret, cleanup;

	if (!ulps->active)
		return -EINVAL;
	ret = lya_boe_dphy_start(io, rate);
	if (ret) return ret;
	ret = lya_dsi_phy_poll(io, LYA_DPHY_ALL_ACTIVE | 1U, LYA_DPHY_ALL_ACTIVE | 1U);
	if (!ret) ret = lya_dphy_update(io, 0x94, 3, 3);
	if (!ret) {
		io->delay_us(io->ctx, 5);
		ret = lya_dphy_update(io, 4, 1, 1);
	}
	if (!ret) ret = lya_dsi_ulps_host(io);
	if (!ret) ret = lya_dsi_poll(io, 0x15, 0x15);
	if (!ret) {
		ulps->active = 0;
		return 0;
	}
	cleanup = lya_dphy_update(io, 4, 1, 0);
	if (!cleanup) cleanup = lya_dphy_update(io, 0x94, 3, 0);
	if (!cleanup) cleanup = lya_boe_dphy_hold_reset(io);
	return cleanup ? -EIO : ret;
}
#endif
