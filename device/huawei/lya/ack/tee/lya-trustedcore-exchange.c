// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/jiffies.h>
#include <linux/minmax.h>
#include <linux/mutex.h>
#include <linux/printk.h>
#include <linux/sched.h>
#include <linux/sched/task.h>
#include <linux/string.h>
#include <asm/barrier.h>
#include "lya-trustedcore-exchange.h"
#include "lya-trustedcore-shadow.h"
#include "lya-trustedcore-wait.h"

#define EXCHANGE_TEXT __attribute__((section(".cfc.text")))
#define LYA_TC_ERROR_GENERIC 0xffff0000U
#define LYA_TC_KEYMASTER_IMPORT_PARAMETER_MISMATCH 0xffffffd4U
#define LYA_TC_ORIGIN_TRUSTED_APP 4
#define LYA_TC_CLIENT_POLL_MS 250U

struct lya_tc_exchange_slot {
	const struct mb_cmd_pack *pack;
	struct task_struct *caller;
	struct lya_tc_dispatch dispatch;
	struct lya_tc_wait_handle wait;
	struct lya_tc_auth auth;
	struct lya_tc_session session;
	unsigned long wait_deadline;
	__u8 uuid[17];
	bool running;
};

static DEFINE_MUTEX(exchange_lock);
static struct lya_tc_dispatch dispatch_config;
static struct lya_tc_exchange_slot slots[LYA_TC_MAX_COMMANDS];
static bool exchange_poisoned;
static bool exchange_bound;
static unsigned int dispatch_budget, secure_entry_budget;
static unsigned int wait_timeout_ms;
static struct lya_tc_wait_registry waiters;
static struct lya_tc_shadow_service shadow;
static const struct lya_tc_bootstrap *exchange_boot;
static int (*clean_token)(void *, const void *, unsigned int);
static int (*verify_payload)(void *, const struct lya_tc_command *,
	const struct lya_tc_command *);

/* Attach permits one exchange slot per task, including a pending submission. */
static EXCHANGE_TEXT const struct lya_tc_exchange_slot *running_slot(void)
{
	const struct lya_tc_exchange_slot *slot = NULL;
	unsigned int i;

	mutex_lock(&exchange_lock);
	for (i = 0; i < LYA_TC_MAX_COMMANDS; i++) {
		if (slots[i].caller != current || !slots[i].running)
			continue;
		slot = &slots[i];
		break;
	}
	mutex_unlock(&exchange_lock);
	return slot;
}

static EXCHANGE_TEXT int exchange_wait(void *context, unsigned int index)
{
	const struct lya_tc_exchange_slot *slot = running_slot();
	unsigned long now;
	unsigned int remaining;
	int ret;

	(void)context;
	if (!slot || slot->dispatch.index != index)
		return -ENOENT;
	/* Installed GLOBAL_CMD_ID_SET_SERVE_CMD is resident while idle. */
	if (slot->uuid[0] == 1 && slot->dispatch.request.cmd_id == 0x1b)
		return lya_tc_wait(&slot->wait, 0);
	if (slot->uuid[0] || !current->mm)
		return lya_tc_wait(&slot->wait, wait_timeout_ms);

	now = jiffies;
	if (time_after_eq(now, slot->wait_deadline))
		return -ETIMEDOUT;
	remaining = jiffies_to_msecs(slot->wait_deadline - now);
	ret = lya_tc_wait(&slot->wait, min(remaining ?: 1U, LYA_TC_CLIENT_POLL_MS));
	if (ret == -ETIMEDOUT && time_before(jiffies, slot->wait_deadline))
		return -EAGAIN;
	return ret;
}

static EXCHANGE_TEXT bool opens_session(const struct lya_tc_exchange_slot *slot)
{
	/* Installed GLOBAL_CMD_ID_OPEN_SESSION can return the new context ID. */
	return slot->uuid[0] == 1 && slot->dispatch.request.cmd_id == 2;
}

