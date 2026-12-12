// SPDX-License-Identifier: GPL-2.0-only
#include <linux/atomic.h>
#include <linux/errno.h>
#include <linux/preempt.h>
#include <linux/string.h>
#include <asm/barrier.h>
#include <asm/processor.h>
#include "lya-trustedcore-ring.h"

#define RING_TEXT __attribute__((section(".cfc.text")))

static RING_TEXT u32 *lya_tc_ring_word(struct lya_tc_ring *r)
{
	/* Queue is page-aligned; this member is at aligned wire offset24,
	 * despite the surrounding packed struct. No packed-member address cast.
	 */
	return (u32 *)((unsigned char *)r->queue + __builtin_offsetof(struct lya_tc_queue, smc_lock));
}

static RING_TEXT int lya_tc_ring_wire_lock(void *context, u32 *word)
{
	struct lya_tc_ring *r = context;
	unsigned int remaining = r->lock_budget;

	preempt_disable();
	while (remaining--) {
		if (cmpxchg_acquire(word, 0, 1) == 0)
			return 0;
		cpu_relax();
	}
	preempt_enable();
	return -ETIMEDOUT;
}

static RING_TEXT int lya_tc_ring_wire_unlock(void *context, u32 *word)
{
	u32 old;

	(void)context;
	old = cmpxchg_release(word, 1, 0);
	preempt_enable();
	return old == 1 ? 0 : -EIO;
}

static RING_TEXT void lya_tc_ring_wire_barrier(void *context)
{
	(void)context;
	isb();
	wmb();
}

static RING_TEXT int lya_tc_ring_valid(struct lya_tc_ring *r)
{
	if (!r || !r->queue || !r->io.lock || !r->io.unlock || !r->io.sync_wire)
		return -EINVAL;
	return READ_ONCE(r->poisoned) ? -EIO : 0;
}

static RING_TEXT int lya_tc_ring_lock(struct lya_tc_ring *r)
{
	int ret = r->io.lock(r->io.context, lya_tc_ring_word(r));

	if (ret)
		WRITE_ONCE(r->poisoned, true);
	else if (READ_ONCE(r->poisoned)) {
		/* A concurrent caller may have observed an uncertain transition. */
		r->io.unlock(r->io.context, lya_tc_ring_word(r));
		ret = -EIO;
	}
	return ret;
}

static RING_TEXT int lya_tc_ring_unlock(struct lya_tc_ring *r)
{
	int ret = r->io.unlock(r->io.context, lya_tc_ring_word(r));

	if (ret)
		WRITE_ONCE(r->poisoned, true);
	return ret;
}

RING_TEXT int lya_tc_ring_init(struct lya_tc_ring *r, const struct lya_tc_bootstrap *b,
		    const struct lya_tc_ring_auth *auth, unsigned int budget)
{
	if (!r || !b || !auth || !auth->timestamp || !auth->checksum ||
	    !budget || budget > 1000000 || !b->queue || ((unsigned long)b->queue & 4095))
		return -EINVAL;
	if (r->queue || READ_ONCE(r->poisoned))
		return -EBUSY;
	if (b->phase != LYA_TC_BOOT_READY || !b->cfc_enabled)
		return -EACCES;
	r->auth = *auth;
	r->lock_budget = budget;
	r->io = (struct lya_tc_ring_io){r, lya_tc_ring_wire_lock, lya_tc_ring_wire_unlock, lya_tc_ring_wire_barrier};
	r->queue = b->queue;
	return 0;
}

static RING_TEXT bool lya_tc_ring_reserved(struct lya_tc_ring *r, unsigned int i)
{
	u64 mask = 1ULL << i;

	return (r->queue->in_bitmap & mask) && (r->queue->doing_bitmap & mask) &&
		!(r->queue->out_bitmap & mask);
}

