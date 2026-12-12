// SPDX-License-Identifier: GPL-2.0-only
/* Compilable direct-present core. No driver or device invokes it yet. */
#include <linux/module.h>
#include "lya-dss-direct.h"

int lya_dss_direct_execute(const struct lya_direct_io *io,
			   const struct lya_direct_frame *frame)
{
	return lya_direct_present(io, frame);
}
EXPORT_SYMBOL_GPL(lya_dss_direct_execute);
MODULE_LICENSE("GPL");