static EXCHANGE_TEXT bool secboot_input_command(const struct lya_tc_exchange_slot *slot)
{
	static const __u8 uuid[17] = {
		0, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8,
	};
	__u32 cmd = slot->dispatch.request.cmd_id;

	/* RESET_IMAGE, COPY_VRL_TYPE, COPY_DATA_TYPE and VERIFY_DATA_TYPE. */
	return cmd >= 4 && cmd <= 7 && !memcmp(slot->uuid, uuid, sizeof(uuid));
}

static EXCHANGE_TEXT bool keymaster_import_mismatch(const struct lya_tc_exchange_slot *slot,
	const struct lya_tc_command *reply)
{
	static const __u8 uuid[17] = {
		0, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7, 7,
	};

	return reply->ret_val == LYA_TC_KEYMASTER_IMPORT_PARAMETER_MISMATCH &&
		slot->dispatch.request.cmd_id == 4 && !memcmp(slot->uuid, uuid, sizeof(uuid));
}

static EXCHANGE_TEXT int shadow_agent_reply(const struct lya_tc_command *cmd)
{
	/* The shadow worker verifies this unsolicited agent command separately. */
	return cmd->ret_val == LYA_TC_PENDING2 && (cmd->cmd_id & LYA_TC_SHADOW_AGENT_FLAG) ?
		0 : -EACCES;
}

static EXCHANGE_TEXT int exchange_timestamp(void *context, struct lya_tc_command *cmd)
{
	const struct lya_tc_exchange_slot *slot = running_slot();
	struct lya_tc_auth auth;

	(void)context;
	if (!slot)
		return shadow_agent_reply(cmd);
	auth = slot->auth;
	if (opens_session(slot))
		auth.context_id = cmd->context_id;
	return lya_tc_auth_timestamp(&auth, cmd);
}

static EXCHANGE_TEXT int exchange_checksum(void *context, struct lya_tc_command *cmd)
{
	const struct lya_tc_exchange_slot *slot = running_slot();
	struct lya_tc_auth auth;
	int ret;

	(void)context;
	if (!slot)
		return shadow_agent_reply(cmd);
	auth = slot->auth;
	if (opens_session(slot))
		auth.context_id = cmd->context_id;
	ret = lya_tc_auth_checksum(&auth, cmd);
	if (ret || slot->uuid[0] || cmd->ret_val == LYA_TC_PENDING2)
		return ret;
	return clean_token(slot->dispatch.io.context, auth.token, auth.token_bytes);
}

const struct lya_tc_ring_auth lya_tc_exchange_ring_auth = {
	.timestamp = exchange_timestamp,
	.checksum = exchange_checksum,
};

