// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/jiffies.h>
#include <linux/sched.h>
#include "lya-trustedcore-wait.h"

#define WAIT_TEXT __attribute__((section(".cfc.text")))

WAIT_TEXT int lya_tc_wait_init(struct lya_tc_wait_registry *r)
{
	unsigned int i;

	if (!r)
		return -EINVAL;
	if (r->initialized)
		return -EBUSY;
	spin_lock_init(&r->lock);
	for (i = 0; i < LYA_TC_MAX_COMMANDS; i++) {
		init_waitqueue_head(&r->entry[i].queue);
		atomic_set(&r->entry[i].reasons, 0);
	}
	WRITE_ONCE(r->initialized, true);
	return 0;
}
static WAIT_TEXT int lya_tc_wait_lookup(const struct lya_tc_wait_handle *h)
{
	struct lya_tc_wait_entry *e;

	if (h->index >= LYA_TC_MAX_COMMANDS || !h->generation)
		return -EINVAL;
	e = &h->owner->entry[h->index];
	return e->active && e->generation == h->generation ? 0 : -ESTALE;
}
WAIT_TEXT int lya_tc_wait_attach(struct lya_tc_wait_registry *r, __u32 caller,
		struct lya_tc_wait_handle *handle)
{
	unsigned long flags;
	unsigned int i, free = LYA_TC_MAX_COMMANDS;
	int ret = 0;

	if (!r || !READ_ONCE(r->initialized) || !handle || !caller || caller > 0x7fffffffU)
		return -EINVAL;
	spin_lock_irqsave(&r->lock, flags);
	if (r->poisoned) {
		ret = -EIO;
		goto out;
	}
	if (r->sequence == ~0ULL) {
		ret = -EOVERFLOW;
		goto out;
	}
	for (i = 0; i < LYA_TC_MAX_COMMANDS; i++) {
		if (r->entry[i].active && r->entry[i].caller_id == caller) {
			ret = -EEXIST;
			goto out;
		}
		if (!r->entry[i].active && free == LYA_TC_MAX_COMMANDS)
			free = i;
	}
	if (free == LYA_TC_MAX_COMMANDS) {
		ret = -ENOSPC;
		goto out;
	}
	r->entry[free].caller_id = caller;
	r->entry[free].generation = ++r->sequence;
	atomic_set(&r->entry[free].reasons, 0);
	r->entry[free].active = true;
	*handle = (struct lya_tc_wait_handle) { r, r->sequence, free };
out:
	spin_unlock_irqrestore(&r->lock, flags);
	return ret;
}
WAIT_TEXT int lya_tc_wait_detach(const struct lya_tc_wait_handle *h)
{
	struct lya_tc_wait_registry *r;
	unsigned long flags;
	int ret;

	if (!h || !h->owner || !READ_ONCE(h->owner->initialized))
		return -EINVAL;
	r = h->owner;
	spin_lock_irqsave(&r->lock, flags);
	ret = lya_tc_wait_lookup(h);
	if (r->poisoned)
		ret = -EIO;
	if (!ret && r->entry[h->index].waiting)
		ret = -EBUSY;
	if (!ret) {
		r->entry[h->index].active = false;
		r->entry[h->index].caller_id = 0;
		atomic_set(&r->entry[h->index].reasons, 0);
	}
	spin_unlock_irqrestore(&r->lock, flags);
	return ret;
}
WAIT_TEXT int lya_tc_wait(const struct lya_tc_wait_handle *h, unsigned int timeout_ms)
{
	struct lya_tc_wait_registry *r;
	struct lya_tc_wait_entry *e;
	unsigned long flags;
	int ret, reasons = 0;
	long waited;

	if (!h || !h->owner || !READ_ONCE(h->owner->initialized) || timeout_ms > 60000)
		return -EINVAL;
	r = h->owner;
	spin_lock_irqsave(&r->lock, flags);
	ret = lya_tc_wait_lookup(h);
	if (r->poisoned)
		ret = -EIO;
	if (!ret && r->entry[h->index].waiting)
		ret = -EBUSY;
	if (ret) {
		spin_unlock_irqrestore(&r->lock, flags);
		return ret;
	}
	e = &r->entry[h->index];
	e->waiting = true;
	spin_unlock_irqrestore(&r->lock, flags);
	waited = wait_event_interruptible_timeout(e->queue,
		(reasons = atomic_xchg(&e->reasons, 0)) != 0 || READ_ONCE(r->poisoned),
		timeout_ms ? msecs_to_jiffies(timeout_ms) : MAX_SCHEDULE_TIMEOUT);
	spin_lock_irqsave(&r->lock, flags);
	e->waiting = false;
	if (r->poisoned)
		ret = -EIO;
	else if (waited < 0)
		ret = waited;
	else if (!waited)
		ret = -ETIMEDOUT;
	else if (reasons & LYA_TC_WAIT_SHADOW_EXIT)
		ret = -ESHUTDOWN;
	else
		ret = 0;
	spin_unlock_irqrestore(&r->lock, flags);
	return ret;
}
WAIT_TEXT int lya_tc_wait_wake(struct lya_tc_wait_registry *r, __u32 caller,
		enum lya_tc_wait_reason reason)
{
	unsigned long flags;
	unsigned int i;
	int ret = -ENOENT;

	if (!r || !READ_ONCE(r->initialized) || caller > 0x7fffffffU ||
	    (reason != LYA_TC_WAIT_WAKE && reason != LYA_TC_WAIT_SHADOW_EXIT))
		return -EINVAL;
	spin_lock_irqsave(&r->lock, flags);
	if (r->poisoned) {
		ret = -EIO;
		goto out;
	}
	if (!caller) {
		ret = 0;
		goto out;
	}
	for (i = 0; i < LYA_TC_MAX_COMMANDS; i++) {
		if (!r->entry[i].active || r->entry[i].caller_id != caller)
			continue;
		atomic_or(reason, &r->entry[i].reasons);
		wake_up_all(&r->entry[i].queue);
		ret = 0;
		break;
	}
out:
	spin_unlock_irqrestore(&r->lock, flags);
	return ret;
}
WAIT_TEXT int lya_tc_wait_broadcast(struct lya_tc_wait_registry *r)
{
	unsigned long flags;
	unsigned int i;
	int ret = 0;

	if (!r || !READ_ONCE(r->initialized))
		return -EINVAL;
	spin_lock_irqsave(&r->lock, flags);
	if (r->poisoned)
		ret = -EIO;
	else for (i = 0; i < LYA_TC_MAX_COMMANDS; i++) {
		if (!r->entry[i].active)
			continue;
		atomic_or(LYA_TC_WAIT_WAKE, &r->entry[i].reasons);
		wake_up_all(&r->entry[i].queue);
	}
	spin_unlock_irqrestore(&r->lock, flags);
	return ret;
}
WAIT_TEXT void lya_tc_wait_poison(struct lya_tc_wait_registry *r)
{
	unsigned long flags;
	unsigned int i;

	if (!r || !READ_ONCE(r->initialized))
		return;
	spin_lock_irqsave(&r->lock, flags);
	WRITE_ONCE(r->poisoned, true);
	for (i = 0; i < LYA_TC_MAX_COMMANDS; i++)
		if (r->entry[i].active)
			wake_up_all(&r->entry[i].queue);
	spin_unlock_irqrestore(&r->lock, flags);
}
