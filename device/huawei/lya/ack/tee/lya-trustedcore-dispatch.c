// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/printk.h>
#include <linux/string.h>
#include "lya-trustedcore-dispatch.h"

#define DISPATCH_TEXT __attribute__((section(".cfc.text")))

static DISPATCH_TEXT int lya_tc_dispatch_poison(struct lya_tc_dispatch *d, int error)
{
	d->phase = LYA_TC_DISPATCH_POISONED;
	WRITE_ONCE(d->ring->poisoned, true);
	d->smc.poisoned = true;
	return error;
}
DISPATCH_TEXT int lya_tc_dispatch_init(struct lya_tc_dispatch *d, struct lya_tc_ring *ring,
		struct lya_tc_secs *power, const struct lya_tc_smc_io *smc,
		const struct lya_tc_dispatch_io *io)
{
	if (!d || !ring || !ring->queue || !ring->auth.timestamp || !ring->auth.checksum ||
	    !power || !power->initialized || !smc || !smc->enter || !io ||
	    !io->payload_clean || !io->queue_sync || !io->reply_verify || !io->wait || !io->agent)
		return -EINVAL;
	if (d->ring || d->phase != LYA_TC_DISPATCH_NEW)
		return -EBUSY;
	if (READ_ONCE(ring->poisoned) || power->poisoned)
		return -EIO;
	d->ring = ring;
	d->power = power;
	d->smc_io = *smc;
	d->io = *io;
	d->continuation.exit = LYA_TC_SMC_EXIT_UNSET;
	return 0;
}

enum lya_tc_submission {
	LYA_TC_SUBMIT_REQUEST,
	LYA_TC_SUBMIT_RESUME,
	LYA_TC_SUBMIT_AGENT_REPLY,
};

static DISPATCH_TEXT int lya_tc_dispatch_enqueue(struct lya_tc_dispatch *d,
		enum lya_tc_submission submission)
{
	const struct lya_tc_command *cmd = submission == LYA_TC_SUBMIT_REQUEST ?
		&d->request : &d->response;
	int ret = d->io.payload_clean(d->io.context, cmd);

	if (ret)
		return ret;
	if (submission == LYA_TC_SUBMIT_RESUME)
		ret = lya_tc_ring_reuse(d->ring, d->index);
	else
		ret = lya_tc_ring_enqueue(d->ring, cmd);
	if (ret < 0)
		return ret;
	/* A storage-agent response can use a different slot from its caller. */
	if (submission == LYA_TC_SUBMIT_REQUEST)
		d->index = ret;
	d->published = true;
	d->continuation = (struct lya_tc_smc_continuation) { .exit = LYA_TC_SMC_EXIT_UNSET };
	return d->io.queue_sync(d->io.context, true);
}

static DISPATCH_TEXT int lya_tc_dispatch_read(struct lya_tc_dispatch *d, enum lya_tc_ring_usage *usage)
{
	int ret = d->io.queue_sync(d->io.context, false);

	if (ret)
		return ret;
	return lya_tc_ring_copy_out(d->ring, d->index, &d->response, usage);
}

