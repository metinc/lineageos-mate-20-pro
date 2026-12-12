/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_BOOTSTRAP_H
#define LYA_TRUSTEDCORE_BOOTSTRAP_H

#include <linux/types.h>
#include "lya-trustedcore-abi.h"

#define LYA_TC_CFC_INFO_MAGIC 0xcfc00cfc00cfccfcULL
#define LYA_TC_CFC_ENABLED 0xcfc0cfc1U
#define LYA_TC_CFC_DISABLED 0xcfc0cfc2U
#define LYA_TC_CFC_CODE_BYTES 0x80000U
#define LYA_TC_CFC_RULE_BYTES 784U

struct lya_tc_root_crypto {
	__u8 key[32];
	__u8 iv[16];
};

struct lya_tc_cfc_registration {
	__u64 magic;
	__u64 address;
	__u64 size;
	__u64 cfc_area_start;
	__u64 cfc_area_stop;
} __attribute__((packed));

struct lya_tc_bootstrap_regions {
	__u64 rules_phys;
	__u64 rules_bytes;
	__u64 code_phys;
	__u64 code_bytes;
};

enum lya_tc_bootstrap_phase {
	LYA_TC_BOOT_NEW,
	LYA_TC_BOOT_PREPARED,
	LYA_TC_BOOT_PUBLISHED,
	LYA_TC_BOOT_READY,
	LYA_TC_BOOT_POISONED,
};

/* Kernel-private, zero-initialized, serialized boot-lifetime state. No user
 * access or logging of root/queue contents is allowed. The caller owns one
 * zeroed page and must retain it after publication, including on failure.
 */
struct lya_tc_bootstrap {
	enum lya_tc_bootstrap_phase phase;
	struct lya_tc_queue *queue;
	__u64 queue_phys;
	struct lya_tc_root_crypto root;
	bool cfc_enabled;
};

int lya_tc_bootstrap_prepare(struct lya_tc_bootstrap *state, void *page,
		__u64 page_phys, unsigned int bytes,
		const struct lya_tc_bootstrap_regions *regions);
/* Called by the future CPU0 transport only AFTER cache synchronization and
 * immediately BEFORE publishing the page. This function makes no SMC call.
 */
int lya_tc_bootstrap_publish(struct lya_tc_bootstrap *state, unsigned int cpu);
/* Called only after a completed registration and response synchronization.
 * The measured device requires an explicit CFC-enabled firmware answer.
 * CRC is the original wire check, not a replacement for firmware trust or
 * the later authenticated session/token exchange. Inputs/outputs are wiped
 * on every consumed response; private root is retained only on success.
 */
int lya_tc_bootstrap_consume(struct lya_tc_bootstrap *state);
bool lya_tc_bootstrap_page_releasable(const struct lya_tc_bootstrap *state);

_Static_assert(sizeof(struct lya_tc_root_crypto) == 48, "TrustedCore root crypto ABI");
_Static_assert(sizeof(struct lya_tc_cfc_registration) == 40, "TrustedCore CFC registration ABI");

#endif
