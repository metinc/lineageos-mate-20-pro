/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_DSC_H
#define LYA_BOE_DSC_H
/* V501, installed BOE 1440x3120: dual 720x30 slices, RGB8, 8 bpp.
 * No saved register image. The profile follows Huawei init_dsc and the
 * lcd_kit_vesa3_config RC tables. Caller owns DSS clocks, stops LDI and drains
 * the preceding frame before either reset or initialization.
 */
struct lya_dsc_io {
	void *ctx;
	unsigned int (*read)(void *, unsigned int);
	void (*write)(void *, unsigned int, unsigned int);
};

enum {
	LYA_DSC_SLICE_WIDTH = 720, LYA_DSC_SLICE_HEIGHT = 30,
	LYA_DSC_GROUPS = (LYA_DSC_SLICE_WIDTH + 2) / 3,
	/* Slice bits are divisible by 48; trim the 246 extra mux bits to 240. */
	LYA_DSC_EXTRA = (3 * (48 + 4 * 8 + 4 - 2) / 48) * 48,
	LYA_DSC_FINAL_OFFSET = 8192 - 512 * 8 + LYA_DSC_EXTRA,
	LYA_DSC_FINAL_SCALE = 8 * 8192 / (8192 - LYA_DSC_FINAL_OFFSET),
	LYA_DSC_NFL = (12 * 2048 + LYA_DSC_SLICE_HEIGHT - 2) /
		(LYA_DSC_SLICE_HEIGHT - 1),
	LYA_DSC_SLICE_BPG = (2048 * (8192 - 6144 + LYA_DSC_EXTRA) +
		LYA_DSC_GROUPS * LYA_DSC_SLICE_HEIGHT - 1) /
		(LYA_DSC_GROUPS * LYA_DSC_SLICE_HEIGHT),
	LYA_DSC_SCALE_INCREMENT = 2048 * LYA_DSC_FINAL_OFFSET /
		((LYA_DSC_FINAL_SCALE - 9) * (LYA_DSC_NFL + LYA_DSC_SLICE_BPG)),
	LYA_DSC_HRD_DELAY = (8192 - 6144 + 512 * 8 + LYA_DSC_GROUPS * 12 + 7) / 8,
};

struct lya_dsc_field {
	unsigned int offset, mask, value;
};

static const struct lya_dsc_field lya_boe_dsc_fields[] = {
	{0x008, 0xf, 0xb},
	{0x00c, 0x3ffffff, 8 | (9 << 4) | (1 << 10) | (1 << 11) | (8 << 16)},
	{0x010, ~0U, (719 << 16) | 3119},
	{0x014, ~0U, (719 << 16) | 29},
	{0x018, 0xffff, LYA_DSC_SLICE_WIDTH},
	{0x01c, ~0U, ((LYA_DSC_HRD_DELAY - 512) << 16) | 512},
	{0x020, ~0U, (LYA_DSC_SCALE_INCREMENT << 16) | 32},
	{0x024, 0x1fffff, (12 << 16) | (LYA_DSC_GROUPS / (32 - 8))},
	{0x028, ~0U, (LYA_DSC_SLICE_BPG << 16) | LYA_DSC_NFL},
	{0x02c, ~0U, (LYA_DSC_FINAL_OFFSET << 16) | 6144},
	{0x030, 0xffffff, (12 << 16) | 3},
	{0x034, 0xffffff, (6 << 20) | 8192},
	{0x038, 0xffffff, 0x330b0b},
	{0x03c, ~0U, 0x0e1c2a38}, {0x040, ~0U, 0x46546269},
	{0x044, ~0U, 0x7077797b}, {0x048, ~0U, 0x7d7e0000},
	{0x04c, ~0U, 0x01020100}, {0x050, ~0U, 0x094009be},
	{0x054, ~0U, 0x19fc19fa}, {0x058, ~0U, 0x19f81a38},
	{0x05c, ~0U, 0x1a781ab6}, {0x060, ~0U, 0x2af62b34},
	{0x064, ~0U, 0x2b743b74}, {0x068, ~0U, 0x6bf40000},
	{0x06c, 0xf, 0}, {0x070, 0x3fff, 24 | (21 << 8)},
	{0x074, ~0U, (LYA_DSC_GROUPS - 1) << 16},
	{0x078, 1, 0}, {0x07c, ~0U, 0}, {0x080, ~0U, 7},
	{0x084, ~0U, 0},
};

