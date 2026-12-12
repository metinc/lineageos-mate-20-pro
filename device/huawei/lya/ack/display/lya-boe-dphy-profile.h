/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_DPHY_PROFILE_H
#define LYA_BOE_DPHY_PROFILE_H
/* Installed BOE DPHY timing inputs: 19.2MHz reference, normal LP11,
 * 10MHz escape clock, clk_post_adjust=230 and both LPX adjustments=-64.
 * Pure calculation only; cold PHY register/reset ownership is separate.
 */
struct lya_boe_dphy_profile {
	unsigned int rg_cp, rg_lpf_r, rg_band_sel, rg_pre_div, rg_div;
	unsigned int rg_0p8v, rg_2p5g, rg_320m, rg_vrefsel_vcm;
	unsigned int clk_pre_delay, clk_post_delay, clk_t_hs_prepare, clk_t_lpx;
	unsigned int clk_t_hs_zero, clk_t_hs_trial;
	unsigned int data_pre_delay, data_post_delay, data_t_hs_prepare, data_t_lpx;
	unsigned int data_t_hs_zero, data_t_hs_trial;
	unsigned int clk_lane_lp2hs_time, clk_lane_hs2lp_time;
	unsigned int data_lane_lp2hs_time, data_lane_hs2lp_time;
	unsigned int phy_stop_wait_time, clk_division;
	unsigned long long lane_byte_clk;
};

static inline unsigned int lya_dphy_ceil(unsigned int value, unsigned int unit)
{
	return (value + unit - 1) / unit;
}

static inline int lya_boe_dphy_calculate(unsigned int bit_clock_mhz,
				       struct lya_boe_dphy_profile *p)
{
	unsigned long long lane_clock;
	unsigned int ui, byte, prepare, limit;

	/* Both rates are in the installed DT. Reject other board profiles. */
	if (!p || (bit_clock_mhz != 480 && bit_clock_mhz != 500))
		return -EINVAL;
	*p = (struct lya_boe_dphy_profile){0};
	p->rg_pre_div = 1;
	p->rg_div = (unsigned int)(2ULL * bit_clock_mhz * 2 * 1000000 / 19200000);
	lane_clock = p->rg_div * 9600000ULL;
	p->rg_cp = 3;
	p->rg_2p5g = 1;
	p->rg_vrefsel_vcm = 0x5d;
	ui = (unsigned int)(100000000000ULL / lane_clock);
	byte = 8 * ui;
	prepare = 4000 + (4 + 35) * ui;
	limit = 8500 + 6 * ui - 8 * ui;
	if (prepare > limit)
		prepare = limit;
	p->clk_t_hs_prepare = lya_dphy_ceil(6600, byte);
	/* Evaluate signed DT corrections before converting to cycle counts. */
	p->clk_t_lpx = lya_dphy_ceil(20100 - 64 * ui - 6600, byte);
	p->clk_t_hs_zero = lya_dphy_ceil(30000 + 3 * byte - 6600, byte);
	p->clk_t_hs_trial = lya_dphy_ceil(6000 + 3 * byte, byte);
	p->data_t_hs_prepare = lya_dphy_ceil(prepare, byte);
	p->data_t_lpx = lya_dphy_ceil(20100 - 64 * ui - prepare, byte);
	p->data_t_hs_zero = lya_dphy_ceil(14500 + 10 * ui + 3 * byte - prepare, byte);
	p->data_t_hs_trial = lya_dphy_ceil(6000 + 4 * ui + 8 * ui + 3 * byte, byte);
	p->clk_post_delay = p->data_t_hs_trial +
		lya_dphy_ceil(6000 + 52 * ui + byte + 230 * ui, byte);
	p->data_pre_delay = 2 + p->clk_t_lpx + p->clk_t_hs_prepare +
		p->clk_t_hs_zero + 8 + lya_dphy_ceil(8 * ui + byte, byte);
	p->clk_lane_lp2hs_time = p->clk_t_lpx + p->clk_t_hs_prepare + p->clk_t_hs_zero + 12;
	p->clk_lane_hs2lp_time = p->clk_t_hs_trial + p->clk_post_delay + 12;
	p->data_lane_lp2hs_time = p->data_pre_delay + 5 + p->data_t_lpx +
		p->data_t_hs_prepare + p->data_t_hs_zero + 7;
	p->data_lane_hs2lp_time = p->data_t_hs_trial + 13;
	p->phy_stop_wait_time = p->clk_post_delay + 4 + p->clk_t_hs_trial +
		lya_dphy_ceil(11000, byte) - (4 + p->data_t_hs_trial) + 3;
	p->lane_byte_clk = lane_clock / 8;
	p->clk_division = (unsigned int)((p->lane_byte_clk / 2 + 9999999) / 10000000);
	return 0;
}
#endif