static RING_TEXT int lya_tc_ring_uncertain(struct lya_tc_ring *r)
{
	WRITE_ONCE(r->poisoned, true);
	lya_tc_ring_unlock(r);
	return -EPROTO;
}

/* Only for a not-yet-published slot whose authentication failed. The
 * firmware must still be excluded by doing_bitmap. Never reclaim an active
 * or unexpectedly changed slot. Bootstrap ownership retains the whole page.
 */
static RING_TEXT int lya_tc_ring_discard_reserved(struct lya_tc_ring *r, unsigned int i)
{
	int ret = lya_tc_ring_lock(r);

	if (ret)
		return ret;
	if (!lya_tc_ring_reserved(r, i))
		return lya_tc_ring_uncertain(r);
	r->queue->in_bitmap &= ~(1ULL << i);
	r->queue->doing_bitmap &= ~(1ULL << i);
	return lya_tc_ring_unlock(r);
}

static RING_TEXT int lya_tc_ring_authenticate_and_publish(struct lya_tc_ring *r, unsigned int i, bool fresh)
{
	int ret;

	/* These callbacks can take session mutexes, so NEVER hold the shared
	 * lock/preemption guard here. The two bitmap bits reserve this slot.
	 */
	if (r->auth.timestamp(r->auth.context, &r->queue->in[i]) ||
	    r->auth.checksum(r->auth.context, &r->queue->in[i])) {
		if (fresh) {
			ret = lya_tc_ring_discard_reserved(r, i);
			if (ret)
				return ret;
		}
		/* Reuse failure preserves the existing reservation, as Huawei does. */
		return -EKEYREJECTED;
	}
	ret = lya_tc_ring_lock(r);
	if (ret)
		return ret;
	if (!lya_tc_ring_reserved(r, i))
		return lya_tc_ring_uncertain(r);
	r->io.sync_wire(r->io.context);
	r->queue->doing_bitmap &= ~(1ULL << i);
	return lya_tc_ring_unlock(r);
}

RING_TEXT int lya_tc_ring_enqueue(struct lya_tc_ring *r, const struct lya_tc_command *cmd)
{
	unsigned int i;
	int ret = lya_tc_ring_valid(r);

	if (ret)
		return ret;
	if (!cmd || !r->auth.timestamp || !r->auth.checksum)
		return -EINVAL;
	ret = lya_tc_ring_lock(r);
	if (ret)
		return ret;
	for (i = 0; i < LYA_TC_MAX_COMMANDS; ++i) {
		if (r->queue->in_bitmap & (1ULL << i))
			continue;
		/* Preserve unsolicited shadow-agent replies for their dispatcher. */
		if ((r->queue->doing_bitmap | r->queue->out_bitmap) & (1ULL << i))
			continue;
		memcpy(&r->queue->in[i], cmd, sizeof(*cmd));
		r->queue->in[i].event_nr = i;
		r->io.sync_wire(r->io.context);
		r->queue->in_bitmap |= 1ULL << i;
		r->queue->doing_bitmap |= 1ULL << i;
		break;
	}
	ret = lya_tc_ring_unlock(r);
	if (ret)
		return ret;
	if (i == LYA_TC_MAX_COMMANDS)
		return -ENOSPC;
	ret = lya_tc_ring_authenticate_and_publish(r, i, true);
	return ret ? ret : (int)i;
}

RING_TEXT int lya_tc_ring_reuse(struct lya_tc_ring *r, unsigned int i)
{
	int ret = lya_tc_ring_valid(r);

	if (ret)
		return ret;
	if (i >= LYA_TC_MAX_COMMANDS || !r->auth.timestamp || !r->auth.checksum)
		return -EINVAL;
	ret = lya_tc_ring_lock(r);
	if (ret)
		return ret;
	if (!lya_tc_ring_reserved(r, i)) {
		lya_tc_ring_unlock(r);
		return -EINVAL;
	}
	memcpy(&r->queue->in[i], &r->queue->out[i], sizeof(struct lya_tc_command));
	ret = lya_tc_ring_unlock(r);
	if (ret)
		return ret;
	return lya_tc_ring_authenticate_and_publish(r, i, false);
}

