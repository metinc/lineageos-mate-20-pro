/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PPLL2_CORE_H
#define LYA_PPLL2_CORE_H
#include <linux/types.h>

/* Read-only inherited PPLL2 validation. A valid snapshot is not a firmware
 * vote and does not ensure that firmware will keep the PLL enabled. */
struct lya_ppll2_io {
 void *context;
 u32 (*read_crg)(void *context, unsigned int offset);
 u32 (*read_pmctrl)(void *context, unsigned int offset);
 void (*write_crg)(void *context, unsigned int offset, u32 value);
};

struct lya_ppll2_snapshot {
 u32 enable, gate, bypass, ctrl0, ctrl1, media;
};

static inline void lya_ppll2_read(const struct lya_ppll2_io *io,
                                  struct lya_ppll2_snapshot *s)
{
 s->enable = io->read_crg(io->context, 0x954);
 s->gate = io->read_crg(io->context, 0x958);
 s->bypass = io->read_crg(io->context, 0x95c);
 s->ctrl0 = io->read_pmctrl(io->context, 0x508);
 s->ctrl1 = io->read_pmctrl(io->context, 0x50c);
 s->media = io->read_crg(io->context, 0x418);
}

static inline bool lya_ppll2_valid(const struct lya_ppll2_io *io)
{
 struct lya_ppll2_snapshot a, b;
 const u32 vote = 1U << 5, lock = 1U << 26, media = 1U << 27;
 const u32 fields0 = 0x03fffffcU | lock;
 const u32 fields1 = 0x03ffffffU;
 u32 expected0 = (1U << 2) | (50U << 8) | (1U << 20) | (1U << 23) | lock;

 if (!io || !io->read_crg || !io->read_pmctrl)
  return false;
 lya_ppll2_read(io, &a);
 lya_ppll2_read(io, &b);
 if (((a.enable ^ b.enable) & vote) || ((a.gate ^ b.gate) & vote) ||
     ((a.bypass ^ b.bypass) & vote) || ((a.ctrl0 ^ b.ctrl0) & fields0) ||
     ((a.ctrl1 ^ b.ctrl1) & fields1) || ((a.media ^ b.media) & media))
  return false;
 /* Huawei's get_ppll_state checks these three CRG vote bits; PMCTRL lock
  * is checked independently. Direct PMCTRL enable/bypass bits are not
  * interpreted as the final PLL output in that implementation. */
 return (a.enable & vote) && (a.gate & vote) && !(a.bypass & vote) &&
        (a.media & media) && (a.ctrl0 & fields0) == expected0 &&
        (a.ctrl1 & (3U << 24)) == (3U << 24);
}

/* Reassert the already-active AP vote using Huawei's hiword-mask format.
 * The caller owns the AP vote for the rest of this boot: never clear an
 * inherited vote on release or on failure. No attempt is made to start an
 * inactive PLL, change its rate, or change other voters' bits. */
static inline bool lya_ppll2_reaffirm(const struct lya_ppll2_io *io)
{
 const u32 mask = 1U << (5 + 16), bit = 1U << 5;

 if (!io || !io->write_crg || !lya_ppll2_valid(io))
  return false;
 io->write_crg(io->context, 0x954, mask | bit);
 io->write_crg(io->context, 0x958, mask | bit);
 io->write_crg(io->context, 0x95c, mask);
 return lya_ppll2_valid(io);
}
#endif