static EXCHANGE_TEXT int exchange_verify(void *context, const struct lya_tc_command *request,
	const struct lya_tc_command *reply)
{
	const struct lya_tc_exchange_slot *slot = running_slot();
	struct lya_tc_auth auth;
	bool command, file, uuid, token, agent, session, app_load_complete;
	int ret;

	if (!slot || request != &slot->dispatch.request)
		return -EACCES;
	/* The backend must authenticate the agent and validate its owned resources. */
	if (reply->ret_val == LYA_TC_PENDING2)
		return verify_payload(context, request, reply);
	command = reply->cmd_id != request->cmd_id;
	file = reply->dev_file_id != request->dev_file_id;
	uuid = reply->uuid_phys != request->uuid_phys || reply->uuid_h_phys != request->uuid_h_phys;
	token = reply->token_phys != request->token_phys || reply->token_h_phys != request->token_h_phys;
	agent = reply->agent_id != request->agent_id;
	/* A successful global LOAD_SECURE_APP reply may return a context ID. */
	app_load_complete = slot->uuid[0] == 1 && request->cmd_id == 4 &&
			    !request->context_id && !reply->ret_val &&
			    reply->err_origin == 3;
	session = !opens_session(slot) && !app_load_complete &&
		  reply->context_id != request->context_id;
	if (command || file || uuid || token || agent || session) {
		pr_err_ratelimited("TrustedCore command %#x reply %#x result %#x origin %#x mismatch: command=%u file=%u UUID=%u token=%u agent=%u session=%u\n",
				  request->cmd_id, reply->cmd_id, reply->ret_val, reply->err_origin,
				  command, file, uuid, token, agent, session);
		return -EPROTO;
	}
	if (!reply->ret_val) {
		auth = slot->auth;
		if (opens_session(slot) || app_load_complete)
			auth.context_id = reply->context_id;
		ret = lya_tc_auth_verify(&auth, reply);
		if (ret)
			return ret;
	}
	/*
	 * The original mailbox allocation owns the operation. The installed
	 * firmware can replace the address in terminal global replies and
	 * some trusted-app replies. Generic errors and the Keymaster import
	 * parameter mismatch have no output to copy. SecureBoot's input-only
	 * operations have no result buffers to retrieve from the reply.
	 */
	if (((slot->uuid[0] == 1 && reply->ret_val != LYA_TC_PENDING) ||
	     (reply->err_origin == LYA_TC_ORIGIN_TRUSTED_APP &&
	      (!reply->ret_val || reply->ret_val == LYA_TC_ERROR_GENERIC ||
	       keymaster_import_mismatch(slot, reply))) ||
	     (!reply->ret_val && secboot_input_command(slot))) &&
	    (request->operation_phys || request->operation_h_phys)) {
		struct lya_tc_command acknowledged = *reply;

		acknowledged.operation_phys = request->operation_phys;
		acknowledged.operation_h_phys = request->operation_h_phys;
		return verify_payload(context, request, &acknowledged);
	}
	return verify_payload(context, request, reply);
}

EXCHANGE_TEXT int smc_wakeup_ca(pid_t caller)
{
	if (!smp_load_acquire(&exchange_bound))
		return -ENODEV;
	return lya_tc_wait_wake(&waiters, caller, LYA_TC_WAIT_WAKE);
}

EXCHANGE_TEXT int smc_wakeup_broadcast(void)
{
	if (!smp_load_acquire(&exchange_bound))
		return -ENODEV;
	return lya_tc_wait_broadcast(&waiters);
}

EXCHANGE_TEXT int smc_shadow_exit(pid_t caller)
{
	if (!smp_load_acquire(&exchange_bound))
		return -ENODEV;
	return lya_tc_shadow_exit(&shadow, caller);
}

EXCHANGE_TEXT int smc_queue_shadow_worker(u64 target)
{
	if (!smp_load_acquire(&exchange_bound))
		return -ENODEV;
	if (READ_ONCE(exchange_poisoned))
		return -EIO;
	return lya_tc_shadow_queue(&shadow, target);
}

EXCHANGE_TEXT void fiq_shadow_work_func(u64 target)
{
	int ret;

	if (!smp_load_acquire(&exchange_bound) || READ_ONCE(exchange_poisoned))
		return;
	ret = lya_tc_shadow_run_fiq(&shadow, current->pid, target);
	if (ret)
		pr_err_ratelimited("TrustedCore FIQ shadow failed: %d\n", ret);
}

static EXCHANGE_TEXT void exchange_shadow_fault(void *context, int error)
{
	(void)context;
	mutex_lock(&exchange_lock);
	WRITE_ONCE(exchange_poisoned, true);
	mutex_unlock(&exchange_lock);
	pr_err_ratelimited("TrustedCore shadow exchange stopped: %d\n", error);
}