static DISPATCH_TEXT int lya_tc_dispatch_run(struct lya_tc_dispatch *d,
		unsigned int budget, unsigned int smc_budget)
{
	enum lya_tc_smc_operation op = LYA_TC_SMC_NORMAL;
	enum lya_tc_ring_usage usage;
	unsigned int wakes = 0, polls = 0;
	u64 preemptions = 0;
	int ret;

	while (budget--) {
		ret = lya_tc_secs_get(d->power);
		if (ret) {
			pr_err_ratelimited("TrustedCore command %#x could not acquire power: %d\n",
					  d->request.cmd_id, ret);
			return lya_tc_dispatch_poison(d, ret);
		}
		d->power_held = true;
		ret = lya_tc_smc_send(&d->smc_io, &d->smc, op, d->caller_id,
				      &d->continuation, smc_budget, &d->wire_status);
		/* An unknown/failed entry may still own memory and power. Do not
		 * issue speculative power-down or reclaim its published slot.
		 */
		if (ret) {
			pr_err_ratelimited("TrustedCore command %#x secure entry failed: %d after %u preemptions\n",
					  d->request.cmd_id, ret, d->smc.preemptions);
			return lya_tc_dispatch_poison(d, ret);
		}
		preemptions += d->smc.preemptions;
		ret = lya_tc_secs_put(d->power);
		if (ret) {
			pr_err_ratelimited("TrustedCore command %#x could not release power: %d\n",
					  d->request.cmd_id, ret);
			return lya_tc_dispatch_poison(d, ret);
		}
		d->power_held = false;
		ret = lya_tc_dispatch_read(d, &usage);
		if (ret == -EAGAIN) {
			int wait_result;

			if (d->continuation.exit != LYA_TC_SMC_EXIT_NORMAL) {
				pr_err_ratelimited("TrustedCore command %#x returned exit %llu without a reply\n",
						  d->request.cmd_id, (unsigned long long)d->continuation.exit);
				return lya_tc_dispatch_poison(d, -EPROTO);
			}
			wait_result = d->io.wait(d->io.context, d->index);
			if (wait_result && wait_result != -EAGAIN && wait_result != -ETIMEDOUT) {
				ret = wait_result;
				goto wait_failed;
			}
			wakes += wait_result == 0;
			polls += wait_result == -EAGAIN;
			/* Firmware can publish a reply without a wake before the deadline. */
			ret = lya_tc_dispatch_read(d, &usage);
			if (ret == -EAGAIN) {
				if (wait_result == -ETIMEDOUT) {
					ret = wait_result;
					goto wait_failed;
				}
				op = LYA_TC_SMC_SCHEDTO;
				continue;
			}
		}
		if (ret) {
			pr_err_ratelimited("TrustedCore command %#x could not read reply: %d\n",
					  d->request.cmd_id, ret);
			return lya_tc_dispatch_poison(d, ret);
		}
		if (d->response.event_nr != d->index || d->response.ca_pid != d->caller_id) {
			pr_err_ratelimited("TrustedCore command %#x reply event %u expected %u caller match %u\n",
					  d->request.cmd_id, d->response.event_nr, d->index,
					  d->response.ca_pid == d->caller_id);
			return lya_tc_dispatch_poison(d, -EPROTO);
		}
		ret = d->io.reply_verify(d->io.context, &d->request, &d->response);
		if (ret) {
			pr_err_ratelimited("TrustedCore command %#x reply validation failed: %d\n",
					  d->request.cmd_id, ret);
			return lya_tc_dispatch_poison(d, ret);
		}
		if (d->response.ret_val == LYA_TC_PENDING2) {
			enum lya_tc_submission submission = usage == LYA_TC_RING_RESERVE ?
				LYA_TC_SUBMIT_AGENT_REPLY : LYA_TC_SUBMIT_RESUME;

			ret = d->io.agent(d->io.context, &d->response);
			if (ret) {
				pr_err_ratelimited("TrustedCore command %#x agent %#x failed: %d\n",
						  d->request.cmd_id, d->response.agent_id, ret);
				return lya_tc_dispatch_poison(d, ret);
			}
			ret = lya_tc_dispatch_enqueue(d, submission);
			if (ret) {
				pr_err_ratelimited("TrustedCore command %#x could not submit agent %#x reply %#x: %d\n",
						  d->request.cmd_id, d->response.agent_id,
						  d->response.cmd_id, ret);
				return lya_tc_dispatch_poison(d, ret);
			}
			op = LYA_TC_SMC_NORMAL;
			continue;
		}
		if (d->response.ret_val == LYA_TC_PENDING) {
			d->phase = LYA_TC_DISPATCH_PENDING;
			return -EINPROGRESS;
		}
		if (usage == LYA_TC_RING_RESERVE) {
			ret = lya_tc_ring_release_terminal(d->ring, d->index, &d->response);
			if (ret) {
				pr_err_ratelimited("TrustedCore command %#x could not release reserved reply %#x: %d\n",
						  d->request.cmd_id, d->response.cmd_id, ret);
				return lya_tc_dispatch_poison(d, ret);
			}
		} else if (usage != LYA_TC_RING_CLEAR)
			return lya_tc_dispatch_poison(d, -EPROTO);
		d->phase = LYA_TC_DISPATCH_DONE;
		return 0;
	}
	return lya_tc_dispatch_poison(d, -ETIMEDOUT);

wait_failed:
	pr_err_ratelimited("TrustedCore command %#x wait failed: %d (wakes=%u polls=%u preemptions=%llu)\n",
			   d->request.cmd_id, ret, wakes, polls, (unsigned long long)preemptions);
	return lya_tc_dispatch_poison(d, ret);
}

static DISPATCH_TEXT bool lya_tc_dispatch_budget(unsigned int budget, unsigned int smc_budget)
{
	return budget && budget <= 1000000 && smc_budget && smc_budget <= 1000000;
}
DISPATCH_TEXT int lya_tc_dispatch_start(struct lya_tc_dispatch *d, const struct lya_tc_command *cmd,
		u64 caller_id, unsigned int budget, unsigned int smc_budget)
{
	int ret;

	if (!d || !d->ring || !cmd || !caller_id || caller_id > 0xffffffffULL ||
	    !lya_tc_dispatch_budget(budget, smc_budget))
		return -EINVAL;
	if (d->phase != LYA_TC_DISPATCH_NEW)
		return -EBUSY;
	if (READ_ONCE(d->ring->poisoned) || d->power->poisoned)
		return -EIO;
	d->request = *cmd;
	d->caller_id = caller_id;
	d->request.ca_pid = caller_id;
	d->phase = LYA_TC_DISPATCH_ACTIVE;
	ret = lya_tc_dispatch_enqueue(d, LYA_TC_SUBMIT_REQUEST);
	if (ret) {
		if (d->published || READ_ONCE(d->ring->poisoned))
			return lya_tc_dispatch_poison(d, ret);
		d->phase = LYA_TC_DISPATCH_FAILED;
		return ret;
	}
	return lya_tc_dispatch_run(d, budget, smc_budget);
}
DISPATCH_TEXT int lya_tc_dispatch_resume(struct lya_tc_dispatch *d,
		unsigned int budget, unsigned int smc_budget)
{
	int ret;

	if (!d || !d->ring || !lya_tc_dispatch_budget(budget, smc_budget))
		return -EINVAL;
	if (d->phase != LYA_TC_DISPATCH_PENDING)
		return -EBUSY;
	if (READ_ONCE(d->ring->poisoned) || d->power->poisoned)
		return lya_tc_dispatch_poison(d, -EIO);
	d->phase = LYA_TC_DISPATCH_ACTIVE;
	ret = lya_tc_dispatch_enqueue(d, LYA_TC_SUBMIT_RESUME);
	if (ret)
		return lya_tc_dispatch_poison(d, ret);
	return lya_tc_dispatch_run(d, budget, smc_budget);
}
