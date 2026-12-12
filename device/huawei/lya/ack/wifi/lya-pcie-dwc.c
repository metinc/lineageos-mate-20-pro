// SPDX-License-Identifier: GPL-2.0-only
/* Kirin 980 sideband DBI and link operations for the ACK DesignWare core. */
#include <linux/bitops.h>
#include <linux/io.h>
#include <linux/kernel.h>
#include <linux/spinlock.h>

#include "lya-pcie-dwc.h"

#define ELBI_CTRL0 0x000
#define ELBI_CTRL1 0x004
#define ELBI_CTRL7 0x01c
#define ELBI_STATUS0 0x400
#define ELBI_DBI_ENABLE BIT(21)
#define ELBI_LTSSM_ENABLE BIT(11)
#define ELBI_LINK_UP 0x8020

static bool lya_dbi_try_read(struct dw_pcie *pci, void __iomem *base,
			     u32 reg, size_t size, u32 *result)
{
	struct lya_pcie_dwc *host = container_of(pci, struct lya_pcie_dwc, pci);
	unsigned long flags;
	u32 old, value = ~0U;

	raw_spin_lock_irqsave(&host->dbi_lock, flags);
	if (!host->dbi_accessible) {
		raw_spin_unlock_irqrestore(&host->dbi_lock, flags);
		*result = ~0U;
		return false;
	}
	old = readl(host->elbi + ELBI_CTRL1);
	writel(old | ELBI_DBI_ENABLE, host->elbi + ELBI_CTRL1);
	if (dw_pcie_read(base + reg, size, &value))
		value = ~0U;
	writel(old & ~ELBI_DBI_ENABLE, host->elbi + ELBI_CTRL1);
	raw_spin_unlock_irqrestore(&host->dbi_lock, flags);
	*result = value;
	return true;
}

static u32 lya_dbi_read(struct dw_pcie *pci, void __iomem *base,
			u32 reg, size_t size)
{
	u32 value;

	lya_dbi_try_read(pci, base, reg, size, &value);
	return value;
}

static bool lya_dbi_try_write(struct dw_pcie *pci, void __iomem *base,
			       u32 reg, size_t size, u32 value)
{
	struct lya_pcie_dwc *host = container_of(pci, struct lya_pcie_dwc, pci);
	unsigned long flags;
	u32 old;

	raw_spin_lock_irqsave(&host->dbi_lock, flags);
	if (!host->dbi_accessible) {
		raw_spin_unlock_irqrestore(&host->dbi_lock, flags);
		return false;
	}
	old = readl(host->elbi + ELBI_CTRL0);
	writel(old | ELBI_DBI_ENABLE, host->elbi + ELBI_CTRL0);
	dw_pcie_write(base + reg, size, value);
	writel(old & ~ELBI_DBI_ENABLE, host->elbi + ELBI_CTRL0);
	raw_spin_unlock_irqrestore(&host->dbi_lock, flags);
	return true;
}

static void lya_dbi_write(struct dw_pcie *pci, void __iomem *base,
			  u32 reg, size_t size, u32 value)
{
	lya_dbi_try_write(pci, base, reg, size, value);
}

static int lya_own_conf_read(struct pci_bus *bus, unsigned int devfn,
			     int where, int size, u32 *value)
{
	struct dw_pcie_rp *pp = bus->sysdata;
	struct dw_pcie *pci = to_dw_pcie_from_pp(pp);

	if (PCI_SLOT(devfn) || PCI_FUNC(devfn)) {
		*value = ~0U;
		return PCIBIOS_DEVICE_NOT_FOUND;
	}
	if (!lya_dbi_try_read(pci, pci->dbi_base, where, size, value))
		return PCIBIOS_DEVICE_NOT_FOUND;
	return PCIBIOS_SUCCESSFUL;
}

static int lya_own_conf_write(struct pci_bus *bus, unsigned int devfn,
			      int where, int size, u32 value)
{
	struct dw_pcie_rp *pp = bus->sysdata;
	struct dw_pcie *pci = to_dw_pcie_from_pp(pp);

	if (PCI_SLOT(devfn) || PCI_FUNC(devfn))
		return PCIBIOS_DEVICE_NOT_FOUND;
	if (!lya_dbi_try_write(pci, pci->dbi_base, where, size, value))
		return PCIBIOS_DEVICE_NOT_FOUND;
	return PCIBIOS_SUCCESSFUL;
}

static struct pci_ops lya_own_pci_ops = {
	.read = lya_own_conf_read,
	.write = lya_own_conf_write,
};

int lya_pcie_install_own_ops(struct dw_pcie_rp *pp)
{
	struct dw_pcie *pci = to_dw_pcie_from_pp(pp);
	struct lya_pcie_dwc *host = container_of(pci, struct lya_pcie_dwc, pci);

	if (pp->ecam_enabled)
		return -EOPNOTSUPP;
	/* Configuration traffic shares the DBI aperture; leave it in the
	 * downstream mode outside the serialized local DBI accesses above.
	 */
	writel(readl(host->elbi + ELBI_CTRL0) & ~ELBI_DBI_ENABLE, host->elbi + ELBI_CTRL0);
	writel(readl(host->elbi + ELBI_CTRL1) & ~ELBI_DBI_ENABLE, host->elbi + ELBI_CTRL1);
	pp->bridge->ops = &lya_own_pci_ops;
	return 0;
}

static bool lya_link_up(struct dw_pcie *pci)
{
	struct lya_pcie_dwc *host = container_of(pci, struct lya_pcie_dwc, pci);
	unsigned long flags;
	bool up;

	raw_spin_lock_irqsave(&host->dbi_lock, flags);
	up = host->dbi_accessible &&
		(readl(host->elbi + ELBI_STATUS0) & ELBI_LINK_UP) == ELBI_LINK_UP;
	raw_spin_unlock_irqrestore(&host->dbi_lock, flags);
	return up;
}

static int lya_start_link(struct dw_pcie *pci)
{
	struct lya_pcie_dwc *host = container_of(pci, struct lya_pcie_dwc, pci);
	u32 val = readl(host->elbi + ELBI_CTRL7);

	writel(val | ELBI_LTSSM_ENABLE, host->elbi + ELBI_CTRL7);
	return 0;
}

static void lya_stop_link(struct dw_pcie *pci)
{
	struct lya_pcie_dwc *host = container_of(pci, struct lya_pcie_dwc, pci);
	u32 val = readl(host->elbi + ELBI_CTRL7);

	writel(val & ~ELBI_LTSSM_ENABLE, host->elbi + ELBI_CTRL7);
}

static const struct dw_pcie_ops lya_pcie_ops = {
	.read_dbi = lya_dbi_read,
	.write_dbi = lya_dbi_write,
	.link_up = lya_link_up,
	.start_link = lya_start_link,
	.stop_link = lya_stop_link,
};

void lya_pcie_dwc_setup(struct lya_pcie_dwc *host)
{
	raw_spin_lock_init(&host->dbi_lock);
	host->pci.ops = &lya_pcie_ops;
}

void lya_pcie_dwc_set_accessible(struct lya_pcie_dwc *host, bool accessible)
{
	unsigned long flags;

	raw_spin_lock_irqsave(&host->dbi_lock, flags);
	host->dbi_accessible = accessible;
	raw_spin_unlock_irqrestore(&host->dbi_lock, flags);
}
