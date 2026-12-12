// SPDX-License-Identifier: GPL-2.0-only
/* Experimental LYA PCIe host. No device tree enables this driver yet. */
#include <linux/clk.h>
#include <linux/delay.h>
#include <linux/err.h>
#include <linux/gpio/consumer.h>
#include <linux/interrupt.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/workqueue.h>

#include "lya-pcie-bringup.h"
#include "lya-pcie-dwc.h"
#include "lya-pcie-compat.h"
#include "lya-pcie-root-state.h"
#include "lya-pcie-firmware.h" /* generated from the pinned EMUI kernel */

struct lya_pcie_host {
	struct lya_pcie_dwc dw;
	struct lya_pcie_bringup init;
	struct gpio_desc *perst;
	int (*poweron)(void *);
	int (*poweroff)(void *);
	void *power_data;
	bool enumerating;
	bool enumerated;
	bool faulted;
	struct work_struct link_work;
	struct kirin_pcie_register_event *event;
	struct lya_pcie_root_state root_state;
	struct pci_dev *closed_pm_root;
	struct pci_dev *closed_pm_endpoint;
};

static DEFINE_MUTEX(lya_host_lock);
static struct lya_pcie_host *lya_host;
/* Experimental Huawei-reference comparison; deliberately opt-in per boot. */
static bool root_bar_bypass;
module_param(root_bar_bypass, bool, 0600);
MODULE_PARM_DESC(root_bar_bypass, "Test clearing only the root port BAR0");
bool lya_wifi_disable_roam;
module_param_named(disable_roam, lya_wifi_disable_roam, bool, 0600);
MODULE_PARM_DESC(disable_roam, "Disable vendor roaming at interface initialization for diagnosis");
/* The shared-memory retry is restricted to the verified HI1103 PCI ID. */
bool lya_wifi_retry_transient = true;
module_param_named(retry_transient, lya_wifi_retry_transient, bool, 0600);
MODULE_PARM_DESC(retry_transient, "Experimentally tolerate a stable transient HI1103 shared-memory read failure");
bool lya_wifi_host_pm;
module_param_named(host_pm, lya_wifi_host_pm, bool, 0600);
MODULE_PARM_DESC(host_pm, "Experimentally allow the vendor WLAN transport sleep path");
bool lya_wifi_station_pm;
module_param_named(station_pm, lya_wifi_station_pm, bool, 0600);
MODULE_PARM_DESC(station_pm, "Experimentally allow Android station power-save requests");
bool lya_wifi_wowlan;
module_param_named(wowlan, lya_wifi_wowlan, bool, 0400);
MODULE_PARM_DESC(wowlan, "Enable the guarded single-station WoWLAN trial");

static void lya_linkdown_work(struct work_struct *work)
{
	struct lya_pcie_host *host = container_of(work, struct lya_pcie_host, link_work);
	struct kirin_pcie_register_event *event;

	mutex_lock(&lya_host_lock);
	event = host->event;
	mutex_unlock(&lya_host_lock);
	if (event && (event->events & KIRIN_PCIE_EVENT_LINKDOWN)) {
		event->notify.event = KIRIN_PCIE_EVENT_LINKDOWN;
		event->notify.user = event->user;
		event->callback(&event->notify);
	}
}

static irqreturn_t lya_linkdown_irq(int irq, void *data)
{
	struct lya_pcie_host *host = data;

	schedule_work(&host->link_work);
	return IRQ_HANDLED;
}

static void lya_cancel_link_work(void *data)
{
	struct lya_pcie_host *host = data;

	cancel_work_sync(&host->link_work);
}

