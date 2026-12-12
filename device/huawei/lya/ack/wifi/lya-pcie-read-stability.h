/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_READ_STABILITY_H
#define LYA_PCIE_READ_STABILITY_H

/* Pure state update: the caller must perform the actual MMIO reads. */
struct lya_pcie_read_stability {
	unsigned int value;
	unsigned int streak;
	unsigned int valid;
};

static inline void lya_pcie_read_sample(struct lya_pcie_read_stability *s,
					unsigned int value)
{
	if (value == 0xffffffffU) {
		s->streak = 0;
		return;
	}
	s->valid++;
	if (!s->streak || s->value != value) {
		s->value = value;
		s->streak = 1;
	} else {
		s->streak++;
	}
}

#endif