EXCHANGE_TEXT int lya_tc_exchange_bind(const struct lya_tc_bootstrap *boot,
	struct lya_tc_ring *ring,
	struct lya_tc_secs *power, const struct lya_tc_smc_io *smc,
	const struct lya_tc_dispatch_io *io,
	const struct lya_tc_shadow_io *shadow_io,
	int (*token_clean)(void *, const void *, unsigned int), unsigned int budget,
	unsigned int smc_budget, unsigned int timeout_ms)
{
	struct lya_tc_dispatch_io callbacks;
	struct lya_tc_shadow_io shadow_callbacks;
	int ret;

	if (!io || !io->reply_verify || !token_clean ||
	    !shadow_io || !shadow_io->queue_sync || !shadow_io->verify_agent || !shadow_io->agent ||
	    !budget || budget > 1000000 || !smc_budget || smc_budget > 1000000 ||
	    !timeout_ms || timeout_ms > 60000)
		return -EINVAL;
	if (!boot || !ring || boot->phase != LYA_TC_BOOT_READY ||
	    !boot->cfc_enabled || !boot->queue || boot->queue != ring->queue)
		return -EACCES;
	if (ring->auth.timestamp != exchange_timestamp || ring->auth.checksum != exchange_checksum)
		return -EACCES;
	callbacks = *io;
	shadow_callbacks = *shadow_io;
	shadow_callbacks.fault = exchange_shadow_fault;
	callbacks.wait = exchange_wait;
	callbacks.reply_verify = exchange_verify;
	mutex_lock(&exchange_lock);
	ret = lya_tc_dispatch_init(&dispatch_config, ring, power, smc, &callbacks);
	if (!ret)
		ret = lya_tc_wait_init(&waiters);
	if (!ret)
		ret = lya_tc_shadow_service_init(&shadow, ring, power, &waiters, smc,
						 &shadow_callbacks);
	if (!ret) {
		dispatch_budget = budget;
		secure_entry_budget = smc_budget;
		wait_timeout_ms = timeout_ms;
		exchange_boot = boot;
		clean_token = token_clean;
		verify_payload = io->reply_verify;
		smp_store_release(&exchange_bound, true);
	}
	mutex_unlock(&exchange_lock);
	return ret;
}

static EXCHANGE_TEXT void exchange_stop_locked(void)
{
	WRITE_ONCE(exchange_poisoned, true);
	WRITE_ONCE(dispatch_config.ring->poisoned, true);
	lya_tc_wait_poison(&waiters);
}

EXCHANGE_TEXT void lya_tc_exchange_stop(void)
{
	mutex_lock(&exchange_lock);
	if (exchange_bound)
		exchange_stop_locked();
	mutex_unlock(&exchange_lock);
}

static EXCHANGE_TEXT unsigned long long queue_bitmap(const struct lya_tc_queue *queue,
						     unsigned int offset)
{
	/* The queue is page-aligned and all three wire fields align to eight bytes. */
	const __u64 *word = (const __u64 *)((const unsigned char *)queue + offset);

	return READ_ONCE(*word);
}

EXCHANGE_TEXT void lya_tc_exchange_log_queue(void)
{
	const struct lya_tc_queue *queue;

	if (!smp_load_acquire(&exchange_bound))
		return;
	queue = dispatch_config.ring->queue;
	/* Diagnostics may run after transport failure. These are independent
	 * samples, with no write to the shared lock or any queue data.
	 */
	pr_info_ratelimited("TrustedCore queue in=%#llx doing=%#llx out=%#llx\n",
			    queue_bitmap(queue, __builtin_offsetof(struct lya_tc_queue, in_bitmap)),
			    queue_bitmap(queue, __builtin_offsetof(struct lya_tc_queue, doing_bitmap)),
			    queue_bitmap(queue, __builtin_offsetof(struct lya_tc_queue, out_bitmap)));
}

EXCHANGE_TEXT int lya_tc_exchange_request_dump(void)
{
	int ret;

	mutex_lock(&exchange_lock);
	if (!exchange_bound)
		ret = -ENODEV;
	else if (exchange_poisoned || READ_ONCE(dispatch_config.ring->poisoned))
		ret = -EIO;
	else {
		ret = lya_tc_smc_request_dump(&dispatch_config.smc_io);
		if (ret == -EIO)
			exchange_stop_locked();
	}
	mutex_unlock(&exchange_lock);
	return ret;
}

