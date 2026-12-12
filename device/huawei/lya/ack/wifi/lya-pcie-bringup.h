/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_BRINGUP_H
#define LYA_PCIE_BRINGUP_H

#include "lya-pcie-phy.h"
#include "lya-pcie-power.h"
#include "lya-pcie-refclk.h"

struct lya_pcie_eye_param {
	u32 index;
	u32 mask;
	u32 value;
};

/* All resources and callback lifetimes are owned and serialized by the host. */
struct lya_pcie_bringup {
	struct lya_pcie_power power;
	struct lya_pcie_phy phy;
	struct lya_pcie_refclk ref;
	void __iomem *pmctrl;
	const struct lya_pcie_eye_param *eye;
	size_t eye_count;
	u32 io_reg, io_mask, io_value;
	int (*endpoint_on)(void *data);
	void (*endpoint_off)(void *data);
	void *endpoint_data;
	bool endpoint_enabled;
	bool ready;
};

int lya_pcie_bringup_on(struct lya_pcie_bringup *pcie, const u16 *firmware,
			size_t words);
int lya_pcie_bringup_off(struct lya_pcie_bringup *pcie);

#endif
