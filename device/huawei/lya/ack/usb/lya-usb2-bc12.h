/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_USB2_BC12_H
#define LYA_USB2_BC12_H

#include "lya-usb2-phy-core.h"
#include "lya-usb2-phy.h"

/* Kirin980: BC_CTRL2 is SCTRL+0x610, NOT OTG+0x38 (dwc3-mar.c).
 * Detection always removes its bias. The live owner may then hold DCP VDP_SRC
 * with DWC3 absent, withdraw charging permission and release it before data or
 * PHY shutdown. No Type-C or adapter-voltage negotiation.
 */
#define LYA_BC_CTRL0 0x30
#define LYA_BC_CTRL1 0x34
#define LYA_BC_STS0  0x3c
#define LYA_BC_CTRL2 0x610
#define LYA_BC_SUSPEND_N BIT(9)
#define LYA_BC_DM_PULL BIT(8)
#define LYA_BC_MODE BIT(0)
#define LYA_BC_DCD BIT(1)
#define LYA_BC_SELECT BIT(2)
#define LYA_BC_VDAT (BIT(3) | BIT(4))
#define LYA_BC_BIAS (LYA_BC_DCD | LYA_BC_SELECT | LYA_BC_VDAT)
#define LYA_BC_SESSION BIT(0)
#define LYA_BC_DP_HIGH BIT(6)
#define LYA_BC_CHGDET BIT(8)

/* SESSION was low with PMIC VBUS high before BC mode entry on the device.
 * Use independent PMIC presence through its existing owner before every sample.
 */
static int lya_bc12_status(struct lya_u2_state *s, const struct lya_bc12_vbus *vbus, u32 *value)
{
	bool present;
	int ret = vbus->read(vbus->ctx, &present);

	if (ret || !present)
		return ret ?: -ENOLINK;
	return lya_u2_read(s, LYA_U2_MISC, LYA_BC_STS0, value);
}

/* Always attempt every cleanup write, including after a failed readback.
 * No error may publish a detected type. Failed cleanup latches the PHY fault;
 * the glue must not start the child on an uncertain D+/D- state.
 */
static int lya_bc12_cleanup(struct lya_u2_state *s, u32 saved_ctrl0)
{
	int ret, first;

	first = lya_u2_update(s, LYA_U2_SC, LYA_BC_CTRL2, LYA_BC_BIAS, 0);
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL0,
			    LYA_BC_DM_PULL | LYA_BC_SUSPEND_N, LYA_BC_SUSPEND_N);
	if (!first)
		first = ret;
	s->io->delay(s->ctx, 10000);
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL1, LYA_BC_MODE, 0);
	if (!first)
		first = ret;
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL0,
			    LYA_BC_DM_PULL | LYA_BC_SUSPEND_N, saved_ctrl0);
	if (!first)
		first = ret;
	if (first) {
		s->faulted = true;
		s->cleanup_error = first;
	}
	return first;
}

/* Caller holds PHY mutex, owns its sole init/power references, and has not
 * populated DWC3. No runtime sysfs trigger: refcounts alone cannot stop DMA.
 * DCD is bounded to 900 ms; ten consecutive low samples are required. Primary
 * and secondary each settle for 40 ms, following both Huawei implementations.
 */
static int lya_bc12_detect(struct lya_u2_state *s, const struct lya_bc12_vbus *vbus,
			     enum lya_bc12_type *type)
{
	enum lya_bc12_type detected = LYA_BC12_UNKNOWN;
	u32 ctrl0, ctrl1, ctrl2, value;
	unsigned int elapsed, low = 0;
	int ret, cleanup;

