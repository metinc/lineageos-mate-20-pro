/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LINUX_LYA_NVME_H
#define _LINUX_LYA_NVME_H

#include <linux/types.h>

struct lya_nvme_battery {
	u32 cycles_hundredths;
	s32 v_gain, v_offset, c_gain, c_offset;
	u32 learned_full_uah;
};

int lya_nvme_read(unsigned int number, const char *name, void *data, size_t size);
int lya_nvme_read_battery(struct lya_nvme_battery *battery);

#endif
