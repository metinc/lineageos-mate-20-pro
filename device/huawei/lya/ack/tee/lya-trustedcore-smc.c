// SPDX-License-Identifier: GPL-2.0-only
#include <linux/arm-smccc.h>
#include <linux/errno.h>
#include <linux/preempt.h>
#include <linux/smp.h>
#include <asm/barrier.h>
#include "lya-trustedcore-smc.h"
#include "lya-trustedcore-cpu0.h"

#define SMC_TEXT __attribute__((section(".cfc.text")))

struct lya_tc_smc_work {
	const struct lya_tc_smc_frame *frame;
	struct lya_tc_smc_reply *reply;
};

static SMC_TEXT void lya_tc_smc_cpu0(const struct lya_tc_smc_work *work)
{
	const struct lya_tc_smc_frame *frame = work->frame;
	struct lya_tc_smc_reply *reply = work->reply;
	struct arm_smccc_res result;

	isb();
	wmb();
	arm_smccc_smc(frame->x[0], frame->x[1], frame->x[2], frame->x[3],
		      frame->x[4], frame->x[5], frame->x[6], frame->x[7], &result);
	isb();
	wmb();
	reply->a[0] = result.a0;
	reply->a[1] = result.a1;
	reply->a[2] = result.a2;
	reply->a[3] = result.a3;
}

static SMC_TEXT long lya_tc_smc_worker(void *argument)
{
	unsigned int cpu = get_cpu();

	if (!cpu)
		lya_tc_smc_cpu0(argument);
	put_cpu();
	return cpu ? -EXDEV : 0;
}

static SMC_TEXT int lya_tc_smc_arch_enter(void *context,
		const struct lya_tc_smc_frame *frame, struct lya_tc_smc_reply *reply)
{
	struct lya_tc_smc_work work = { .frame = frame, .reply = reply };

	(void)context;
	if (get_cpu() == 0) {
		lya_tc_smc_cpu0(&work);
		put_cpu();
		return 0;
	}
	put_cpu();
	return lya_tc_run_on_cpu0(lya_tc_smc_worker, &work);
}

SMC_TEXT int lya_tc_smc_native_init(struct lya_tc_smc_io *io)
{
	if (!io)
		return -EINVAL;
	*io = (struct lya_tc_smc_io){ .enter = lya_tc_smc_arch_enter };
	return 0;
}

static SMC_TEXT int lya_tc_smc_valid(const struct lya_tc_smc_io *io,
		struct lya_tc_smc_state *state, unsigned int budget, u64 *status)
{
	if (!io || !io->enter || !state || !status || !budget)
		return -EINVAL;
	if (state->poisoned)
		return -EIO;
	return 0;
}

SMC_TEXT int lya_tc_smc_config_call(const struct lya_tc_smc_io *io,
		struct lya_tc_smc_state *state, u64 page_phys,
		unsigned int budget, u64 *status)
{
	struct lya_tc_smc_frame frame = {
		.x = {LYA_TC_TSP_REQUEST, page_phys, LYA_TC_SECURE_CONFIG, page_phys >> 32, 0, 0, 0, 0},
	};
	struct lya_tc_smc_reply reply;
	int ret = lya_tc_smc_valid(io, state, budget, status);

	if (ret)
		return ret;
	if (!page_phys || (page_phys & 4095))
		return -EINVAL;
	*status = 0;
	state->preemptions = 0;
	while (budget--) {
		ret = io->enter(io->context, &frame, &reply);
		if (ret)
			goto poison;
		*status = reply.a[0];
		if ((u32)*status == LYA_TC_TSP_CRASH) {
			ret = -EIO;
			goto poison;
		}
		if (*status != LYA_TC_TSP_REQUEST)
			return 0;
	}
	ret = -ETIMEDOUT;
poison:
	state->poisoned = true;
	return ret;
}