static inline void lya_dsc_field_write(const struct lya_dsc_io *io,
				     unsigned int offset, unsigned int mask,
				     unsigned int value)
{
	unsigned int old = io->read(io->ctx, offset);

	io->write(io->ctx, offset, (old & ~mask) | (value & mask));
}

static inline int lya_dsc_check(const struct lya_dsc_io *io)
{
	unsigned int i;

	if ((io->read(io->ctx, 0x228) & 1) != 1 ||
	    (io->read(io->ctx, 0x804) & 7) != 6 ||
	    (io->read(io->ctx, 0xcb4) & 1) != 1 ||
	    (io->read(io->ctx, 0xcb8) & 1))
		return -EIO;
	for (i = 0; i < sizeof(lya_boe_dsc_fields) / sizeof(lya_boe_dsc_fields[0]); i++) {
		const struct lya_dsc_field *f = &lya_boe_dsc_fields[i];

		if ((io->read(io->ctx, 0xc00 + f->offset) & f->mask) != f->value)
			return -EIO;
	}
	return 0;
}

static inline int lya_dsc_reset(const struct lya_dsc_io *io)
{
	unsigned int i;

	if (io->read(io->ctx, 0x24) & 1)
		return -EBUSY;
	lya_dsc_field_write(io, 0xcb8, 1, 1);
	/* Clear every functional compression field, keeping clocks available.
	 * A subsequent init must reconstruct the profile without retained state. */
	for (i = 0; i < sizeof(lya_boe_dsc_fields) / sizeof(lya_boe_dsc_fields[0]); i++) {
		const struct lya_dsc_field *f = &lya_boe_dsc_fields[i];

		if (f->offset <= 0x078)
			lya_dsc_field_write(io, 0xc00 + f->offset, f->mask, 0);
	}
	lya_dsc_field_write(io, 0x228, 1, 0);
	lya_dsc_field_write(io, 0x804, 7, 0);
	lya_dsc_field_write(io, 0xcb4, 1, 1);
	lya_dsc_field_write(io, 0xcb8, 1, 0);
	for (i = 0; i < sizeof(lya_boe_dsc_fields) / sizeof(lya_boe_dsc_fields[0]); i++) {
		const struct lya_dsc_field *f = &lya_boe_dsc_fields[i];

		if (f->offset <= 0x078 &&
		    (io->read(io->ctx, 0xc00 + f->offset) & f->mask))
			return -EIO;
	}
	if ((io->read(io->ctx, 0x228) & 1) || (io->read(io->ctx, 0x804) & 7) ||
	    (io->read(io->ctx, 0xcb8) & 1))
		return -EIO;
	return 0;
}

static inline int lya_dsc_init(const struct lya_dsc_io *io)
{
	unsigned int i;
	static const unsigned int status_masks[] = {
		0xfffffff, 0xffff, 0xfffffff, 0xfffffff, 0xfffffff, 0xfffffff,
		0x3fff, 0x3fff, 0xffffff, 0xffffff, 0x3ff,
	};

	if (io->read(io->ctx, 0x24) & 1)
		return -EBUSY;
	lya_dsc_field_write(io, 0x228, 1, 1);
	lya_dsc_field_write(io, 0xcb8, 1, 1);
	for (i = 0; i < sizeof(lya_boe_dsc_fields) / sizeof(lya_boe_dsc_fields[0]); i++) {
		const struct lya_dsc_field *f = &lya_boe_dsc_fields[i];

		lya_dsc_field_write(io, 0xc00 + f->offset, f->mask, f->value);
	}
	for (i = 0; i < sizeof(status_masks) / sizeof(status_masks[0]); i++)
		lya_dsc_field_write(io, 0xc88 + i * 4, status_masks[i], 0);
	lya_dsc_field_write(io, 0xcb4, 1, 1);
	lya_dsc_field_write(io, 0xcb8, 1, 0);
	lya_dsc_field_write(io, 0x804, 7, 6);
	return lya_dsc_check(io);
}
#endif
