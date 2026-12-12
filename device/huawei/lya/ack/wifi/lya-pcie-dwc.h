/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_DWC_H
#define LYA_PCIE_DWC_H

#include <linux/spinlock.h>
#include "pcie-designware.h"

/* Embedded in the eventual platform host, not registered independently. */
struct lya_pcie_dwc {
	struct dw_pcie pci;
	void __iomem *elbi;
	raw_spinlock_t dbi_lock;
	bool dbi_accessible;
};

void lya_pcie_dwc_setup(struct lya_pcie_dwc *host);
void lya_pcie_dwc_set_accessible(struct lya_pcie_dwc *host, bool accessible);
int lya_pcie_install_own_ops(struct dw_pcie_rp *pp);

#endif
