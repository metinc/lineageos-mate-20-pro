/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_LDI_H
#define LYA_BOE_LDI_H
#include "lya-boe-dsc.h"
/* Huawei V501 init_ldi / init_ldi_pxl_div, installed single-DSI BOE panel.
 * Caller owns clocks, serializes commits, has stopped LDI and drained DMA.
 * Keep frame masking asserted during init; an explicit frame
 * trigger remains owned by the ordered scanout path. Huawei deinit_ldi only
 * disables LDI_CTRL: never clear timing/pixel gates during panel sleep.
 */
static const struct lya_dsc_field lya_boe_ldi_fields[] = {
	{0x000, ~0U, 12 | (12 << 16)},
	{0x004, ~0U, 11}, {0x008, ~0U, 479},
	{0x00c, ~0U, 16 | (60 << 16)},
	{0x010, ~0U, 27}, {0x014, ~0U, 3119}, {0x018, ~0U, 0},
	{0x024, (3 << 3) | (1 << 13), 0},
	{0x028, 1, 1}, {0x030, 3, 1},
	{0x034, 0x3ffcf, 0x20041},
	{0x038, ~0U, 0}, {0x03c, ~0U, 0x24024},
	{0x040, ~0U, (0x3fc << 12) | (2ULL * 320000000 / 3 / 1000000)},
	{0x044, 1, 1}, {0x050, ~0U, 16}, {0x060, ~0U, 1},
	{0x210, 1, 1}, {0x214, 1, 0}, {0x218, 1, 1},
	{0x21c, 3, 3}, {0x220, 7, 2},
};

static inline int lya_boe_ldi_check(const struct lya_dsc_io *io,
				  unsigned int *bad_offset)
{
	unsigned int i;

	if (!io || !io->read || !io->write) return -EINVAL;
	/* Active-bank validation; programming-bank readback is not a latch proof. */
	if (io->read(io->ctx, 0x6c) & 1) return -EBUSY;
	for (i = 0; i < sizeof(lya_boe_ldi_fields) / sizeof(lya_boe_ldi_fields[0]); i++) {
		const struct lya_dsc_field *f = &lya_boe_ldi_fields[i];
		if ((io->read(io->ctx, f->offset) & f->mask) != f->value) {
			if (bad_offset) *bad_offset = f->offset;
			return -ENODEV;
		}
	}
	return 0;
}

static inline int lya_boe_ldi_initialize(const struct lya_dsc_io *io)
{
	unsigned int i, value;
	int ret = 0;

	if (!io || !io->read || !io->write) return -EINVAL;
	if (io->read(io->ctx, 0x6c) & 1) return -EBUSY;
	if (io->read(io->ctx, 0x24) & 1) return -EBUSY;
	/* Timing is shadowed. Select the programming bank for checked writes,
	 * then return every path to active reads. The next ordered frame latches
	 * it; the caller must validate active timing after that completed frame. */
	lya_dsc_field_write(io, 0x6c, 1, 1);
	if (!(io->read(io->ctx, 0x6c) & 1) || (io->read(io->ctx, 0x24) & 1)) {
		ret = -EIO;
		goto out;
	}
	/* Mask frame requests before changing timing or pixel gates. */
	lya_dsc_field_write(io, 0x44, 1, 1);
	if (!(io->read(io->ctx, 0x44) & 1)) {
		ret = -EIO;
		goto out;
	}
	for (i = 0; i < sizeof(lya_boe_ldi_fields) / sizeof(lya_boe_ldi_fields[0]); i++) {
		const struct lya_dsc_field *f = &lya_boe_ldi_fields[i];
		value = f->value;
		lya_dsc_field_write(io, f->offset, f->mask, value);
		if ((io->read(io->ctx, f->offset) & f->mask) != value) {
			ret = -EIO;
			break;
		}
	}
out:
	lya_dsc_field_write(io, 0x6c, 1, 0);
	return (io->read(io->ctx, 0x6c) & 1) ? -EIO : ret;
}
#endif
