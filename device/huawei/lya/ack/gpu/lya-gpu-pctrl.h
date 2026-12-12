/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_GPU_PCTRL_H
#define LYA_GPU_PCTRL_H
#include <linux/types.h>
struct device;
struct lya_hwlocks;
struct regulator;
struct lya_hwlocks *devm_lya_gpu_pctrl_get(struct device *consumer);
int lya_gpu_pctrl_set(struct lya_hwlocks *pctrl, bool enable);
bool lya_gpu_runtime_idle_ready(struct regulator *supply);
#endif