EXCHANGE_TEXT int lya_tc_exchange_prepare_session(struct lya_tc_session *session,
	void *wire, unsigned int bytes)
{
	struct lya_tc_crypto_io crypto;

	if (!smp_load_acquire(&exchange_bound))
		return -ENODEV;
	if (READ_ONCE(exchange_poisoned))
		return -EIO;
	lya_tc_crypto_native_init(&crypto);
	return lya_tc_session_get_request(session, &crypto, wire, bytes);
}

EXCHANGE_TEXT int lya_tc_exchange_complete_session(struct lya_tc_session *session,
	const void *wire, unsigned int bytes)
{
	struct lya_tc_crypto_io crypto;
	int ret;

	if (!smp_load_acquire(&exchange_bound))
		return -ENODEV;
	if (READ_ONCE(exchange_poisoned)) {
		lya_tc_session_clear(session);
		return -EIO;
	}
	lya_tc_crypto_native_init(&crypto);
	ret = lya_tc_session_get_response(session, &crypto, exchange_boot, wire, bytes);
	if (!ret && READ_ONCE(exchange_poisoned)) {
		lya_tc_session_clear(session);
		return -EIO;
	}
	return ret;
}

static EXCHANGE_TEXT bool resume_matches(const struct lya_tc_exchange_slot *slot,
	const struct lya_tc_command *wire, const struct lya_tc_exchange_buffers *buffers)
{
	const struct lya_tc_dispatch *d = &slot->dispatch;

	return slot->caller == current && !slot->running &&
		d->phase == LYA_TC_DISPATCH_PENDING &&
		wire->event_nr == d->index && wire->cmd_id == d->request.cmd_id &&
		wire->dev_file_id == d->request.dev_file_id &&
		wire->agent_id == d->request.agent_id &&
		wire->context_id == d->response.context_id &&
		wire->uuid_phys == d->request.uuid_phys &&
		wire->uuid_h_phys == d->request.uuid_h_phys &&
		buffers->token == slot->auth.token &&
		buffers->token_phys == slot->auth.token_phys &&
		!memcmp(buffers->uuid, slot->uuid, sizeof(slot->uuid)) &&
		(slot->uuid[0] || !memcmp(buffers->scrambling, slot->session.info.scrambling,
					 sizeof(slot->session.info.scrambling)));
}

static EXCHANGE_TEXT bool control_fields_match(const struct lya_tc_command *wire,
	const struct lya_tc_exchange_buffers *buffers, bool resume)
{
	bool global = buffers->uuid[0] == 1;
	/* Installed GLOBAL_CMD_ID_REGISTER_AGENT and UNREGISTER_AGENT. */
	bool agent_control = global && (wire->cmd_id == 6 || wire->cmd_id == 7);

	if (agent_control != !!wire->agent_id)
		return false;
	/* Installed GLOBAL_CMD_ID_ADJUST_TIME carries input milliseconds here. */
	return resume || !wire->ret_val ||
		(global && wire->cmd_id == 0x12 && wire->ret_val < 1000);
}

