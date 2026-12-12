/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_FINGERPRINT_HBM_H
#define LYA_FINGERPRINT_HBM_H

#include <linux/kconfig.h>
#include <linux/types.h>

#if IS_ENABLED(CONFIG_HUAWEI_LYA_FINGERPRINT)
void lya_fingerprint_hbm_arm(void);
void lya_fingerprint_hbm_cancel(void);
void lya_fingerprint_hbm_te(u64 timestamp_ns);
bool lya_fingerprint_hbm_illuminated(void);
#else
static inline void lya_fingerprint_hbm_arm(void) {}
static inline void lya_fingerprint_hbm_cancel(void) {}
static inline void lya_fingerprint_hbm_te(u64 timestamp_ns) {}
static inline bool lya_fingerprint_hbm_illuminated(void) { return false; }
#endif

#endif
