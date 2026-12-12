/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_USB2_PHY_CORE_H
#define LYA_USB2_PHY_CORE_H

#include <linux/bitops.h>
#include <linux/errno.h>
#include <linux/types.h>

/* Cold-handoff experiment: USB2 only, combo PHY continuously in reset. */
enum lya_u2_bank { LYA_U2_CRG, LYA_U2_SC, LYA_U2_MISC };
enum lya_u2_clock { LYA_U2_HCLK, LYA_U2_ACLK, LYA_U2_REF, LYA_U2_REF2,
		    LYA_U2_CLOCKS };
#define LYA_U2_HCLK_BIT	BIT(25)
#define LYA_U2_ACLK_REF	(BIT(0) | BIT(1))
#define LYA_U2_RESETS	(BIT(6) | BIT(7))
#define LYA_U2_COMBO_N	BIT(1)
#define LYA_U2_CTRL_N	BIT(8)

struct lya_u2_io {
	int (*read)(void *ctx, unsigned int bank, u32 offset, u32 *value);
	int (*write)(void *ctx, unsigned int bank, u32 offset, u32 value);
	int (*clock)(void *ctx, unsigned int clock, bool on);
	int (*supply)(void *ctx, bool on);
	int (*voltage)(void *ctx);
	int (*health)(void *ctx);
	void (*delay)(void *ctx, unsigned int usec);
	void (*stage)(void *ctx, unsigned int stage);
};

struct lya_u2_state {
	const struct lya_u2_io *io;
	void *ctx;
	u32 saved[5];
	u32 eye;
	unsigned int clocks;
	bool supplied;
	bool leased;
	bool misc_open;
	bool active;
	bool faulted;
	int cleanup_error;
};

static const u32 lya_u2_sc_offsets[] = { 0x600, 0x604, 0x608, 0x60c, 0x618 };
static const u32 lya_u2_sc_masks[] = {
	BIT(5) | BIT(6) | BIT(8) | BIT(9), ~0U, BIT(0),
	BIT(3) | BIT(4) | BIT(12), BIT(0),
};

static int lya_u2_read(struct lya_u2_state *s, unsigned int bank,
		       u32 offset, u32 *value)
{
	return s->io->read(s->ctx, bank, offset, value);
}

static int lya_u2_expect(struct lya_u2_state *s, unsigned int bank,
			 u32 offset, u32 mask, u32 expected)
{
	u32 value;
	int ret;

	ret = lya_u2_read(s, bank, offset, &value);
	if (ret)
		return ret;
	return (value & mask) == expected ? 0 : -EBUSY;
}

/* Readback only our bits: unrelated domain fields are never overwritten. */
static int lya_u2_update(struct lya_u2_state *s, unsigned int bank,
			 u32 offset, u32 mask, u32 bits)
{
	u32 value;
	int ret;

	ret = lya_u2_read(s, bank, offset, &value);
	if (ret)
		return ret;
	ret = s->io->write(s->ctx, bank, offset,
			   (value & ~mask) | (bits & mask));
	if (ret)
		return ret;
	ret = lya_u2_expect(s, bank, offset, mask, bits & mask);
	return ret == -EBUSY ? -EIO : ret;
}

static int lya_u2_reset(struct lya_u2_state *s, bool assert)
{
	unsigned int i;
	int ret;

	ret = s->io->write(s->ctx, LYA_U2_CRG,
			   assert ? 0x090 : 0x094, LYA_U2_RESETS);
	if (ret)
		return ret;
	for (i = 0; i < 100; i++) {
		ret = lya_u2_expect(s, LYA_U2_CRG, 0x098,
				    LYA_U2_RESETS, assert ? LYA_U2_RESETS : 0);
		if (ret != -EBUSY)
			return ret;
		s->io->delay(s->ctx, 1);
	}
	return -ETIMEDOUT;
}

