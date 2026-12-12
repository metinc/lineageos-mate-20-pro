/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_NOTIFY_H
#define LYA_TRUSTEDCORE_NOTIFY_H
#include "lya-trustedcore-mailbox.h"

#define LYA_TC_NOTIFY_FILLED 0x80000000U
#define LYA_TC_NOTIFY_COUNT 72U
enum lya_tc_notify_type {
	LYA_TC_NOTIFY_TIMER = 1, LYA_TC_NOTIFY_RTC, LYA_TC_NOTIFY_WAKEUP,
	LYA_TC_NOTIFY_SHADOW, LYA_TC_NOTIFY_FIQ, LYA_TC_NOTIFY_SHADOW_EXIT,
};
struct lya_tc_notify_timer {
	__u32 dev_file_id;
	__u8 uuid[16];
	__u32 session_id;
	__u32 type, timer_id, timer_class, reserved;
	__u32 expire_time;
};
union lya_tc_notify_context {
	struct lya_tc_notify_timer timer;
	struct { __u32 caller_id; } wakeup;
	struct { __u64 target_tcb; } shadow;
	struct { __u32 send_s, recv_s, send_w, recv_w, missed; } stats;
	__u8 bytes[48];
};
struct lya_tc_notify_entry {
	__u32 control;
	__u32 alignment;
	union lya_tc_notify_context context;
};
struct lya_tc_notify_page {
	struct lya_tc_notify_entry entry[LYA_TC_NOTIFY_COUNT];
	struct lya_tc_notify_entry meta;
};
enum lya_tc_notify_phase {
	LYA_TC_NOTIFY_NEW, LYA_TC_NOTIFY_PREPARED, LYA_TC_NOTIFY_PUBLISHED,
	LYA_TC_NOTIFY_ACTIVE, LYA_TC_NOTIFY_POISONED,
};
/* Zero-initialized, caller-serialized boot-lifetime state. The actual transport
 * owns registration, cache attributes and IRQ routing. No firmware call or
 * IRQ handler is installed here. Published page and descriptor remain pinned.
 */
struct lya_tc_notify {
	enum lya_tc_notify_phase phase;
	struct lya_tc_notify_page *page;
	__u64 physical;
	struct lya_tc_mailbox_descriptor *descriptor;
	struct lya_tc_notify_entry pending;
	bool pending_valid;
	__u32 missed;
};
int lya_tc_notify_prepare(struct lya_tc_notify *, void *, __u64, void *, __u64);
int lya_tc_notify_publish(struct lya_tc_notify *);
int lya_tc_notify_activate(struct lya_tc_notify *, int status);
bool lya_tc_notify_releasable(const struct lya_tc_notify *);
/* type=0 scans general slots; TIMER/RTC read their fixed slots. An entry is
 * copied and its shared filled bit released before returning. The private copy
 * remains until handled() succeeds. A failed handler must poison and retain it.
 */
int lya_tc_notify_take(struct lya_tc_notify *, unsigned int type);
int lya_tc_notify_handled(struct lya_tc_notify *);
int lya_tc_notify_take_missed(struct lya_tc_notify *);
int lya_tc_notify_handled_missed(struct lya_tc_notify *, __u32 mask);
void lya_tc_notify_poison(struct lya_tc_notify *);

_Static_assert(sizeof(struct lya_tc_notify_entry) == 56, "TrustedCore notification entry");
_Static_assert(__builtin_offsetof(struct lya_tc_notify_entry, context) == 8, "Notification context");
_Static_assert(sizeof(struct lya_tc_notify_page) == 4088, "TrustedCore notification page content");
#endif