EXCHANGE_TEXT int lya_tc_exchange_mailbox_command(struct lya_tc_command *wire,
	const struct mb_cmd_pack *pack, const struct lya_tc_exchange_buffers *buffers,
	bool resume)
{
	struct lya_tc_exchange_slot *slot = NULL, *available = NULL;
	struct task_struct *caller = NULL;
	struct lya_tc_dispatch *d;
	unsigned int i;
	int ret;

	if (!wire || !pack)
		return -EINVAL;

	mutex_lock(&exchange_lock);
	if (!exchange_bound) {
		ret = resume ? -EOWNERDEAD : -ENODEV;
		goto unlock;
	}
	if (exchange_poisoned) {
		ret = resume ? -EOWNERDEAD : -EIO;
		goto unlock;
	}
	if (!buffers || !buffers->uuid || buffers->uuid[0] > 1 ||
	    !buffers->uuid_phys || buffers->uuid_phys != ((u64)wire->uuid_h_phys << 32 | wire->uuid_phys) ||
	    buffers->token_phys != ((u64)wire->token_h_phys << 32 | wire->token_phys) ||
	    (buffers->token_phys && !buffers->token) ||
	    (!buffers->uuid[0] && (!buffers->token_phys || !buffers->scrambling)) ||
	    !control_fields_match(wire, buffers, resume)) {
		if (resume)
			goto uncertain;
		ret = -EACCES;
		goto unlock;
	}
	for (i = 0; i < LYA_TC_MAX_COMMANDS; i++) {
		if (slots[i].pack == pack) {
			slot = &slots[i];
			break;
		}
		if (!slots[i].pack && !available)
			available = &slots[i];
	}

	if (resume) {
		if (!slot || !resume_matches(slot, wire, buffers))
			goto uncertain;
	} else {
		if (slot)
			goto uncertain;
		if (!available) {
			ret = -ENOSPC;
			goto unlock;
		}
		slot = available;
		ret = lya_tc_wait_attach(&waiters, current->pid, &slot->wait);
		if (ret)
			goto unlock;
		slot->pack = pack;
		slot->caller = current;
		get_task_struct(slot->caller);
		slot->dispatch = dispatch_config;
		memcpy(slot->uuid, buffers->uuid, sizeof(slot->uuid));
		if (!slot->uuid[0]) {
			slot->session.phase = LYA_TC_SESSION_KEYS_READY;
			memcpy(slot->session.info.scrambling, buffers->scrambling,
			       sizeof(slot->session.info.scrambling));
		}
		slot->auth = (struct lya_tc_auth) {
			.session = &slot->session,
			.uuid = slot->uuid, .uuid_bytes = sizeof(slot->uuid),
			.token = buffers->token,
			.token_bytes = buffers->token ? LYA_TC_TOKEN_BYTES : 0,
			.uuid_phys = buffers->uuid_phys, .token_phys = buffers->token_phys,
			.dev_file_id = wire->dev_file_id, .context_id = wire->context_id,
		};
	}
	slot->wait_deadline = jiffies + msecs_to_jiffies(wait_timeout_ms);
	slot->running = true;
	d = &slot->dispatch;
	mutex_unlock(&exchange_lock);

	/* Wait and agent callbacks can need other submissions and notifications. */
	if (resume)
		ret = lya_tc_dispatch_resume(d, dispatch_budget, secure_entry_budget);
	else
		ret = lya_tc_dispatch_start(d, wire, current->pid,
			dispatch_budget, secure_entry_budget);

	mutex_lock(&exchange_lock);
	slot->running = false;
	if (d->phase == LYA_TC_DISPATCH_POISONED) {
		pr_err_ratelimited("TrustedCore command %#x lost transport: %d (published=%u power=%u status=%#llx)\n",
				  wire->cmd_id, ret, d->published, d->power_held,
				  (unsigned long long)d->wire_status);
		goto uncertain;
	}
	if (ret == -EINPROGRESS && d->phase == LYA_TC_DISPATCH_PENDING) {
		*wire = d->response;
		ret = 0;
		goto unlock;
	}
	if (resume && d->phase != LYA_TC_DISPATCH_DONE)
		goto uncertain;
	if (lya_tc_wait_detach(&slot->wait))
		goto uncertain;
	if (!ret) {
		*wire = d->response;
		wire->operation_phys = d->request.operation_phys;
		wire->operation_h_phys = d->request.operation_h_phys;
	}
	caller = slot->caller;
	lya_tc_session_clear(&slot->session);
	memset(slot, 0, sizeof(*slot));
	goto unlock;

uncertain:
	WRITE_ONCE(exchange_poisoned, true);
	lya_tc_wait_poison(&waiters);
	ret = -EOWNERDEAD;
unlock:
	mutex_unlock(&exchange_lock);
	if (caller)
		put_task_struct(caller);
	return ret;
}
