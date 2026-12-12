/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_DSI_HOST_H
#define LYA_BOE_DSI_HOST_H
#include "lya-boe-dphy.h"
/* V501 single DSI, BOE 1440x3120 command panel, VESA3x dual slice.
 * Huawei mipi_init + on_sub2, installed DT: 320MHz / 3 pixel clock,
 * horizontal porches/pulse 12, vertical 60/16/28. Caller has drained LDI,
 * disabled packets/HS requests and held PHY reset with clocks available.
 * Only defined source-owned fields are touched; no register snapshot replay.
 */
struct lya_dsi_host_field { unsigned int offset, mask, value; };
struct lya_boe_dsi_host_profile {
	struct lya_dsi_host_field fields[21];
};

static inline int lya_boe_dsi_host_calculate(unsigned int rate,
					struct lya_boe_dsi_host_profile *p)
{
	struct lya_boe_dphy_profile phy;
	unsigned int pixel = 320000000 / 3, hsa, hline, wake;
	int ret;

	if (!p) return -EINVAL;
	ret = lya_boe_dphy_calculate(rate, &phy);
	if (ret) return ret;
	hsa = (unsigned int)((12 * phy.lane_byte_clk + pixel - 1) / pixel);
	hline = (unsigned int)(((12 + 12 + 480 + 12) * phy.lane_byte_clk + pixel - 1) / pixel);
	wake = (unsigned int)(phy.lane_byte_clk / 1000 * 3 / 2 / 8);
	*p = (struct lya_boe_dsi_host_profile){ .fields = {
		{8, 0xf0000, 0x50000},
		{0x0c, 3, 0}, {0x10, 15, 5}, {0x14, 31, 0},
		{0x2c, 5, 5}, {0x34, 1, 1}, {0x38, 0x3f03, 0x3f00},
		{0x3c, 0x3fff, 480},
		{0x48, 0xfff, hsa}, {0x4c, 0xfff, hsa},
		{0x50, 0x7fff, hline},
		{0x54, 0x3ff, 28}, {0x58, 0x3ff, 60}, {0x5c, 0x3ff, 16},
		{0x60, 0x3fff, 3120}, {0x64, 0xffff, 480},
		{0x68, 0x10f7f00, 0}, {0x78, 0xffff, 0x7ff},
		{0x84, 0x1ffffff, 0x1000002},
		{0xe4, ~0U, hline * 3 / 2}, {0xe8, ~0U, (wake << 16) | 8},
	} };
	return 0;
}

static inline int lya_boe_dsi_host_check(const struct lya_dsi_io *io,
					const struct lya_boe_dsi_host_profile *p,
					unsigned int *bad_offset)
{
	unsigned int i;

	for (i = 0; i < sizeof(p->fields) / sizeof(p->fields[0]); i++) {
		const struct lya_dsi_host_field *f = &p->fields[i];
		if ((io->read(io->ctx, f->offset) & f->mask) != f->value) {
			if (bad_offset) *bad_offset = f->offset;
			return -ENODEV;
		}
	}
	return 0;
}

static inline int lya_boe_dsi_host_configure(const struct lya_dsi_io *io,
					    unsigned int rate, int clear)
{
	struct lya_boe_dsi_host_profile p;
	unsigned int i;
	int ret = lya_boe_dsi_host_calculate(rate, &p);

	if (ret) return ret;
	ret = lya_dphy_cold_preflight(io);
	if (ret) return ret;
	if ((io->read(io->ctx, 0xa0) & 15) || io->read(io->ctx, 0xa8))
		return -EBUSY;
	for (i = 0; i < sizeof(p.fields) / sizeof(p.fields[0]); i++) {
		const struct lya_dsi_host_field *f = &p.fields[i];
		ret = lya_dphy_update(io, f->offset, f->mask, clear ? 0 : f->value);
		if (ret) return ret;
	}
	return 0;
}
#endif