int kirin_pcie_register_event(struct kirin_pcie_register_event *event)
{
	struct pci_dev *pci;
	int ret = 0;

	if (!event || !event->user || !event->callback ||
	    event->mode != KIRIN_PCIE_TRIGGER_CALLBACK)
		return -EINVAL;
	pci = event->user;
	mutex_lock(&lya_host_lock);
	if (!lya_host || !pci->bus || pci->bus->sysdata != &lya_host->dw.pci.pp)
		ret = -ENODEV;
	else if (lya_host->event && lya_host->event != event)
		ret = -EBUSY;
	else
		lya_host->event = event;
	mutex_unlock(&lya_host_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(kirin_pcie_register_event);

int kirin_pcie_deregister_event(struct kirin_pcie_register_event *event)
{
	struct lya_pcie_host *host;
	int ret = 0;

	mutex_lock(&lya_host_lock);
	host = lya_host;
	if (!host || host->event != event)
		ret = -ENOENT;
	else if (current_work() == &host->link_work)
		ret = -EDEADLK;
	else
		host->event = NULL;
	mutex_unlock(&lya_host_lock);
	if (!ret)
		cancel_work_sync(&host->link_work);
	return ret;
}
EXPORT_SYMBOL_GPL(kirin_pcie_deregister_event);

/* The existing clock and voltage providers already reserve these windows. */
static void __iomem *lya_shared_window(struct device *dev, const char *property,
					resource_size_t expected)
{
	struct device_node *node;
	struct resource res;
	void __iomem *base;
	int ret;

	node = of_parse_phandle(dev->of_node, property, 0);
	if (!node)
		return ERR_PTR(-EINVAL);
	ret = of_address_to_resource(node, 0, &res);
	of_node_put(node);
	if (ret)
		return ERR_PTR(ret);
	if (res.start != expected || resource_size(&res) < 0x1000)
		return ERR_PTR(-EINVAL);
	/* SCTRL/PMCTRL use dedicated W1 or masked bits; MMC1 still needs an owner. */
	base = devm_ioremap(dev, res.start, 0x1000);
	return base ?: ERR_PTR(-ENOMEM);
}

static int lya_endpoint_on(void *data)
{
	struct lya_pcie_host *host = data;
	int ret;

	if (!host->poweron)
		return -ENODEV;
	ret = host->poweron(host->power_data);
	if (ret)
		return ret;
	usleep_range(21000, 23000);
	gpiod_set_raw_value_cansleep(host->perst, 1);
	usleep_range(7000, 8000);
	return 0;
}

static void lya_endpoint_off(void *data)
{
	struct lya_pcie_host *host = data;

	gpiod_set_raw_value_cansleep(host->perst, 0);
	usleep_range(10000, 11000);
	if (host->poweroff)
		host->poweroff(host->power_data);
}

/* HI1103 defaults to INTx. The reference tree has no verified MSI interrupt;
 * let PCI mark this bus NO_MSI instead of letting DesignWare steal IRQ 0 as
 * its implicit MSI interrupt. An external MSI domain needs separate review.
 */
static int lya_pcie_intx_only(struct dw_pcie_rp *pp)
{
	struct device_node *np = to_dw_pcie_from_pp(pp)->dev->of_node;

	if (of_property_present(np, "msi-parent") || of_property_present(np, "msi-map"))
		return -EOPNOTSUPP;
	pp->bridge->msi_domain = 1;
	return 0;
}

static const struct dw_pcie_host_ops lya_host_ops = {
	.init = lya_pcie_install_own_ops,
	.msi_init = lya_pcie_intx_only,
};

/* LYA aliases the first 8 KiB of its 16 MiB DBI aperture as the config
 * window. The DesignWare core reserves that config window itself; claim the
 * remainder separately and provide a shared DBI mapping to avoid overlapping
 * request_mem_region() calls. Only the captured layout is accepted here.
 */
static int lya_pcie_map_aliased_dbi(struct platform_device *pdev,
				    struct lya_pcie_host *host)
{
	struct resource *dbi, *cfg;
	resource_size_t tail, size;

	dbi = platform_get_resource_byname(pdev, IORESOURCE_MEM, "dbi");
	cfg = platform_get_resource_byname(pdev, IORESOURCE_MEM, "config");
	if (!dbi || !cfg || dbi->start != 0xf4000000 ||
	    resource_size(dbi) != 0x1000000 || cfg->start != dbi->start ||
	    resource_size(cfg) != 0x2000)
		return -EINVAL;
	tail = cfg->end + 1;
	size = dbi->end - cfg->end;
	if (!devm_request_mem_region(&pdev->dev, tail, size, "lya-pcie-dbi-tail"))
		return -EBUSY;
	host->dw.pci.dbi_base = devm_ioremap(&pdev->dev, dbi->start, resource_size(dbi));
	if (!host->dw.pci.dbi_base)
		return -ENOMEM;
	host->dw.pci.dbi_phys_addr = dbi->start;
	return 0;
}

int kirin_pcie_power_notifiy_register(u32 rc_idx, int (*poweron)(void *),
				      int (*poweroff)(void *), void *data)
{
	int ret = 0;

	mutex_lock(&lya_host_lock);
	if (rc_idx || !lya_host)
		ret = -ENODEV;
	else if (lya_host->enumerating)
		ret = -EBUSY;
	else {
		lya_host->poweron = poweron;
		lya_host->poweroff = poweroff;
		lya_host->power_data = data;
	}
	mutex_unlock(&lya_host_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(kirin_pcie_power_notifiy_register);

int kirin_pcie_enumerate(u32 rc_idx)
{
	struct lya_pcie_host *host;
	bool faulted = false;
	int ret;

	mutex_lock(&lya_host_lock);
	host = lya_host;
	if (rc_idx || !host) {
		ret = -ENODEV;
		goto unlock;
	}
	if (host->enumerated) {
		ret = 0;
		goto unlock;
	}
	if (host->faulted) {
		ret = -EIO;
		goto unlock;
	}
	if (host->enumerating || !host->poweron || !host->poweroff) {
		ret = -EBUSY;
		goto unlock;
	}
	host->enumerating = true;
	mutex_unlock(&lya_host_lock);

	ret = lya_pcie_bringup_on(&host->init, lya_pcie_phy_firmware,
				  ARRAY_SIZE(lya_pcie_phy_firmware));
	if (!ret) {
		lya_pcie_dwc_set_accessible(&host->dw, true);
		ret = dw_pcie_host_init(&host->dw.pci.pp);
		if (ret) {
			lya_pcie_dwc_set_accessible(&host->dw, false);
			if (lya_pcie_bringup_off(&host->init)) {
				lya_pcie_dwc_set_accessible(&host->dw, true);
				dev_err(host->dw.pci.dev, "PCIe NOC did not become idle\n");
				faulted = true;
			}
		}
	}
	mutex_lock(&lya_host_lock);
	host->faulted = faulted;
	host->enumerating = false;
	host->enumerated = !ret;
unlock:
	mutex_unlock(&lya_host_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(kirin_pcie_enumerate);

/* Huawei caller must first stop endpoint DMA; PME shutdown is not ported. */
int kirin_pcie_pm_control(int power_ops, u32 rc_idx)
{
	struct lya_pcie_host *host;
	struct pci_dev *root;
	bool faulted = false;
	int ret;

	mutex_lock(&lya_host_lock);
	host = lya_host;
	if (rc_idx || !host || !host->enumerated) {
		ret = -ENODEV;
		goto unlock;
	}
	if (host->faulted || host->enumerating || host->closed_pm_root) {
		ret = -EBUSY;
		goto unlock;
	}
	if (power_ops != 1 && power_ops != 2) {
		ret = -EOPNOTSUPP;
		goto unlock;
	}
	/* PCI core tears down root-port services after the endpoint shutdown
	 * callback. Keep the root DBI powered until those accesses finish;
	 * otherwise PME removal reads an unpowered aperture and aborts.
	 * The endpoint driver has already disabled its interrupts and will
	 * still power down the WLAN device itself.
	 */
	if (power_ops == 2 && READ_ONCE(system_state) != SYSTEM_RUNNING) {
		dev_info(host->dw.pci.dev, "deferring PCIe root power-off for system shutdown\n");
		ret = 0;
		goto unlock;
	}
	host->enumerating = true;
	mutex_unlock(&lya_host_lock);

	root = pci_get_slot(host->dw.pci.pp.bridge->bus, PCI_DEVFN(0, 0));
	if (!root) {
		ret = -ENODEV;
		goto finish;
	}
	/* Native clock/reset ownership implements this root's power cycle;
	 * PMCSR is inaccessible while it is off. A generic D3 transition then
	 * fabricates D3cold from an all-ones read, and resume marks the closed
	 * WLAN endpoint permanently disconnected. Keep standard PCI D3 out of
	 * this controller's lifecycle; native clock gating still runs below. */
	root->dev_flags |= PCI_DEV_FLAGS_NO_D3;
	if (power_ops == 2) {
		if (!host->init.ready) {
			ret = -EALREADY;
			goto put_root;
		}
		ret = lya_pcie_root_save(root, &host->root_state);
		if (ret)
			goto put_root;
		dw_pcie_stop_link(&host->dw.pci);
		lya_pcie_dwc_set_accessible(&host->dw, false);
		ret = lya_pcie_bringup_off(&host->init);
		if (ret) {
			lya_pcie_dwc_set_accessible(&host->dw, true);
			faulted = true;
		}
	} else {
		if (!host->root_state.image) {
			ret = -EINVAL;
			goto put_root;
		}
		if (host->init.ready) {
			ret = -EALREADY;
			goto put_root;
		}
		ret = lya_pcie_bringup_on(&host->init, lya_pcie_phy_firmware,
					  ARRAY_SIZE(lya_pcie_phy_firmware));
		if (ret)
			goto put_root;
		lya_pcie_dwc_set_accessible(&host->dw, true);
		ret = dw_pcie_setup_rc(&host->dw.pci.pp);
		if (!ret)
			ret = dw_pcie_start_link(&host->dw.pci);
		if (!ret)
			ret = dw_pcie_wait_for_link(&host->dw.pci);
		if (!ret)
			ret = lya_pcie_root_restore(root, &host->root_state);
		if (ret) {
			dw_pcie_stop_link(&host->dw.pci);
			lya_pcie_dwc_set_accessible(&host->dw, false);
			if (lya_pcie_bringup_off(&host->init)) {
				lya_pcie_dwc_set_accessible(&host->dw, true);
				faulted = true;
			}
		} else {
			dev_info(host->dw.pci.dev, "private PCIe root state restored: buses=%06x command=%04x\n",
				 host->root_state.buses, host->root_state.command);
		}
	}
put_root:
	pci_dev_put(root);
finish:
	mutex_lock(&lya_host_lock);
	host->faulted |= faulted;
	host->enumerating = false;
unlock:
	mutex_unlock(&lya_host_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(kirin_pcie_pm_control);

/*
 * WLAN close already powers off this fixed PCI hierarchy. Generic PCI resume
 * must not walk its intentionally down link and mark the endpoint permanently
 * disconnected. Device PM prepares parents first and completes them last.
 * Pin both PCI functions and defer native transitions for that whole window.
 */
static int lya_pcie_prepare(struct device *dev)
{
	struct lya_pcie_host *host = dev_get_drvdata(dev);
	struct pci_dev *root, *endpoint;
	int ret = 0;

	mutex_lock(&lya_host_lock);
	if (host->enumerating) {
		ret = -EBUSY;
		goto out;
	}
	if (!host->enumerated || host->init.ready)
		goto out;
	if (host->faulted || !host->root_state.image) {
		ret = -EIO;
		goto out;
	}

	root = pci_get_slot(host->dw.pci.pp.bridge->bus, PCI_DEVFN(0, 0));
	if (!root) {
		ret = -ENODEV;
		goto out;
	}
	endpoint = root->subordinate ?
		pci_get_slot(root->subordinate, PCI_DEVFN(0, 0)) : NULL;
	if (!endpoint || root->vendor != PCI_VENDOR_ID_HUAWEI ||
	    root->device != 0x3680 || endpoint->vendor != PCI_VENDOR_ID_HUAWEI ||
	    endpoint->device != 0x1103) {
		pci_dev_put(endpoint);
		pci_dev_put(root);
		ret = -ENODEV;
		goto out;
	}

	host->closed_pm_root = root;
	host->closed_pm_endpoint = endpoint;
	dev_pm_syscore_device(&root->dev, true);
	dev_pm_syscore_device(&endpoint->dev, true);
out:
	mutex_unlock(&lya_host_lock);
	return ret;
}

static void lya_pcie_complete(struct device *dev)
{
	struct lya_pcie_host *host = dev_get_drvdata(dev);

	mutex_lock(&lya_host_lock);
	if (host->closed_pm_root) {
		dev_pm_syscore_device(&host->closed_pm_endpoint->dev, false);
		dev_pm_syscore_device(&host->closed_pm_root->dev, false);
		pci_dev_put(host->closed_pm_endpoint);
		pci_dev_put(host->closed_pm_root);
		host->closed_pm_endpoint = NULL;
		host->closed_pm_root = NULL;
	}
	mutex_unlock(&lya_host_lock);
}

int kirin_pcie_lp_ctrl(u32 rc_idx, u32 enable)
{
	struct lya_pcie_host *host;
	struct pci_dev *root;
	struct pci_dev *endpoint;
	int ret;

	if (enable > 1)
		return -EINVAL;
	mutex_lock(&lya_host_lock);
	host = lya_host;
	if (rc_idx || !host || !host->enumerated || !host->init.ready ||
	    host->enumerating || host->faulted) {
		ret = -ENODEV;
		goto out;
	}
	root = pci_get_slot(host->dw.pci.pp.bridge->bus, PCI_DEVFN(0, 0));
	if (!root) {
		ret = -ENODEV;
		goto out;
	}
	endpoint = root->subordinate ? pci_get_slot(root->subordinate, PCI_DEVFN(0, 0)) : NULL;
	if (!endpoint) {
		ret = -ENODEV;
		goto put_root_lp;
	}
	ret = enable ? pci_enable_link_state(endpoint, PCIE_LINK_STATE_L0S | PCIE_LINK_STATE_L1) :
		pci_disable_link_state(endpoint, PCIE_LINK_STATE_L0S | PCIE_LINK_STATE_L1);
	pci_dev_put(endpoint);
put_root_lp:
	pci_dev_put(root);
out:
	mutex_unlock(&lya_host_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(kirin_pcie_lp_ctrl);

/* Config-space reads only: retain AER status for comparison with startup.
 * AER may be absent or disabled, so report capability presence explicitly.
 */
static void lya_pcie_diag_errors(struct device *dev, struct pci_dev *pdev,
				const char *stage, const char *which)
{
	u32 uncorrectable = ~0U, correctable = ~0U, severity = ~0U;
	u16 devsta = 0xffff;
	int cap;

	if (!pdev)
		return;
	pcie_capability_read_word(pdev, PCI_EXP_DEVSTA, &devsta);
	cap = pci_find_ext_capability(pdev, PCI_EXT_CAP_ID_ERR);
	if (cap) {
		pci_read_config_dword(pdev, cap + PCI_ERR_UNCOR_STATUS, &uncorrectable);
		pci_read_config_dword(pdev, cap + PCI_ERR_COR_STATUS, &correctable);
		pci_read_config_dword(pdev, cap + PCI_ERR_UNCOR_SEVER, &severity);
	}
	dev_info(dev, "lya-pcie snapshot %s %s devsta=%04x aer=%03x uncorr=%08x corr=%08x severity=%08x\n",
		 stage, which, devsta, cap, uncorrectable, correctable, severity);
}

/* Clear only the assigned root BAR, never the type-1 bridge windows. */
void kirin_pcie_diag_root_bar_bypass(struct pci_dev *endpoint)
{
	struct pci_dev *root;
	u32 original = ~0U, observed = ~0U;
	int ret;

	if (!READ_ONCE(root_bar_bypass) || !endpoint)
		return;
	root = pci_upstream_bridge(endpoint);
	if (!root || root->hdr_type != PCI_HEADER_TYPE_BRIDGE ||
	    pci_resource_start(root, 0) != 0xf5000000 ||
	    pci_resource_len(root, 0) != 0x1000000 ||
	    !(pci_resource_flags(root, 0) & IORESOURCE_MEM) ||
	    (pci_resource_flags(root, 0) & IORESOURCE_MEM_64)) {
		dev_warn(&endpoint->dev, "lya-pcie root BAR experiment refused: unexpected resource\n");
		return;
	}
	ret = pci_read_config_dword(root, PCI_BASE_ADDRESS_0, &original);
	if (ret || original != 0xf5000000) {
		dev_warn(&endpoint->dev, "lya-pcie root BAR experiment refused: value=%08x ret=%d\n", original, ret);
		return;
	}
	ret = pci_write_config_dword(root, PCI_BASE_ADDRESS_0, 0);
	if (!ret)
		ret = pci_read_config_dword(root, PCI_BASE_ADDRESS_0, &observed);
	if (ret || (observed & PCI_BASE_ADDRESS_MEM_MASK)) {
		pci_write_config_dword(root, PCI_BASE_ADDRESS_0, original);
		dev_warn(&endpoint->dev, "lya-pcie root BAR experiment failed; restored, ret=%d\n", ret);
		return;
	}
	dev_info(&endpoint->dev, "lya-pcie root BAR experiment: %08x -> %08x\n", original, observed);
}
EXPORT_SYMBOL_GPL(kirin_pcie_diag_root_bar_bypass);

/* Read-only, best-effort snapshot before the vendor driver tears PCIe down. */
void kirin_pcie_diag_snapshot(struct pci_dev *endpoint, const char *stage)
{
	struct lya_pcie_host *host;
	struct dw_pcie *pci;
	struct pci_dev *root;
	u32 ep_cmd = ~0U, ep_bar = ~0U, root_cmd = ~0U;
	u16 ep_lnk = 0xffff, root_lnk = 0xffff;
	void __iomem *atu;

	if (!endpoint || in_interrupt() || !mutex_trylock(&lya_host_lock))
		return;
	host = lya_host;
	if (!host || !host->init.ready || host->enumerating)
		goto out_snapshot;
	pci = &host->dw.pci;
	root = pci_upstream_bridge(endpoint);
	pci_read_config_dword(endpoint, PCI_COMMAND, &ep_cmd);
	pci_read_config_dword(endpoint, PCI_BASE_ADDRESS_0, &ep_bar);
	pcie_capability_read_word(endpoint, PCI_EXP_LNKSTA, &ep_lnk);
	if (root) {
		u32 config[8] = { [0 ... 7] = ~0U };
		unsigned int i;
		int ret = 0;

		pci_read_config_dword(root, PCI_COMMAND, &root_cmd);
		pcie_capability_read_word(root, PCI_EXP_LNKSTA, &root_lnk);
		for (i = 0; i < ARRAY_SIZE(config); i++)
			ret |= pci_read_config_dword(root, 0x10 + 4 * i, &config[i]);
		dev_info(pci->dev, "lya-pcie snapshot %s root-config ret=%d 10=%08x 14=%08x 18=%08x 1c=%08x 20=%08x 24=%08x 28=%08x 2c=%08x\n",
			 stage, ret, config[0], config[1], config[2], config[3],
			 config[4], config[5], config[6], config[7]);
	}
	dev_info(pci->dev, "lya-pcie snapshot %s ep_cmd=%08x bar=%08x lnk=%04x root_cmd=%08x lnk=%04x elbi=%08x\n",
		 stage, ep_cmd, ep_bar, ep_lnk, root_cmd, root_lnk,
		 readl(host->dw.elbi + 0x400));
	lya_pcie_diag_errors(pci->dev, endpoint, stage, "endpoint");
	lya_pcie_diag_errors(pci->dev, root, stage, "root");
	/* Status-only reads from mappings already owned by this host. These can
	 * distinguish a lost NoC/clock gate from an intact address window. */
	dev_info(pci->dev, "lya-pcie snapshot %s noc_status=%08x mmc1_clk_status=%08x\n",
		 stage, readl(host->init.pmctrl + 0x394),
		 readl(host->init.power.mmc1_crg + 0x30c));
	atu = pci->atu_base;
	if (atu && pci->ops && pci->ops->read_dbi && pci->num_ob_windows > 1 &&
	    pci->atu_size >= 0x21c)
		dev_info(pci->dev, "lya-pcie snapshot %s ob1 ctl=%08x/%08x base=%08x:%08x limit=%08x target=%08x:%08x\n",
			 stage, pci->ops->read_dbi(pci, atu, 0x200, 4),
			 pci->ops->read_dbi(pci, atu, 0x204, 4),
			 pci->ops->read_dbi(pci, atu, 0x20c, 4),
			 pci->ops->read_dbi(pci, atu, 0x208, 4),
			 pci->ops->read_dbi(pci, atu, 0x210, 4),
			 pci->ops->read_dbi(pci, atu, 0x218, 4),
			 pci->ops->read_dbi(pci, atu, 0x214, 4));
out_snapshot:
	mutex_unlock(&lya_host_lock);
}
EXPORT_SYMBOL_GPL(kirin_pcie_diag_snapshot);

/* Huawei's diagnostic ABI returns either the LTSSM state or an L1 substate. */
u32 show_link_state(u32 rc_idx)
{
	struct lya_pcie_host *host;
	u32 state = 0; /* Huawei's powered-off/invalid-controller result. */

	mutex_lock(&lya_host_lock);
	host = lya_host;
	if (rc_idx || !host || !host->init.ready || host->enumerating || host->faulted)
		goto out;
	state = readl(host->dw.elbi + 0x410) & 0x3f;
	switch (state) {
	case 0x03: /* compliance */
	case 0x11: /* L0 */
	case 0x12: /* L0s */
	case 0x1b: /* loopback */
		break;
	case 0x14: { /* L1, including L1 substates */
		u32 substate = readl(host->dw.elbi + 0x414) & 0xc000;

		if (substate == 0x4000 || substate == 0xc000)
			state = substate;
		break;
	}
	default:
		state = 0xffff;
	}
out:
	mutex_unlock(&lya_host_lock);
	return state;
}
EXPORT_SYMBOL_GPL(show_link_state);

static int lya_pcie_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_pcie_host *host;
	void __iomem *phy;
	u32 *eye;
	int count;
	int irq;
	int ret;

	host = devm_kzalloc(dev, sizeof(*host), GFP_KERNEL);
	if (!host)
		return -ENOMEM;
	/* An explicit experimental opt-in permits reproducing the observed
	 * reference state with no dma-ranges and no programmed inbound windows.
	 * This does not establish the ACK hardware's actual DMA address limits.
	 * Never enable this option on an unverified device tree by default.
	 */
	if (of_property_read_bool(dev->of_node, "huawei,experimental-reference-dma")) {
		if (of_property_present(dev->of_node, "dma-ranges") ||
		    of_property_present(dev->of_node, "iommu-map") ||
		    of_dma_is_coherent(dev->of_node))
			return dev_err_probe(dev, -EINVAL, "conflicting reference DMA properties\n");
		dev_warn(dev, "experimental reference DMA path, address limits unverified\n");
	} else if (of_property_count_u32_elems(dev->of_node, "dma-ranges") <= 0) {
		return dev_err_probe(dev, -EINVAL, "explicit DMA ranges required\n");
	}
	ret = lya_pcie_map_aliased_dbi(pdev, host);
	if (ret)
		return dev_err_probe(dev, ret, "aliased DBI/config resources\n");

	/* ELBI and PHY are dedicated PCIe apertures. */
	host->dw.elbi = devm_platform_ioremap_resource_byname(pdev, "elbi");
	if (IS_ERR(host->dw.elbi))
		return PTR_ERR(host->dw.elbi);
	/* DesignWare also looks up the named ELBI resource. Share the mapping
	 * already claimed here instead of requesting the same window twice.
	 */
	host->dw.pci.elbi_base = host->dw.elbi;
	phy = devm_platform_ioremap_resource_byname(pdev, "phy");
	if (IS_ERR(phy))
		return PTR_ERR(phy);
	host->init.power.sctrl = lya_shared_window(dev, "huawei,sctrl", 0xfff0a000);
	if (IS_ERR(host->init.power.sctrl))
		return PTR_ERR(host->init.power.sctrl);
	host->init.power.mmc1_crg = lya_shared_window(dev, "huawei,mmc1-crg", 0xfc186000);
	if (IS_ERR(host->init.power.mmc1_crg))
		return PTR_ERR(host->init.power.mmc1_crg);
	host->init.pmctrl = lya_shared_window(dev, "huawei,pmctrl", 0xfff31000);
	if (IS_ERR(host->init.pmctrl))
		return PTR_ERR(host->init.pmctrl);

	host->init.phy.natural = phy;
	host->init.phy.sram = phy + 0x30000;
	host->init.phy.apb = phy + 0x40000;
	host->init.phy.elbi = host->dw.elbi;
	host->init.ref.mmc1_crg = host->init.power.mmc1_crg;
	host->init.ref.phy_apb = host->init.phy.apb;
	host->init.ref.elbi = host->dw.elbi;

	host->init.power.apb_phy = devm_clk_get(dev, "pcie_apb_phy");
	host->init.power.apb_sys = devm_clk_get(dev, "pcie_apb_sys");
	host->init.power.axi = devm_clk_get(dev, "pcie_aclk");
	host->init.power.aux = devm_clk_get(dev, "pcie_aux");
	if (IS_ERR(host->init.power.apb_phy))
		return dev_err_probe(dev, PTR_ERR(host->init.power.apb_phy), "PHY APB clock\n");
	if (IS_ERR(host->init.power.apb_sys))
		return dev_err_probe(dev, PTR_ERR(host->init.power.apb_sys), "system APB clock\n");
	if (IS_ERR(host->init.power.axi))
		return dev_err_probe(dev, PTR_ERR(host->init.power.axi), "PCIe AXI clock\n");
	if (IS_ERR(host->init.power.aux))
		return dev_err_probe(dev, PTR_ERR(host->init.power.aux), "PCIe auxiliary clock\n");
	host->perst = devm_gpiod_get(dev, "perst", GPIOD_OUT_LOW);
	if (IS_ERR(host->perst))
		return dev_err_probe(dev, PTR_ERR(host->perst), "PERST GPIO\n");

	/* Must be supplied from the exact LYA device tree, not another variant. */
	ret = of_property_read_u32_array(dev->of_node, "huawei,io-driver",
					 &host->init.io_reg, 3);
	if (ret)
		return ret;
	count = of_property_count_u32_elems(dev->of_node, "huawei,phy-eye");
	if (count <= 0 || count % 3 || count > 96)
		return -EINVAL;
	eye = devm_kcalloc(dev, count, sizeof(*eye), GFP_KERNEL);
	if (!eye)
		return -ENOMEM;
	ret = of_property_read_u32_array(dev->of_node, "huawei,phy-eye", eye, count);
	if (ret)
		return ret;
	host->init.eye = (const struct lya_pcie_eye_param *)eye;
	host->init.eye_count = count / 3;
	host->init.endpoint_on = lya_endpoint_on;
	host->init.endpoint_off = lya_endpoint_off;
	host->init.endpoint_data = host;
	host->dw.pci.dev = dev;
	host->dw.pci.pp.ops = &lya_host_ops;
	lya_pcie_dwc_setup(&host->dw);
	platform_set_drvdata(pdev, host);
	INIT_WORK(&host->link_work, lya_linkdown_work);
	ret = devm_add_action_or_reset(dev, lya_cancel_link_work, host);
	if (ret)
		return ret;
	irq = platform_get_irq_byname(pdev, "link_down");
	if (irq < 0)
		return irq;
	ret = devm_request_irq(dev, irq, lya_linkdown_irq, 0, "lya-pcie-linkdown", host);
	if (ret)
		return dev_err_probe(dev, ret, "PCIe link-down IRQ\n");

	mutex_lock(&lya_host_lock);
	if (lya_host)
		ret = -EBUSY;
	else {
		lya_host = host;
		ret = 0;
	}
	mutex_unlock(&lya_host_lock);
	return ret;
}

static const struct of_device_id lya_pcie_match[] = {
	{ .compatible = "huawei,lya-kirin980-pcie-experimental" },
	{ }
};

static const struct dev_pm_ops lya_pcie_pm = {
	.prepare = lya_pcie_prepare,
	.complete = lya_pcie_complete,
};

static struct platform_driver lya_pcie_driver = {
	.probe = lya_pcie_probe,
	.driver = {
		.name = "lya-kirin980-pcie",
		.of_match_table = lya_pcie_match,
		.suppress_bind_attrs = true,
		.pm = pm_sleep_ptr(&lya_pcie_pm),
	},
};
builtin_platform_driver(lya_pcie_driver);
