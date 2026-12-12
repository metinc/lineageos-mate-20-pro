// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/printk.h>
#include "lya-trustedcore-shadow.h"

#define SHADOW_TEXT __attribute__((section(".cfc.text")))

static SHADOW_TEXT int lya_tc_shadow_poison(struct lya_tc_shadow *s, int error)
{
	if (s->phase != LYA_TC_SHADOW_POISONED) {
		s->phase = LYA_TC_SHADOW_POISONED;
		s->smc.poisoned = true;
		WRITE_ONCE(s->ring->poisoned, true);
		lya_tc_wait_poison(s->waiters);
		s->io.fault(s->io.context, error);
	}
	return error;
}
SHADOW_TEXT int lya_tc_shadow_init(struct lya_tc_shadow *s, struct lya_tc_ring *ring,
		struct lya_tc_secs *power, struct lya_tc_wait_registry *waiters,
		const struct lya_tc_smc_io *smc, const struct lya_tc_shadow_io *io,
		u64 caller, u64 target, bool fiq)
{
	int ret;

	if (!s || !ring || !ring->queue || !ring->auth.timestamp || !ring->auth.checksum ||
	    !power || !power->initialized || !waiters || !waiters->initialized ||
	    !smc || !smc->enter || !io || !io->queue_sync || !io->verify_agent || !io->agent || !io->fault ||
	    !caller || caller > 0x7fffffffULL)
		return -EINVAL;
	if (s->ring || s->phase != LYA_TC_SHADOW_NEW)
		return -EBUSY;
	if (READ_ONCE(ring->poisoned) || power->poisoned || waiters->poisoned)
		return -EIO;
	if (!fiq) {
		ret = lya_tc_wait_attach(waiters, caller, &s->waiter);
		if (ret)
			return ret;
		s->attached = true;
	}
	s->ring = ring;
	s->power = power;
	s->waiters = waiters;
	s->smc_io = *smc;
	s->io = *io;
	s->caller = caller;
	s->target = target;
	s->fiq = fiq;
	s->continuation = (struct lya_tc_smc_continuation) { .exit = LYA_TC_SMC_EXIT_UNSET, .target = target };
	s->phase = LYA_TC_SHADOW_ACTIVE;
	return 0;
}
static SHADOW_TEXT int lya_tc_shadow_put(struct lya_tc_shadow *s)
{
	int ret;

	if (!s->power_held)
		return 0;
	ret = lya_tc_secs_put(s->power);
	if (!ret)
		s->power_held = false;
	return ret;
}
static SHADOW_TEXT int lya_tc_shadow_finish(struct lya_tc_shadow *s)
{
	int ret = lya_tc_shadow_put(s);

	if (ret)
		return lya_tc_shadow_poison(s, ret);
	if (s->attached) {
		ret = lya_tc_wait_detach(&s->waiter);
		if (ret)
			return lya_tc_shadow_poison(s, ret);
		s->attached = false;
	}
	s->phase = LYA_TC_SHADOW_DONE;
	return 0;
}
SHADOW_TEXT int lya_tc_shadow_step(struct lya_tc_shadow *s, unsigned int budget)
{
	bool first;
	int ret;

	if (!s || !s->ring || !budget || budget > 1000000)
		return -EINVAL;
	if (s->phase != LYA_TC_SHADOW_ACTIVE)
		return s->phase == LYA_TC_SHADOW_DONE ? -EALREADY : -EIO;
	if (READ_ONCE(s->ring->poisoned) || s->power->poisoned || s->waiters->poisoned)
		return lya_tc_shadow_poison(s, -EIO);
	first = !s->started;
#ifdef CONFIG_HUAWEI_LYA_FINGERPRINT
	if (first)
		pr_info_ratelimited("TrustedCore shadow worker entered: fiq=%u\n", s->fiq);
#endif
	if (!s->power_held) {
		ret = lya_tc_secs_get(s->power);
		if (ret)
			return lya_tc_shadow_poison(s, ret);
		s->power_held = true;
	}
	ret = s->io.queue_sync(s->io.context, true);
	if (ret)
		return lya_tc_shadow_poison(s, ret);
	if (first) {
		s->started = true;
#ifdef CONFIG_HUAWEI_LYA_FINGERPRINT
		pr_info_ratelimited("TrustedCore shadow entering SMC: fiq=%u\n", s->fiq);
#endif
		ret = s->fiq ? lya_tc_smc_send(&s->smc_io, &s->smc, LYA_TC_SMC_START_FIQSHD,
			s->caller, &s->continuation, budget, &s->wire_status) :
			lya_tc_smc_shadow_start(&s->smc_io, &s->smc, s->caller, s->target,
				&s->continuation, budget, &s->wire_status);
	} else
		ret = lya_tc_smc_send(&s->smc_io, &s->smc, s->next_op, s->caller,
			&s->continuation, budget, &s->wire_status);
#ifdef CONFIG_HUAWEI_LYA_FINGERPRINT
	if (first)
		pr_info_ratelimited("TrustedCore shadow start: fiq=%u result=%d status=%#llx exit=%llu preemptions=%u\n",
				    s->fiq, ret, (unsigned long long)s->wire_status,
				    (unsigned long long)s->continuation.exit, s->smc.preemptions);
#endif
	if (ret)
		return lya_tc_shadow_poison(s, ret);
	if (s->smc.preemptions)
		s->idled = 0;
	if (s->fiq || s->continuation.exit == LYA_TC_SMC_EXIT_SHADOW)
		return lya_tc_shadow_finish(s);
	ret = s->io.queue_sync(s->io.context, false);
	if (ret)
		return lya_tc_shadow_poison(s, ret);
	ret = lya_tc_ring_copy_shadow_agent(s->ring, &s->agent_command);
#ifdef CONFIG_HUAWEI_LYA_FINGERPRINT
	if (first)
		pr_info_ratelimited("TrustedCore shadow first agent check: %d\n", ret);
#endif
	if (!ret) {
		s->idled = 0;
		ret = s->io.verify_agent(s->io.context, &s->agent_command);
		if (!ret)
			ret = s->io.agent(s->io.context, &s->agent_command);
		if (ret)
			return lya_tc_shadow_poison(s, ret);
		if (s->agent_replies == ~0U)
			return lya_tc_shadow_poison(s, -EOVERFLOW);
		ret = lya_tc_ring_enqueue(s->ring, &s->agent_command);
		if (ret < 0)
			return lya_tc_shadow_poison(s, ret);
		s->agent_replies++;
		s->next_op = LYA_TC_SMC_NORMAL;
	} else if (ret == -EAGAIN) {
		ret = lya_tc_shadow_put(s);
		if (ret)
			return lya_tc_shadow_poison(s, ret);
		ret = lya_tc_wait(&s->waiter, 1000 * (10 + (s->caller & 15)));
		if (ret == -ESHUTDOWN)
			return lya_tc_shadow_finish(s);
		if (ret && ret != -ETIMEDOUT)
			return lya_tc_shadow_poison(s, ret);
		if (ret == -ETIMEDOUT)
			s->idled++;
		s->next_op = s->idled > 100 ? LYA_TC_SMC_PROBE_ALIVE : LYA_TC_SMC_SCHEDTO;
		if (s->next_op == LYA_TC_SMC_PROBE_ALIVE)
			s->idled = 0;
	} else
		return lya_tc_shadow_poison(s, ret);
	/* Idle and agent continuations start with zero TA/target. Only an actual
	 * PREEMPTED firmware return reinstates TA/target in the SMC engine.
	 */
	s->continuation = (struct lya_tc_smc_continuation) { .exit = LYA_TC_SMC_EXIT_UNSET };
	return -EINPROGRESS;
}
