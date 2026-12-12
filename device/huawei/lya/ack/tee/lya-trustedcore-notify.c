// SPDX-License-Identifier: GPL-2.0-only
#include <linux/atomic.h>
#include <linux/errno.h>
#include <linux/string.h>
#include <asm/barrier.h>
#include "lya-trustedcore-notify.h"

#define NOTIFY_TEXT __attribute__((section(".cfc.text")))

NOTIFY_TEXT int lya_tc_notify_prepare(struct lya_tc_notify *n, void *page, __u64 physical,
		void *descriptor, __u64 descriptor_phys)
{
	__u64 va = (unsigned long)page, da = (unsigned long)descriptor;
	struct lya_tc_mailbox_descriptor *d = descriptor;

	if (!n || !va || !da || va % 4096 || da % 4096 || !physical || !descriptor_phys ||
	    physical % 4096 || descriptor_phys % 4096 || physical == descriptor_phys || va == da ||
	    va > ~0ULL - 4096 || da > ~0ULL - 4096 ||
	    physical > ~0ULL - 4096 || descriptor_phys > ~0ULL - 4096)
		return -EINVAL;
	if (n->phase != LYA_TC_NOTIFY_NEW || n->page || n->descriptor)
		return -EBUSY;
	memset(page, 0, 4096);
	memset(descriptor, 0, 4096);
	d->uuid[0] = 1;
	d->operation.param_types = 0x11;
	d->operation.params[0].value.a = physical;
	d->operation.params[0].value.b = physical >> 32;
	d->operation.params[1].value.a = 4096;
	d->command.uuid_phys = descriptor_phys;
	d->command.uuid_h_phys = descriptor_phys >> 32;
	d->command.cmd_id = 8;
	d->command.operation_phys = descriptor_phys + __builtin_offsetof(struct lya_tc_mailbox_descriptor, operation);
	d->command.operation_h_phys = (descriptor_phys + __builtin_offsetof(struct lya_tc_mailbox_descriptor, operation)) >> 32;
	n->page = page;
	n->physical = physical;
	n->descriptor = descriptor;
	n->phase = LYA_TC_NOTIFY_PREPARED;
	return 0;
}
NOTIFY_TEXT int lya_tc_notify_publish(struct lya_tc_notify *n)
{
	if (!n || n->phase != LYA_TC_NOTIFY_PREPARED)
		return -EINVAL;
	n->phase = LYA_TC_NOTIFY_PUBLISHED;
	return 0;
}
NOTIFY_TEXT int lya_tc_notify_activate(struct lya_tc_notify *n, int status)
{
	if (!n || n->phase != LYA_TC_NOTIFY_PUBLISHED)
		return -EINVAL;
	n->phase = status ? LYA_TC_NOTIFY_POISONED : LYA_TC_NOTIFY_ACTIVE;
	return status;
}
NOTIFY_TEXT bool lya_tc_notify_releasable(const struct lya_tc_notify *n)
{
	return n && (n->phase == LYA_TC_NOTIFY_NEW || n->phase == LYA_TC_NOTIFY_PREPARED);
}
NOTIFY_TEXT void lya_tc_notify_poison(struct lya_tc_notify *n)
{
	if (n && n->phase >= LYA_TC_NOTIFY_PUBLISHED)
		n->phase = LYA_TC_NOTIFY_POISONED;
}
NOTIFY_TEXT int lya_tc_notify_take(struct lya_tc_notify *n, unsigned int fixed)
{
	unsigned int i, limit, type;
	__u32 control;
	struct lya_tc_notify_entry *entry;

	if (!n || !n->page || (fixed && fixed != LYA_TC_NOTIFY_TIMER && fixed != LYA_TC_NOTIFY_RTC))
		return -EINVAL;
	if (n->phase != LYA_TC_NOTIFY_ACTIVE)
		return -EIO;
	if (n->pending_valid || n->missed)
		return -EBUSY;
	i = fixed ? fixed - 1 : 2;
	limit = fixed ? fixed : LYA_TC_NOTIFY_COUNT;
	for (; i < limit; i++) {
		entry = &n->page->entry[i];
		control = READ_ONCE(entry->control);
		smp_mb();
		if (!(control & LYA_TC_NOTIFY_FILLED))
			continue;
		type = control & ~LYA_TC_NOTIFY_FILLED;
		if ((fixed && type != fixed) || (!fixed &&
		    (type < LYA_TC_NOTIFY_WAKEUP || type > LYA_TC_NOTIFY_SHADOW_EXIT))) {
			lya_tc_notify_poison(n);
			return -EPROTO;
		}
		memcpy(&n->pending, entry, sizeof(n->pending));
		/* Firmware owns only unfilled slots. Refuse a changed control word
		 * observed during the copy; payload integrity still depends on the
		 * firmware obeying this shared-slot ownership protocol.
		 */
		if (n->pending.control != control || READ_ONCE(entry->control) != control) {
			n->pending_valid = true;
			lya_tc_notify_poison(n);
			return -EPROTO;
		}
		if (!fixed) {
			if (type == LYA_TC_NOTIFY_WAKEUP)
				WRITE_ONCE(n->page->meta.context.stats.recv_w,
					   READ_ONCE(n->page->meta.context.stats.recv_w) + 1);
			else
				WRITE_ONCE(n->page->meta.context.stats.recv_s,
					   READ_ONCE(n->page->meta.context.stats.recv_s) + 1);
		}
		smp_mb();
		WRITE_ONCE(entry->control, control & ~LYA_TC_NOTIFY_FILLED);
		n->pending_valid = true;
		return 0;
	}
	return -EAGAIN;
}
NOTIFY_TEXT int lya_tc_notify_handled(struct lya_tc_notify *n)
{
	if (!n || n->phase != LYA_TC_NOTIFY_ACTIVE || !n->pending_valid)
		return -EINVAL;
	memzero_explicit(&n->pending, sizeof(n->pending));
	n->pending_valid = false;
	return 0;
}
NOTIFY_TEXT int lya_tc_notify_take_missed(struct lya_tc_notify *n)
{
	if (!n || !n->page)
		return -EINVAL;
	if (n->phase != LYA_TC_NOTIFY_ACTIVE)
		return -EIO;
	if (n->pending_valid || n->missed)
		return -EBUSY;
	smp_mb();
	n->missed = xchg(&n->page->meta.context.stats.missed, 0);
	return n->missed ? 0 : -EAGAIN;
}
NOTIFY_TEXT int lya_tc_notify_handled_missed(struct lya_tc_notify *n, __u32 mask)
{
	const __u32 supported = (1U << LYA_TC_NOTIFY_WAKEUP) | (1U << LYA_TC_NOTIFY_FIQ);

	if (!n || n->phase != LYA_TC_NOTIFY_ACTIVE || !mask || (mask & ~supported) || (mask & ~n->missed))
		return -EINVAL;
	n->missed &= ~mask;
	return 0;
}