/* No USB_MISC access until all three observed bus-clock gates are on. */
static int lya_u2_access(struct lya_u2_state *s)
{
	int ret;

	ret = lya_u2_expect(s, LYA_U2_CRG, 0x00c,
			    LYA_U2_HCLK_BIT, LYA_U2_HCLK_BIT);
	if (ret)
		return ret;
	ret = lya_u2_expect(s, LYA_U2_CRG, 0x04c,
			    LYA_U2_ACLK_REF, LYA_U2_ACLK_REF);
	if (ret)
		return ret;
	return lya_u2_expect(s, LYA_U2_CRG, 0x098, LYA_U2_RESETS, 0);
}

static int lya_u2_cold(struct lya_u2_state *s)
{
	int ret;

	ret = lya_u2_expect(s, LYA_U2_CRG, 0x008, LYA_U2_HCLK_BIT, 0);
	if (!ret)
		ret = lya_u2_expect(s, LYA_U2_CRG, 0x00c, LYA_U2_HCLK_BIT, 0);
	if (!ret)
		ret = lya_u2_expect(s, LYA_U2_CRG, 0x048, LYA_U2_ACLK_REF, 0);
	if (!ret)
		ret = lya_u2_expect(s, LYA_U2_CRG, 0x04c, LYA_U2_ACLK_REF, 0);
	if (!ret)
		ret = lya_u2_expect(s, LYA_U2_CRG, 0x098,
				    LYA_U2_RESETS, LYA_U2_RESETS);
	/* USB2 PHY held reset, no ASP owner or alternate VBUS routing. */
	if (!ret)
		ret = lya_u2_expect(s, LYA_U2_SC, 0x618,
				    BIT(0) | BIT(5) | BIT(6) | BIT(7), 0);
	if (!ret)
		ret = lya_u2_expect(s, LYA_U2_SC, 0x1b8, BIT(18), 0);
	if (!ret)
		ret = lya_u2_expect(s, LYA_U2_SC, 0x1bc, BIT(18), 0);
	return ret;
}

/*
 * Stop first contains hardware, then restores owned SCTRL fields and drops
 * resource references. A failed reset/restore retains power and clocks;
 * blind power removal after uncertain MMIO would be less safe.
 */
static int lya_u2_stop(struct lya_u2_state *s)
{
	unsigned int i;
	int ret, phy_ret;

	if (!s->leased)
		return 0;
	s->active = false;
	if (s->misc_open && !lya_u2_access(s))
		lya_u2_update(s, LYA_U2_MISC, 0x0a0,
			      LYA_U2_CTRL_N | LYA_U2_COMBO_N, 0);
	phy_ret = lya_u2_update(s, LYA_U2_SC, 0x618, BIT(0), 0);
	ret = lya_u2_reset(s, true);
	if (ret || phy_ret) {
		ret = ret ? ret : phy_ret;
		goto retain;
	}
	s->misc_open = false;
	/* A failed CCF prepare may retain dependencies without a consumer ref. */
	ret = s->io->health(s->ctx);
	if (ret)
		goto retain;
	for (i = 0; i < 5; i++) {
		ret = lya_u2_update(s, LYA_U2_SC, lya_u2_sc_offsets[i],
				    lya_u2_sc_masks[i], s->saved[i]);
		if (ret)
			goto retain;
	}
	while (s->clocks) {
		i = s->clocks - 1;
		ret = s->io->clock(s->ctx, i, false);
		if (ret)
			goto retain;
		s->clocks--;
		/* The void CCF unprepare consumed our reference even on HW failure. */
		ret = s->io->health(s->ctx);
		if (ret)
			goto retain;
	}
	if (s->supplied) {
		ret = s->io->supply(s->ctx, false);
		if (ret)
			goto retain;
		s->supplied = false;
	}
	s->leased = false;
	return 0;
retain:
	s->faulted = true;
	s->cleanup_error = ret;
	return ret;
}