SMC_TEXT int lya_tc_smc_request_dump(const struct lya_tc_smc_io *io)
{
	const struct lya_tc_smc_frame frame = { .x = { 0xb200000aU, 1 } };
	struct lya_tc_smc_reply reply;
	int ret;

	if (!io || !io->enter)
		return -EINVAL;
	ret = io->enter(io->context, &frame, &reply);
	if (ret)
		return ret;
	return (u32)reply.a[0] == LYA_TC_TSP_CRASH ? -EIO : 0;
}

static SMC_TEXT int lya_tc_smc_exchange(const struct lya_tc_smc_io *io,
		struct lya_tc_smc_state *state, struct lya_tc_smc_frame *frame,
		struct lya_tc_smc_continuation *continuation, unsigned int budget, u64 *status)
{
	struct lya_tc_smc_reply reply;
	int ret;

	*status = 0;
	state->preemptions = 0;
	while (budget--) {
		if (continuation->exit == LYA_TC_SMC_EXIT_PREEMPTED) {
			frame->x[1] = LYA_TC_SMC_SCHEDTO;
			frame->x[3] = continuation->ta;
			frame->x[4] = continuation->target;
		}
		ret = io->enter(io->context, frame, &reply);
		if (ret)
			goto poison;
		*status = reply.a[0];
		if ((u32)*status == LYA_TC_TSP_CRASH) {
			ret = -EIO;
			goto poison;
		}
		if (reply.a[1] > LYA_TC_SMC_EXIT_SHADOW) {
			ret = -EPROTO;
			goto poison;
		}
		continuation->exit = reply.a[1];
		continuation->ta = reply.a[2];
		continuation->target = reply.a[3];
		if (continuation->exit != LYA_TC_SMC_EXIT_PREEMPTED)
			return 0;
		state->preemptions++;
	}
	ret = -ETIMEDOUT;
poison:
	state->poisoned = true;
	return ret;
}

SMC_TEXT int lya_tc_smc_send(const struct lya_tc_smc_io *io,
		struct lya_tc_smc_state *state, enum lya_tc_smc_operation op,
		u64 caller_id, struct lya_tc_smc_continuation *continuation,
		unsigned int budget, u64 *status)
{
	struct lya_tc_smc_frame frame = { .x = {LYA_TC_TSP_REQUEST, op, caller_id, 0, 0, 0, 0, 0} };
	int ret = lya_tc_smc_valid(io, state, budget, status);

	if (ret)
		return ret;
	if (!continuation || op > LYA_TC_SMC_PROBE_ALIVE ||
		(int)op < 0 || continuation->exit > LYA_TC_SMC_EXIT_UNSET)
		return -EINVAL;
	if (op == LYA_TC_SMC_SCHEDTO || op == LYA_TC_SMC_START_FIQSHD)
		frame.x[4] = continuation->target;
	return lya_tc_smc_exchange(io, state, &frame, continuation, budget, status);
}

SMC_TEXT int lya_tc_smc_shadow_start(const struct lya_tc_smc_io *io,
		struct lya_tc_smc_state *state, u64 caller_id, u64 target,
		struct lya_tc_smc_continuation *continuation, unsigned int budget, u64 *status)
{
	struct lya_tc_smc_frame frame = {
		.x = {LYA_TC_TSP_REQUEST, LYA_TC_SMC_START_SHADOW, caller_id, 0, target, 0, 0, 0},
	};
	int ret = lya_tc_smc_valid(io, state, budget, status);

	if (ret)
		return ret;
	if (!continuation || continuation->exit != LYA_TC_SMC_EXIT_UNSET)
		return -EINVAL;
	/* Huawei shadow_thread_fn has a different initial x4 contract from
	 * generic smp_smc_send. Preserve the generic ABI and expose this raw
	 * shadow start explicitly. Preempted returns use the same bounded engine.
	 */
	return lya_tc_smc_exchange(io, state, &frame, continuation, budget, status);
}
