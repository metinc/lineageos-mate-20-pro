/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_MAILBOX_H
#define LYA_TRUSTEDCORE_MAILBOX_H
#include <linux/mutex.h>
#include "lya-trustedcore-bootstrap.h"

#define LYA_TC_MAILBOX_BYTES (4U * 1024U * 1024U)
#define LYA_TC_MAILBOX_PAGES 1024U
#define LYA_TC_MAILBOX_REGISTER_ID 0x17U

/* Original ARM64 TC_NS_Operation, including its zeroed private-pointer tail.
 * No real kernel pointers are put into these reserved wire slots.
 */
struct lya_tc_operation {
	__u32 param_types;
	union { struct { __u32 a, b; } value; struct { __u32 buffer, size; } memref; } params[4];
	__u32 buffer_h_addr[4];
	__u32 alignment;
	__u64 sharemem[4];
	__u64 mb_buffer[4];
};
struct lya_tc_mailbox_descriptor {
	__u8 uuid[17];
	__u8 alignment[7];
	struct lya_tc_operation operation;
	struct lya_tc_command command;
};
enum lya_tc_mailbox_phase {
	LYA_TC_MAILBOX_NEW, LYA_TC_MAILBOX_PREPARED, LYA_TC_MAILBOX_PUBLISHED,
	LYA_TC_MAILBOX_READY, LYA_TC_MAILBOX_POISONED,
};
struct lya_tc_mailbox;
struct lya_tc_mailbox_handle {
	const struct lya_tc_mailbox *owner;
	__u64 cookie;
	__u32 offset, pages;
};
/* Zero-initialized, boot-lifetime, caller-serialized owner, too large for stack.
 * The transport must clean caches before publication and verify the completed
 * registration command before finish(0). These APIs do not send any command.
 * A published pool/descriptor cannot be reclaimed, even after failure.
 */
struct lya_tc_mailbox {
	enum lya_tc_mailbox_phase phase;
	void *memory;
	__u64 physical;
	struct lya_tc_mailbox_descriptor *descriptor;
	__u64 descriptor_phys;
	__u64 sequence;
	__u64 cookies[LYA_TC_MAILBOX_PAGES];
	unsigned short spans[LYA_TC_MAILBOX_PAGES];
	__u8 firmware_owned[LYA_TC_MAILBOX_PAGES];
};
int lya_tc_mailbox_prepare(struct lya_tc_mailbox *, const struct lya_tc_bootstrap *,
		void *, __u64, void *, __u64);
int lya_tc_mailbox_publish(struct lya_tc_mailbox *);
int lya_tc_mailbox_finish(struct lya_tc_mailbox *, int);
bool lya_tc_mailbox_releasable(const struct lya_tc_mailbox *);
int lya_tc_mailbox_alloc(struct lya_tc_mailbox *, unsigned int, struct lya_tc_mailbox_handle *);
int lya_tc_mailbox_address(struct lya_tc_mailbox *, const struct lya_tc_mailbox_handle *, void **, __u64 *);
/* Submit before publishing a command; complete only after a verified terminal
 * reply for that exact command. Pending/agent/retry replies do not complete it.
 */
int lya_tc_mailbox_submit(struct lya_tc_mailbox *, const struct lya_tc_mailbox_handle *);
int lya_tc_mailbox_complete(struct lya_tc_mailbox *, const struct lya_tc_mailbox_handle *);
int lya_tc_mailbox_free(struct lya_tc_mailbox *, const struct lya_tc_mailbox_handle *);
void lya_tc_mailbox_poison(struct lya_tc_mailbox *);

struct lya_tc_mailbox_native {
	struct mutex lock;
	bool initialized;
	struct lya_tc_mailbox pool;
};
int lya_tc_mailbox_native_init(struct lya_tc_mailbox_native *);
int lya_tc_mailbox_native_prepare(struct lya_tc_mailbox_native *, const struct lya_tc_bootstrap *);
int lya_tc_mailbox_native_discard(struct lya_tc_mailbox_native *);
/* After native_prepare, hold owner.lock for every core operation. Caller owns
 * DMA/cache synchronization and transport. No initcall or automatic SMC exists.
 */
_Static_assert(sizeof(struct lya_tc_operation) == 120, "TrustedCore ARM64 operation ABI");
_Static_assert(__builtin_offsetof(struct lya_tc_operation, sharemem) == 56, "TrustedCore operation pointer tail");
_Static_assert(__builtin_offsetof(struct lya_tc_mailbox_descriptor, operation) == 24, "Mailbox descriptor operation");
#endif