static int lya_u2_start(struct lya_u2_state *s)
{
	u32 value;
	unsigned int i;
	int ret;

	if (s->faulted)
		return -EIO;
	if (s->active)
		return 0;
	ret = s->io->health(s->ctx);
	if (ret)
		return ret;
	ret = lya_u2_cold(s);
	if (ret)
		return ret;
	for (i = 0; i < 5; i++) {
		ret = lya_u2_read(s, LYA_U2_SC, lya_u2_sc_offsets[i],
				  &s->saved[i]);
		if (ret)
			return ret;
	}
	ret = s->io->voltage(s->ctx);
	if (ret != 3200000)
		return ret < 0 ? ret : -ERANGE;
	s->leased = true;
	ret = s->io->supply(s->ctx, true);
	if (ret)
		goto fail;
	s->supplied = true;
	ret = s->io->voltage(s->ctx);
	if (ret != 3200000) {
		ret = ret < 0 ? ret : -ERANGE;
		goto fail;
	}
	/* LDO23 is present before clearing VREGBYPASS (SCTRL, not misc). */
	ret = lya_u2_update(s, LYA_U2_SC, 0x60c, BIT(12), 0);
	if (ret)
		goto fail;
	s->io->stage(s->ctx, 1);
	for (i = 0; i < LYA_U2_CLOCKS; i++) {
		ret = s->io->clock(s->ctx, i, true);
		if (ret)
			goto fail;
		s->clocks++;
		ret = s->io->health(s->ctx);
		if (ret)
			goto fail;
	}
	s->io->delay(s->ctx, 100);
	ret = lya_u2_reset(s, true);
	if (ret)
		goto fail;
	s->io->delay(s->ctx, 100);
	ret = lya_u2_reset(s, false);
	if (ret)
		goto fail;
	s->misc_open = true;
	ret = lya_u2_access(s);
	if (ret)
		goto fail;
	/* Both controller and combo reset must have followed misc reset. */
	ret = lya_u2_expect(s, LYA_U2_MISC, 0x0a0,
			    LYA_U2_CTRL_N | LYA_U2_COMBO_N, 0);
	if (ret)
		goto fail;
	s->io->stage(s->ctx, 2);
	/* No PHY ownership changes: ASP and its drive-VBUS selector stay zero. */
	ret = lya_u2_expect(s, LYA_U2_SC, 0x618,
			    BIT(0) | BIT(5) | BIT(6) | BIT(7), 0);
	if (ret)
		goto fail;
	ret = lya_u2_update(s, LYA_U2_SC, 0x60c, BIT(3) | BIT(4), BIT(4));
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_SC, 0x608, BIT(0), 0);
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_SC, 0x600,
				    BIT(8) | BIT(9), BIT(8) | BIT(9));
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_SC, 0x604, ~0U, s->eye);
	if (ret)
		goto fail;
	s->io->delay(s->ctx, 100);
	ret = lya_u2_update(s, LYA_U2_SC, 0x618, BIT(0), BIT(0));
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_MISC, 0x004, BIT(1), BIT(1));
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_MISC, 0x07c, 0xf0, 0);
	if (ret)
		goto fail;
	s->io->delay(s->ctx, 100);
	/* Combo PHY stays reset; the USB2 controller alone is released. */
	ret = lya_u2_update(s, LYA_U2_MISC, 0x0a0,
			    LYA_U2_CTRL_N | LYA_U2_COMBO_N, LYA_U2_CTRL_N);
	if (ret)
		goto fail;
	s->io->delay(s->ctx, 100);
	/* Input validity overrides, not physical VBUS source controls. */
	ret = lya_u2_update(s, LYA_U2_MISC, 0x000,
			    BIT(6) | BIT(7), BIT(6) | BIT(7));
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_SC, 0x600,
				    BIT(5) | BIT(6), BIT(5) | BIT(6));
	if (ret)
		goto fail;
	s->io->delay(s->ctx, 10000);
	ret = lya_u2_read(s, LYA_U2_MISC, 0x0a0, &value);
	if (!ret && (value & (LYA_U2_CTRL_N | LYA_U2_COMBO_N)) != LYA_U2_CTRL_N)
		ret = -EIO;
	if (ret)
		goto fail;
	s->active = true;
	s->io->stage(s->ctx, 3);
	return 0;
fail:
	lya_u2_stop(s);
	return ret;
}

#endif