	*type = LYA_BC12_UNKNOWN;
	if (!vbus || !vbus->read)
		return -EINVAL;
	if (!s->active || !s->leased || s->faulted)
		return -EHOSTDOWN;
	ret = lya_u2_access(s);
	if (ret)
		return ret;
	ret = lya_u2_read(s, LYA_U2_MISC, LYA_BC_CTRL0, &ctrl0);
	if (ret)
		return ret;
	ret = lya_u2_read(s, LYA_U2_MISC, LYA_BC_CTRL1, &ctrl1);
	if (ret)
		return ret;
	ret = lya_u2_read(s, LYA_U2_SC, LYA_BC_CTRL2, &ctrl2);
	if (ret)
		return ret;
	if ((ctrl0 & LYA_BC_DM_PULL) || (ctrl1 & LYA_BC_MODE) ||
	    (ctrl2 & LYA_BC_BIAS))
		return -EBUSY;
	ret = lya_bc12_status(s, vbus, &value);
	if (ret)
		return ret;
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL1, LYA_BC_MODE, LYA_BC_MODE);
	if (ret)
		goto out;
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL0, LYA_BC_SUSPEND_N, 0);
	if (ret)
		goto out;
	ret = lya_u2_update(s, LYA_U2_SC, LYA_BC_CTRL2, LYA_BC_BIAS, LYA_BC_DCD);
	if (ret)
		goto out;
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL0, LYA_BC_DM_PULL, LYA_BC_DM_PULL);
	if (ret)
		goto out;
	s->io->delay(s->ctx, 50000);
	for (elapsed = 50; elapsed <= 900; elapsed += 10) {
		ret = lya_bc12_status(s, vbus, &value);
		if (ret)
			goto out;
		low = value & LYA_BC_DP_HIGH ? 0 : low + 1;
		if (low == 10)
			break;
		if (elapsed < 900)
			s->io->delay(s->ctx, 10000);
	}
	if (low != 10) {
		ret = -ETIMEDOUT;
		goto out;
	}
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL0, LYA_BC_DM_PULL, 0);
	if (ret)
		goto out;
	ret = lya_u2_update(s, LYA_U2_SC, LYA_BC_CTRL2, LYA_BC_BIAS, LYA_BC_VDAT);
	if (ret)
		goto out;
	s->io->delay(s->ctx, 40000);
	ret = lya_bc12_status(s, vbus, &value);
	if (ret)
		goto out;
	detected = value & LYA_BC_CHGDET ? LYA_BC12_UNKNOWN : LYA_BC12_SDP;
	ret = lya_u2_update(s, LYA_U2_SC, LYA_BC_CTRL2, LYA_BC_BIAS, 0);
	if (ret || detected == LYA_BC12_SDP)
		goto out;
	ret = lya_u2_update(s, LYA_U2_SC, LYA_BC_CTRL2,
			    LYA_BC_BIAS, LYA_BC_SELECT | LYA_BC_VDAT);
	if (ret)
		goto out;
	s->io->delay(s->ctx, 40000);
	ret = lya_bc12_status(s, vbus, &value);
	if (!ret)
		detected = value & LYA_BC_CHGDET ? LYA_BC12_DCP : LYA_BC12_CDP;
out:
	cleanup = lya_bc12_cleanup(s, ctrl0);
	if (cleanup)
		return cleanup;
	if (!ret)
		ret = lya_bc12_status(s, vbus, &value);
	if (!ret)
		*type = detected;
	return ret;
}
/* Retain DCP VDP_SRC only while the controller is absent. Caller saves ctrl0
 * for a checked release before dropping PHY resources or re-starting data.
 */
static int lya_bc12_dcp_hold(struct lya_u2_state *s, const struct lya_bc12_vbus *vbus,
			    u32 *saved_ctrl0)
{
	u32 value;
	int ret, cleanup;

	ret = lya_bc12_status(s, vbus, &value);
	if (ret)
		return ret;
	ret = lya_u2_read(s, LYA_U2_MISC, LYA_BC_CTRL0, saved_ctrl0);
	if (ret)
		return ret;
	ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL1, LYA_BC_MODE, LYA_BC_MODE);
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_MISC, LYA_BC_CTRL0,
			LYA_BC_SUSPEND_N | LYA_BC_DM_PULL, 0);
	if (!ret)
		ret = lya_u2_update(s, LYA_U2_SC, LYA_BC_CTRL2, LYA_BC_BIAS, LYA_BC_VDAT);
	if (!ret)
		ret = lya_bc12_status(s, vbus, &value);
	if (!ret)
		return 0;
	cleanup = lya_bc12_cleanup(s, *saved_ctrl0);
	return cleanup ?: ret;
}
/* A classification does not prove retained analog bias stayed programmed.
 * Check owned fields without writes, then recheck physical presence/epoch.
 */
static int lya_bc12_dcp_check(struct lya_u2_state *s, const struct lya_bc12_vbus *vbus,
			    struct lya_bc12_snapshot *snapshot)
{
	struct lya_bc12_snapshot observed;
	int ret;

	if (!vbus || !vbus->read || !snapshot)
		return -EINVAL;
	if (!s->active || !s->leased || s->faulted)
		return -EHOSTDOWN;
	ret = lya_u2_access(s);
	if (!ret)
		ret = lya_u2_read(s, LYA_U2_MISC, LYA_BC_CTRL0, &observed.ctrl0);
	if (!ret)
		ret = lya_u2_read(s, LYA_U2_MISC, LYA_BC_CTRL1, &observed.ctrl1);
	if (!ret)
		ret = lya_u2_read(s, LYA_U2_SC, LYA_BC_CTRL2, &observed.ctrl2);
	if (ret)
		return ret;
	if ((observed.ctrl0 & (LYA_BC_SUSPEND_N | LYA_BC_DM_PULL)) ||
	    !(observed.ctrl1 & LYA_BC_MODE) ||
	    (observed.ctrl2 & LYA_BC_BIAS) != LYA_BC_VDAT)
		return -EIO;
	ret = lya_bc12_status(s, vbus, &observed.status);
	if (!ret)
		*snapshot = observed;
	return ret;
}
#endif
