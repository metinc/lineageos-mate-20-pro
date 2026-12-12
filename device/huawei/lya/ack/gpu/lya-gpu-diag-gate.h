/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_GPU_DIAG_GATE_H
#define LYA_GPU_DIAG_GATE_H
struct device;
/* Only nodes with the explicit diagnostic property are gated. */
bool lya_gpu_diag_probe_allowed(struct device *dev);
#endif
