// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/printk.h>
#include <asm/barrier.h>
#include <asm/cacheflush.h>
#include "lya-trustedcore-exchange.h"
#include "lya-trustedcore-shadow.h"

#define EXCHANGE_TEXT __attribute__((section(".cfc.text")))

/*
 * Installed LYA maps the live ring and mailbox as normal, coherent memory.
 * Order shared ownership with barriers. Cache maintenance on a live ring
 * could touch the lock and bitmap lines that the secure CPU is updating.
 */
static EXCHANGE_TEXT int queue_sync(void *context, bool to_secure)
{
	(void)context;
	if (to_secure)
		dma_wmb();
	else
		dma_rmb();
	return 0;
}

static EXCHANGE_TEXT int payload_release(void *context, const struct lya_tc_command *cmd)
{
	(void)cmd;
	return queue_sync(context, true);
}

static EXCHANGE_TEXT int payload_acquire(void *context, const struct lya_tc_command *request,
	const struct lya_tc_command *reply)
{
	const struct lya_tc_exchange_agent_io *agent = context;
	bool operation, login, params;

	if (reply->ret_val == LYA_TC_PENDING2)
		return agent->verify(agent->context, request, reply);
	operation = reply->operation_phys != request->operation_phys ||
		reply->operation_h_phys != request->operation_h_phys;
	login = reply->login_data_phy != request->login_data_phy ||
		reply->login_data_h_addr != request->login_data_h_addr ||
		reply->login_data_len != request->login_data_len;
	params = reply->params_phys != request->params_phys ||
		reply->params_h_phys != request->params_h_phys;
	if (operation || login || params) {
		pr_err_ratelimited("TrustedCore command %#x result %#x origin %#x changed payload metadata: operation=%u login=%u params=%u\n",
				  request->cmd_id, reply->ret_val, reply->err_origin,
				  operation, login, params);
		return -EPROTO;
	}
	return queue_sync(context, false);
}

static EXCHANGE_TEXT int agent_request(void *context, const struct lya_tc_command *reply)
{
	const struct lya_tc_exchange_agent_io *agent = context;

	return agent->handle(agent->context, reply);
}

static EXCHANGE_TEXT int shadow_verify(void *context, const struct lya_tc_command *request)
{
	const struct lya_tc_exchange_agent_io *agent = context;

	return agent->verify_shadow(agent->context, request);
}

static EXCHANGE_TEXT int shadow_agent(void *context, struct lya_tc_command *request)
{
	return agent_request(context, request);
}

EXCHANGE_TEXT int lya_tc_exchange_native_token_clean(void *context, const void *token,
	unsigned int bytes)
{
	unsigned long start = (unsigned long)token;

	(void)context;
	if (!token || bytes != LYA_TC_TOKEN_BYTES || start + bytes < start)
		return -EINVAL;
	dcache_clean_poc(start, start + bytes);
	return 0;
}

EXCHANGE_TEXT int lya_tc_exchange_native_io(struct lya_tc_exchange_agent_io *agent,
	struct lya_tc_dispatch_io *io)
{
	if (!agent || !agent->verify || !agent->verify_shadow || !agent->handle || !io)
		return -EINVAL;
	*io = (struct lya_tc_dispatch_io) {
		.context = agent,
		.payload_clean = payload_release,
		.queue_sync = queue_sync,
		.reply_verify = payload_acquire,
		.agent = agent_request,
	};
	return 0;
}

EXCHANGE_TEXT int lya_tc_exchange_native_bind(struct lya_tc_exchange_native *native,
	const struct lya_tc_bootstrap *boot, const struct lya_tc_exchange_agent_io *agent,
	unsigned int lock_budget, unsigned int budget, unsigned int smc_budget,
	unsigned int timeout_ms)
{
	struct lya_tc_dispatch_io io;
	struct lya_tc_shadow_io shadow = {
		.queue_sync = queue_sync, .verify_agent = shadow_verify, .agent = shadow_agent,
	};
	struct lya_tc_secs_io power;
	struct lya_tc_smc_io smc;
	int ret;

	if (!native || !agent)
		return -EINVAL;
	if (native->ring.queue || native->power.initialized)
		return -EBUSY;
	native->agent = *agent;
	shadow.context = &native->agent;
	ret = lya_tc_exchange_native_io(&native->agent, &io);
	if (ret)
		return ret;
	ret = lya_tc_smc_native_init(&smc);
	if (ret)
		return ret;
	ret = lya_tc_secs_native_io(&power);
	if (ret)
		return ret;
	ret = lya_tc_ring_init(&native->ring, boot, &lya_tc_exchange_ring_auth, lock_budget);
	if (ret)
		return ret;
	ret = lya_tc_secs_init(&native->power, &power);
	if (ret)
		return ret;
	return lya_tc_exchange_bind(boot, &native->ring, &native->power, &smc, &io, &shadow,
		lya_tc_exchange_native_token_clean, budget, smc_budget, timeout_ms);
}
