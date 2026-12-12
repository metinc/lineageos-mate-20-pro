/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_ROOT_STATE_H
#define LYA_PCIE_ROOT_STATE_H

/* The PCI core's working saved state is not a power-cycle snapshot: system
 * PM may overwrite it while DBI is inaccessible, then consume state_saved.
 * Keep the same private image as Huawei's pcie_save/restore_rc_cfg paths.
 * Caller serializes the native power lifecycle and holds DBI clock access.
 */
struct lya_pcie_root_state {
	struct pci_saved_state *image;
	u32 buses;
	u16 command;
};

static int lya_pcie_root_save(struct pci_dev *root,
			      struct lya_pcie_root_state *state)
{
	struct pci_saved_state *image;
	u32 id, buses;
	u16 command;
	int ret;

	if (pci_read_config_dword(root, PCI_VENDOR_ID, &id) ||
	    id != ((u32)root->device << 16 | root->vendor) ||
	    pci_read_config_dword(root, PCI_PRIMARY_BUS, &buses) || buses == ~0U ||
	    pci_read_config_word(root, PCI_COMMAND, &command))
		return -EIO;
	ret = pci_save_state(root);
	if (ret)
		return ret;
	image = pci_store_saved_state(root);
	if (!image)
		return -ENOMEM;
	/* Replace only after a complete new image exists. */
	kfree(state->image);
	state->image = image;
	state->buses = buses & 0xffffff;
	state->command = command & (PCI_COMMAND_IO | PCI_COMMAND_MEMORY | PCI_COMMAND_MASTER);
	return 0;
}

static int lya_pcie_root_restore(struct pci_dev *root,
				 struct lya_pcie_root_state *state)
{
	u32 buses, id;
	u16 command;
	int ret;

	if (!state->image)
		return -EINVAL;
	ret = pci_load_saved_state(root, state->image);
	if (ret)
		return ret;
	/* Generic resume may have sampled the gated PMCSR and cached D3cold.
	 * Native clocks are now on: reconcile through the real PCI power API
	 * before publishing the port to WLAN. Load first so any BAR recovery
	 * in pci_set_power_state() also uses our valid private snapshot. */
	ret = pci_set_power_state(root, PCI_D0);
	if (ret || root->current_state != PCI_D0)
		return ret ?: -EIO;
	pci_restore_state(root);
	if (pci_read_config_dword(root, PCI_VENDOR_ID, &id) ||
	    id != ((u32)root->device << 16 | root->vendor) ||
	    pci_read_config_dword(root, PCI_PRIMARY_BUS, &buses) ||
	    (buses & 0xffffff) != state->buses ||
	    pci_read_config_word(root, PCI_COMMAND, &command) ||
	    (command & (PCI_COMMAND_IO | PCI_COMMAND_MEMORY | PCI_COMMAND_MASTER)) != state->command)
		return -EIO;
	/* Huawei reloads after restore too: preserve a valid working snapshot
 * after pci_restore_state() has cleared state_saved. The private image
 * remains the authority on the next native power-on regardless. */
	return pci_load_saved_state(root, state->image);
}
#endif