RING_TEXT int lya_tc_ring_copy_out(struct lya_tc_ring *r, unsigned int i,
		       struct lya_tc_command *copy, enum lya_tc_ring_usage *usage)
{
	struct lya_tc_queue *q;
	u64 mask;
	int ret = lya_tc_ring_valid(r);

	if (ret)
		return ret;
	if (i >= LYA_TC_MAX_COMMANDS || !copy || !usage)
		return -EINVAL;
	ret = lya_tc_ring_lock(r);
	if (ret)
		return ret;
	q = r->queue;
	mask = 1ULL << i;
	if (!(q->out_bitmap & mask)) {
		ret = lya_tc_ring_unlock(r);
		return ret ? ret : -EAGAIN;
	}
	memcpy(copy, &q->out[i], sizeof(*copy));
	r->io.sync_wire(r->io.context);
	if (copy->cmd_id == LYA_TC_SS_AGENT_MSG || copy->cmd_id == LYA_TC_MT_AGENT_MSG)
		*usage = LYA_TC_RING_RESERVE;
	else if (copy->ret_val == LYA_TC_PENDING || copy->ret_val == LYA_TC_PENDING2)
		*usage = LYA_TC_RING_RESEND;
	else {
		q->in_bitmap &= ~mask;
		q->doing_bitmap &= ~mask;
		*usage = LYA_TC_RING_CLEAR;
	}
	q->out_bitmap &= ~mask;
	return lya_tc_ring_unlock(r);
}

RING_TEXT int lya_tc_ring_copy_shadow_agent(struct lya_tc_ring *r, struct lya_tc_command *copy)
{
	unsigned int i;
	int ret = lya_tc_ring_valid(r);

	if (ret)
		return ret;
	if (!copy)
		return -EINVAL;
	ret = lya_tc_ring_lock(r);
	if (ret)
		return ret;
	for (i = 0; i < LYA_TC_MAX_COMMANDS; ++i) {
		u64 mask = 1ULL << i;

		if (!(r->queue->out_bitmap & mask) ||
		    r->queue->out[i].ret_val != LYA_TC_PENDING2 ||
		    !(r->queue->out[i].cmd_id & LYA_TC_SHADOW_AGENT_FLAG))
			continue;
		memcpy(copy, &r->queue->out[i], sizeof(*copy));
		r->queue->in_bitmap &= ~mask;
		r->queue->doing_bitmap &= ~mask;
		r->queue->out_bitmap &= ~mask;
		return lya_tc_ring_unlock(r);
	}
	ret = lya_tc_ring_unlock(r);
	return ret ? ret : -EAGAIN;
}

RING_TEXT int lya_tc_ring_release_terminal(struct lya_tc_ring *r, unsigned int index,
		const struct lya_tc_command *reply)
{
	int ret = lya_tc_ring_valid(r);

	if (ret)
		return ret;
	if (!reply || index >= LYA_TC_MAX_COMMANDS || reply->event_nr != index ||
	    (reply->cmd_id != LYA_TC_SS_AGENT_MSG && reply->cmd_id != LYA_TC_MT_AGENT_MSG) ||
	    reply->ret_val == LYA_TC_PENDING || reply->ret_val == LYA_TC_PENDING2)
		return -EINVAL;
	ret = lya_tc_ring_lock(r);
	if (ret)
		return ret;
	if (!lya_tc_ring_reserved(r, index) ||
	    memcmp(&r->queue->out[index], reply, sizeof(*reply)))
		return lya_tc_ring_uncertain(r);
	r->queue->in_bitmap &= ~(1ULL << index);
	r->queue->doing_bitmap &= ~(1ULL << index);
	return lya_tc_ring_unlock(r);
}
