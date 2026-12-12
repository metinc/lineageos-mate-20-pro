// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include "lya-trustedcore-notify-worker.h"

#define WORKER_TEXT __attribute__((section(".cfc.text")))

static WORKER_TEXT int lya_tc_notify_worker_fault(struct lya_tc_notify_worker *w, int error)
{
	if (!w->faulted) {
		WRITE_ONCE(w->faulted, true);
		lya_tc_notify_poison(w->notify);
		lya_tc_wait_poison(w->waiters);
		w->io.fault(w->io.context, error);
	}
	return error;
}
WORKER_TEXT int lya_tc_notify_worker_init(struct lya_tc_notify_worker *w,
		struct lya_tc_notify *n, struct lya_tc_wait_registry *waiters,
		const struct lya_tc_notify_worker_io *io)
{
	if (!w || !n || !n->page || !waiters || !waiters->initialized || !io ||
	    !io->sync || !io->timer || !io->queue_shadow || !io->fault)
		return -EINVAL;
	if (w->notify)
		return -EBUSY;
	if ((n->phase != LYA_TC_NOTIFY_PREPARED && n->phase != LYA_TC_NOTIFY_ACTIVE) || waiters->poisoned)
		return -EACCES;
	w->notify = n;
	w->waiters = waiters;
	w->io = *io;
	return 0;
}
static WORKER_TEXT int lya_tc_notify_route(struct lya_tc_notify_worker *w)
{
	const struct lya_tc_notify_entry *entry = &w->notify->pending;
	unsigned int type = entry->control & ~LYA_TC_NOTIFY_FILLED;
	int ret;

	switch (type) {
	case LYA_TC_NOTIFY_TIMER:
	case LYA_TC_NOTIFY_RTC:
		return w->io.timer(w->io.context, &entry->context.timer, type == LYA_TC_NOTIFY_RTC);
	case LYA_TC_NOTIFY_WAKEUP:
	case LYA_TC_NOTIFY_SHADOW_EXIT:
		ret = lya_tc_wait_wake(w->waiters, entry->context.wakeup.caller_id,
			type == LYA_TC_NOTIFY_WAKEUP ? LYA_TC_WAIT_WAKE : LYA_TC_WAIT_SHADOW_EXIT);
		/* Late/duplicate notifications after a completed caller are benign,
		 * as in the original callback which ignored an unknown caller.
		 */
		return ret == -ENOENT ? 0 : ret;
	case LYA_TC_NOTIFY_SHADOW:
	case LYA_TC_NOTIFY_FIQ:
		return w->io.queue_shadow(w->io.context, entry->context.shadow.target_tcb,
					type == LYA_TC_NOTIFY_FIQ, false);
	default:
		return -EPROTO;
	}
}
static WORKER_TEXT int lya_tc_notify_process(struct lya_tc_notify_worker *w, unsigned int type, bool *empty)
{
	int ret = w->io.sync(w->io.context, false);

	*empty = false;
	if (ret)
		return ret;
	ret = lya_tc_notify_take(w->notify, type);
	if (ret) {
		*empty = ret == -EAGAIN;
		return ret;
	}
	/* Make the shared Filled-bit acknowledgement visible before handling a
	 * potentially longer callback. A private event remains owned meanwhile.
	 */
	ret = w->io.sync(w->io.context, true);
	if (!ret)
		ret = lya_tc_notify_route(w);
	if (!ret)
		ret = lya_tc_notify_handled(w->notify);
	return ret;
}
WORKER_TEXT int lya_tc_notify_drain(struct lya_tc_notify_worker *w, unsigned int budget)
{
	unsigned int type, count;
	bool empty;
	const __u32 wake = 1U << LYA_TC_NOTIFY_WAKEUP, fiq = 1U << LYA_TC_NOTIFY_FIQ;
	int ret;

	if (!w || !w->notify || !budget || budget > 4096)
		return -EINVAL;
	if (w->faulted)
		return -EIO;
	if (w->notify->phase != LYA_TC_NOTIFY_ACTIVE)
		return lya_tc_notify_worker_fault(w, -EIO);
	for (type = LYA_TC_NOTIFY_TIMER; type <= LYA_TC_NOTIFY_RTC; type++) {
		ret = lya_tc_notify_process(w, type, &empty);
		if (ret && !empty)
			return lya_tc_notify_worker_fault(w, ret);
	}
	for (count = 0; count < budget; count++) {
		ret = lya_tc_notify_process(w, 0, &empty);
		if (empty)
			break;
		if (ret)
			return lya_tc_notify_worker_fault(w, ret);
	}
	ret = w->io.sync(w->io.context, false);
	if (ret)
		return lya_tc_notify_worker_fault(w, ret);
	ret = lya_tc_notify_take_missed(w->notify);
	if (ret && ret != -EAGAIN)
		return lya_tc_notify_worker_fault(w, ret);
	if (!ret) {
		ret = w->io.sync(w->io.context, true);
		if (ret)
			return lya_tc_notify_worker_fault(w, ret);
		if (w->notify->missed & wake) {
			ret = lya_tc_wait_broadcast(w->waiters);
			if (!ret)
				ret = lya_tc_notify_handled_missed(w->notify, wake);
			if (ret)
				return lya_tc_notify_worker_fault(w, ret);
		}
		if (w->notify->missed & fiq) {
			ret = w->io.queue_shadow(w->io.context, 0, true, true);
			if (!ret)
				ret = lya_tc_notify_handled_missed(w->notify, fiq);
			if (ret)
				return lya_tc_notify_worker_fault(w, ret);
		}
		if (w->notify->missed)
			return lya_tc_notify_worker_fault(w, -EPROTO);
	}
	return count == budget ? -EAGAIN : 0;
}
