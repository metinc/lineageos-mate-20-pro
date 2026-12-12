// SPDX-License-Identifier: GPL-2.0-only
/* Cold-boot lifecycle: Huawei always starts HCE, unlike ACK's broken-HCE path. */
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/lockdep.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>
#include "lya-ufs-host-ack.h"

static int host_validate(struct lya_ufs_host_ack *host)
{
	struct ufs_hba *hba;
	struct lya_ufs_soc_ack *soc;
	unsigned int required = UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL | UFSHCD_QUIRK_VOPS_ERRORS_FATAL;

	if (!host || !host->hba || !host->soc)
		return -EINVAL;
	hba = host->hba;
	soc = host->soc;
	if (!hba->host || !hba->dev || IS_ERR_OR_NULL(hba->mmio_base) ||
	    IS_ERR_OR_NULL(soc->sys) || IS_ERR_OR_NULL(soc->pmic) || IS_ERR_OR_NULL(soc->vcc) ||
	    IS_ERR_OR_NULL(soc->subsystem_clock) || !soc->lifecycle_lock ||
	    !mutex_is_locked(soc->lifecycle_lock))
		return -EINVAL;
	lockdep_assert_held(soc->lifecycle_lock);
	if ((hba->quirks & required) != required ||
	    (hba->quirks & (UFSHCD_QUIRK_BROKEN_UIC_CMD | UFSHCI_QUIRK_BROKEN_HCE)))
		return -EOPNOTSUPP;
	if (host->phase == LYA_UFS_HOST_FAILED || soc->faulted)
		return -EUCLEAN;
	if (!ufshcd_is_link_off(hba) || READ_ONCE(hba->active_uic_cmd) ||
	    READ_ONCE(hba->outstanding_reqs) || READ_ONCE(hba->outstanding_tasks))
		return -EBUSY;
	might_sleep();
	return lya_ufs_subsystem_clock_health(soc->subsystem_clock);
}

static int host_fail(struct lya_ufs_host_ack *host, int ret, const char *stage)
{
	host->phase = LYA_UFS_HOST_FAILED;
	host->soc->faulted = true;
	dev_err(host->hba->dev, "LYA UFS %s failed: %d; resources retained, recovery required\n",
		stage, ret);
	return ret;
}

static int lists_idle(struct ufs_hba *hba)
{
	/* Read-only state registers, never list-clear or interrupt-status writes. */
	if ((ufshcd_readl(hba, REG_UTP_TRANSFER_REQ_LIST_RUN_STOP) & 1) ||
	    (ufshcd_readl(hba, REG_UTP_TASK_REQ_LIST_RUN_STOP) & 1) ||
	    ufshcd_readl(hba, REG_UTP_TRANSFER_REQ_DOOR_BELL) ||
	    ufshcd_readl(hba, REG_UTP_TASK_REQ_DOOR_BELL))
		return -EBUSY;
	return 0;
}

int lya_ufs_host_ack_init(struct lya_ufs_host_ack *host)
{
	int ret = host_validate(host);

	if (ret)
		return ret;
	if (host->phase != LYA_UFS_HOST_COLD || host->soc->subsystem_clock_held)
		return -EALREADY;
	/* The owner must stop an inherited HCI before invoking this function.
	 * No UFS gate pulse or SYSCTRL write precedes the idle checks.
	 */
	if (ufshcd_readl(host->hba, REG_CONTROLLER_ENABLE) & CONTROLLER_ENABLE)
		return -EBUSY;
	ret = lists_idle(host->hba);
	if (ret)
		return ret;
	ret = lya_ufs_soc_ack_init(host->soc);
	if (ret)
		return host_fail(host, ret, "SoC init");
	host->phase = LYA_UFS_HOST_SOC_READY;
	dev_info(host->hba->dev, "LYA UFS SoC ready; normal HCE start next\n");
	return 0;
}

int lya_ufs_host_ack_hce_notify(struct lya_ufs_host_ack *host,
			       enum ufs_notify_change_status status)
{
	int ret;

	if (status != PRE_CHANGE && status != POST_CHANGE)
		return -EINVAL;
	ret = host_validate(host);
	if (ret) {
		if (host && host->hba && host->hba->dev && host->soc &&
		    host->soc->lifecycle_lock && mutex_is_locked(host->soc->lifecycle_lock) &&
		    host->phase != LYA_UFS_HOST_COLD)
			return host_fail(host, ret, "HCE validation");
		return ret;
	}
	if (!host->soc->subsystem_clock_held)
		return host_fail(host, -EUCLEAN, "HCE without clock lease");
	if ((status == PRE_CHANGE && host->phase != LYA_UFS_HOST_SOC_READY) ||
	    (status == POST_CHANGE && host->phase != LYA_UFS_HOST_HCE_PRE))
		return host_fail(host, -EPROTO, "HCE ordering");
	ret = lists_idle(host->hba);
	if (ret)
		return host_fail(host, ret, "HCE DMA state");
	if (status == PRE_CHANGE) {
		/* Source pre-HCE callback is a no-op. Do not repeat SoC reset here. */
		host->phase = LYA_UFS_HOST_HCE_PRE;
		return 0;
	}
	if (!(ufshcd_readl(host->hba, REG_CONTROLLER_STATUS) & UIC_COMMAND_READY))
		return host_fail(host, -EIO, "HCE UIC readiness");
	host->phase = LYA_UFS_HOST_HCE_READY;
	dev_info(host->hba->dev, "LYA UFS HCE ready; M-PHY pre-link next\n");
	return 0;
}
