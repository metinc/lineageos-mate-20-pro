/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PCIE_COMPAT_H
#define LYA_PCIE_COMPAT_H

#include <linux/types.h>

struct pci_dev;
enum kirin_pcie_event {
	KIRIN_PCIE_EVENT_LINKUP = 1,
	KIRIN_PCIE_EVENT_LINKDOWN = 2,
	KIRIN_PCIE_EVENT_WAKE = 4,
	KIRIN_PCIE_EVENT_L1SS = 8,
	KIRIN_PCIE_EVENT_CPL_TIMEOUT = 16,
};

enum kirin_pcie_trigger {
	KIRIN_PCIE_TRIGGER_CALLBACK,
	KIRIN_PCIE_TRIGGER_COMPLETION,
};

struct kirin_pcie_notify {
	enum kirin_pcie_event event;
	void *user;
	void *data;
	u32 options;
};

struct kirin_pcie_register_event {
	u32 events;
	void *user;
	enum kirin_pcie_trigger mode;
	void (*callback)(struct kirin_pcie_notify *notify);
	struct kirin_pcie_notify notify;
	struct completion *completion;
	u32 options;
};

/* Huawei HI1103 host ABI: only root complex 0 exists on LYA. */
int kirin_pcie_enumerate(u32 rc_idx);
int kirin_pcie_power_notifiy_register(u32 rc_idx, int (*poweron)(void *),
				      int (*poweroff)(void *), void *data);
int kirin_pcie_register_event(struct kirin_pcie_register_event *event);
int kirin_pcie_deregister_event(struct kirin_pcie_register_event *event);
int kirin_pcie_pm_control(int power_ops, u32 rc_idx);
int kirin_pcie_lp_ctrl(u32 rc_idx, u32 enable);
void kirin_pcie_diag_snapshot(struct pci_dev *endpoint, const char *stage);
void kirin_pcie_diag_root_bar_bypass(struct pci_dev *endpoint);
u32 show_link_state(u32 rc_idx);

#endif
