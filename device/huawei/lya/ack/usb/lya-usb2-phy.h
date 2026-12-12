/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_USB2_PHY_H
#define LYA_USB2_PHY_H
#include <linux/types.h>
struct phy;
enum lya_bc12_type {
	LYA_BC12_UNKNOWN, LYA_BC12_SDP, LYA_BC12_CDP, LYA_BC12_DCP,
};
struct lya_bc12_vbus {
	int (*read)(void *ctx, bool *present);
	void *ctx;
};
struct lya_bc12_snapshot {
	u32 ctrl0, ctrl1, ctrl2, status;
};
/* Read/validate only the fixed DCP bias fields while sole PHY ownership holds. */
int lya_usb2_phy_bc12_check(struct phy *phy, const struct lya_bc12_vbus *vbus,
			  struct lya_bc12_snapshot *snapshot);
/* Boot-only observation, with DWC3 absent; no charging allowance granted. */
int lya_usb2_phy_bc12_diagnostic(struct phy *phy, const struct lya_bc12_vbus *vbus,
				  enum lya_bc12_type *type);
/* Live owner calls only with controller removed; DCP keeps VDP_SRC until end. */
int lya_usb2_phy_bc12_begin(struct phy *phy, const struct lya_bc12_vbus *vbus,
			 enum lya_bc12_type *type);
int lya_usb2_phy_bc12_end(struct phy *phy);
/* No controller MMIO: validate ownership, clock/reset readback and fault state. */
int lya_usb2_phy_check(struct phy *phy, bool active);
#endif
