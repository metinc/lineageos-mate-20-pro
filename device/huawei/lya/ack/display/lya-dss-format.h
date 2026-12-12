/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_FORMAT_H
#define LYA_DSS_FORMAT_H
#include <linux/errno.h>
#include <linux/types.h>
#include <drm/drm_fourcc.h>

/* Huawei Kirin980 V501 RDMA format bits [7:3] and DFC format byte.
 * This computes a candidate only: latch ordering, alpha blend state and
 * retained boot DFC settings still require device verification.
 */
static inline int lya_dss_format_registers(u32 fourcc, u32 rdma_old, u32 dfc_old,
					   u32 *rdma_new, u32 *dfc_new)
{
	u32 dma_fmt, dfc_fmt, swap;

	if (!rdma_new || !dfc_new)
		return -EINVAL;
	switch (fourcc) {
	case DRM_FORMAT_ARGB8888:
		dma_fmt = 5; dfc_fmt = 6; swap = 1; break;
	case DRM_FORMAT_XRGB8888:
		dma_fmt = 6; dfc_fmt = 5; swap = 1; break;
	case DRM_FORMAT_ABGR8888:
		dma_fmt = 5; dfc_fmt = 13; swap = 0; break;
	case DRM_FORMAT_XBGR8888:
		dma_fmt = 6; dfc_fmt = 12; swap = 0; break;
	default:
		return -EINVAL;
	}
	*rdma_new = (rdma_old & ~(0x1fU << 3)) | (dma_fmt << 3);
	*dfc_new = (dfc_old & ~0xffU) | (dfc_fmt << 1) | (swap << 7);
	return 0;
}
#endif
