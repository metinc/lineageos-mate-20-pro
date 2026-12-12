// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/jiffies.h>
#include <linux/string.h>
#include "lya-trustedcore-agent.h"

#define AGENT_TEXT __attribute__((section(".cfc.text")))

AGENT_TEXT int lya_tc_agents_init(struct lya_tc_agents *s, struct lya_tc_mailbox_native *pool,
		const struct lya_tc_agent_io *io)
{
	unsigned int i;

	if (!s || !pool || !pool->initialized || pool->pool.phase != LYA_TC_MAILBOX_READY || !io ||
	    !io->authorize || !io->verify_request || !io->sync || !io->submit || !io->fault)
		return -EINVAL;
	if (s->initialized)
		return -EBUSY;
	mutex_init(&s->lock);
	for (i = 0; i < LYA_TC_AGENT_MAX; i++) {
		mutex_init(&s->agents[i].lock);
		mutex_init(&s->agents[i].work_lock);
		init_waitqueue_head(&s->agents[i].request_wq);
		init_waitqueue_head(&s->agents[i].response_wq);
	}
	s->pool = pool;
	s->io = *io;
	WRITE_ONCE(s->initialized, true);
	return 0;
}
AGENT_TEXT void lya_tc_agents_poison(struct lya_tc_agents *s, int error)
{
	unsigned int i;
	bool first = false;

	if (!s || !READ_ONCE(s->initialized))
		return;
	mutex_lock(&s->lock);
	if (!s->poisoned) {
		WRITE_ONCE(s->poisoned, true);
		first = true;
		for (i = 0; i < LYA_TC_AGENT_MAX; i++) {
			struct lya_tc_agent *a = &s->agents[i];
			mutex_lock(&a->lock);
			if (a->phase != LYA_TC_AGENT_NEW && a->phase != LYA_TC_AGENT_DEAD)
				WRITE_ONCE(a->phase, LYA_TC_AGENT_POISONED);
			mutex_unlock(&a->lock);
			wake_up_all(&a->request_wq);
			wake_up_all(&a->response_wq);
		}
		mutex_lock(&s->pool->lock);
		lya_tc_mailbox_poison(&s->pool->pool);
		mutex_unlock(&s->pool->lock);
	}
	mutex_unlock(&s->lock);
	if (first)
		s->io.fault(s->io.context, error ? error : -EIO);
}
static AGENT_TEXT struct lya_tc_agent *lya_tc_agent_find(struct lya_tc_agents *s, __u32 id)
{
	struct lya_tc_agent *a = NULL;
	unsigned int i;

	mutex_lock(&s->lock);
	for (i = 0; !s->poisoned && i < LYA_TC_AGENT_MAX; i++)
		if (s->agents[i].id == id) {
			a = &s->agents[i];
			break;
		}
	mutex_unlock(&s->lock);
	return a; /* Stable boot-lifetime storage, never recycled after publication. */
}
static AGENT_TEXT bool lya_tc_agent_valid(struct lya_tc_agents *s, __u32 id)
{
	return s && READ_ONCE(s->initialized) && id;
}
static AGENT_TEXT bool lya_tc_agent_timeout(unsigned int ms)
{
	return ms && ms <= 60000;
}
static AGENT_TEXT void lya_tc_agent_wire(struct lya_tc_mailbox_descriptor *d, __u64 descriptor,
		__u64 buffer, unsigned int bytes, __u32 id, bool unregister)
{
	d->uuid[0] = 1;
	d->operation.param_types = 0x11;
	d->operation.params[0].value.a = buffer;
	d->operation.params[0].value.b = buffer >> 32;
	d->operation.params[1].value.a = unregister ? 4096 : bytes;
	d->command.uuid_phys = descriptor;
	d->command.uuid_h_phys = descriptor >> 32;
	d->command.cmd_id = unregister ? 7 : 6;
	d->command.agent_id = id;
	d->command.operation_phys = descriptor + __builtin_offsetof(struct lya_tc_mailbox_descriptor, operation);
	d->command.operation_h_phys = (descriptor + __builtin_offsetof(struct lya_tc_mailbox_descriptor, operation)) >> 32;
}
/* Called with agent.lock held. No callback runs while pool.lock is held. */
static AGENT_TEXT int lya_tc_agent_descriptor(struct lya_tc_agents *s, struct lya_tc_agent *a,
		bool unregister, struct lya_tc_mailbox_descriptor **descriptor, bool *pinned)
{
	struct lya_tc_mailbox *pool = &s->pool->pool;
	void *buffer, *d;
	__u64 bp, dp;
	int ret;
	bool allocated = false;

	*pinned = false;
	mutex_lock(&s->pool->lock);
	ret = lya_tc_mailbox_address(pool, &a->buffer, &buffer, &bp);
	if (!ret && !unregister && pool->firmware_owned[a->buffer.offset / 4096])
		ret = -EBUSY;
	if (!ret) {
		ret = lya_tc_mailbox_alloc(pool, 4096, &a->descriptor);
		allocated = !ret;
	}
	if (!ret)
		ret = lya_tc_mailbox_address(pool, &a->descriptor, &d, &dp);
	if (!ret) {
		lya_tc_agent_wire(d, dp, bp, a->bytes, a->id, unregister);
		if (!unregister) {
			ret = lya_tc_mailbox_submit(pool, &a->buffer);
			*pinned = !ret;
		}
		if (!ret)
			ret = lya_tc_mailbox_submit(pool, &a->descriptor);
		if (!ret) {
			*pinned = true;
			*descriptor = d;
		}
	}
	if (ret && allocated && !*pinned && lya_tc_mailbox_free(pool, &a->descriptor))
		*pinned = true;
	mutex_unlock(&s->pool->lock);
	return ret;
}
static AGENT_TEXT int lya_tc_agent_submit(struct lya_tc_agents *s, struct lya_tc_agent *a,
		struct lya_tc_mailbox_descriptor *d, bool unregister)
{
	int ret = READ_ONCE(s->poisoned) ? -EIO : unregister ? 0 : s->io.sync(s->io.context, &a->buffer, true);

	if (!ret)
		ret = s->io.sync(s->io.context, &a->descriptor, true);
	if (!ret)
		ret = READ_ONCE(s->poisoned) ? -EIO : s->io.submit(s->io.context, &d->command);
	if (!ret) {
		mutex_lock(&s->pool->lock);
		ret = lya_tc_mailbox_complete(&s->pool->pool, &a->descriptor);
		if (!ret)
			ret = lya_tc_mailbox_free(&s->pool->pool, &a->descriptor);
		if (!ret && unregister)
			ret = lya_tc_mailbox_complete(&s->pool->pool, &a->buffer);
		mutex_unlock(&s->pool->lock);
	}
	if (ret)
		lya_tc_agents_poison(s, ret);
	return ret;
}
AGENT_TEXT int lya_tc_agent_register(struct lya_tc_agents *s, __u64 owner, __u32 id,
		const struct lya_tc_mailbox_handle *buffer, unsigned int bytes)
{
	struct lya_tc_agent *a = NULL;
	struct lya_tc_mailbox_descriptor *d = NULL;
	unsigned int i;
	int ret;
	bool pinned = false;

	if (!lya_tc_agent_valid(s, id) || !owner || !buffer || !bytes || bytes % 4096 ||
	    bytes > LYA_TC_MAILBOX_BYTES || buffer->pages > LYA_TC_MAILBOX_PAGES || bytes > buffer->pages * 4096)
		return -EINVAL;
	ret = s->io.authorize(s->io.context, owner, id, LYA_TC_AGENT_REGISTER);
	if (ret)
		return ret;
	mutex_lock(&s->lock);
	ret = s->poisoned ? -EIO : 0;
	for (i = 0; !ret && i < LYA_TC_AGENT_MAX; i++) {
		if (s->agents[i].id == id)
			ret = -EEXIST;
		if (!s->agents[i].id && !a)
			a = &s->agents[i];
	}
	if (!ret && !a)
		ret = -ENOSPC;
	if (!ret) {
		mutex_lock(&a->lock);
		a->id = id;
		a->owner = owner;
		a->buffer = *buffer;
		a->bytes = bytes;
		WRITE_ONCE(a->phase, LYA_TC_AGENT_REGISTERING);
		mutex_unlock(&a->lock);
	}
	mutex_unlock(&s->lock);
	if (ret)
		return ret;
	mutex_lock(&a->lock);
	ret = a->phase == LYA_TC_AGENT_REGISTERING ? lya_tc_agent_descriptor(s, a, false, &d, &pinned) : -EIO;
	if (a->phase != LYA_TC_AGENT_REGISTERING)
		pinned = true;
	mutex_unlock(&a->lock);
	if (ret) {
		if (pinned)
			lya_tc_agents_poison(s, ret);
		else {
			mutex_lock(&s->lock);
			mutex_lock(&a->lock);
			if (a->phase == LYA_TC_AGENT_REGISTERING) {
				a->id = 0;
				a->owner = 0;
				WRITE_ONCE(a->phase, LYA_TC_AGENT_NEW);
			}
			mutex_unlock(&a->lock);
			mutex_unlock(&s->lock);
		}
		return ret;
	}
	ret = lya_tc_agent_submit(s, a, d, false);
	mutex_lock(&a->lock);
	if (!ret && a->phase == LYA_TC_AGENT_REGISTERING)
		WRITE_ONCE(a->phase, LYA_TC_AGENT_IDLE);
	else if (!ret)
		ret = -EIO;
	mutex_unlock(&a->lock);
	return ret;
}
static AGENT_TEXT int lya_tc_agent_process_one(struct lya_tc_agents *s,
		struct lya_tc_agent *a, const struct lya_tc_command *cmd, unsigned int timeout)
{
	int ret;
	long waited;

	mutex_lock(&a->lock);
	ret = a->phase == LYA_TC_AGENT_IDLE ? 0 : a->phase == LYA_TC_AGENT_POISONED ? -EIO : -EBUSY;
	if (!ret && a->sequence == ~0ULL)
		ret = -EOVERFLOW;
	if (!ret) {
		a->sequence++;
		a->request = *cmd;
		WRITE_ONCE(a->phase, LYA_TC_AGENT_INCOMING);
	}
	mutex_unlock(&a->lock);
	if (ret)
		return ret;
	ret = s->io.verify_request(s->io.context, a->owner, a->id, cmd);
	if (!ret)
		ret = s->io.sync(s->io.context, &a->buffer, false);
	if (ret) {
		lya_tc_agents_poison(s, ret);
		return ret;
	}
	mutex_lock(&a->lock);
	if (a->phase == LYA_TC_AGENT_INCOMING)
		WRITE_ONCE(a->phase, LYA_TC_AGENT_REQUESTED);
	else
		ret = -EIO;
	mutex_unlock(&a->lock);
	if (ret)
		return ret;
	wake_up_all(&a->request_wq);
	waited = wait_event_timeout(a->response_wq,
		READ_ONCE(a->phase) == LYA_TC_AGENT_RESPONDED || READ_ONCE(a->phase) == LYA_TC_AGENT_POISONED,
		msecs_to_jiffies(timeout));
	mutex_lock(&a->lock);
	ret = a->phase == LYA_TC_AGENT_RESPONDED ? 0 : !waited ? -ETIMEDOUT : -EIO;
	if (!ret)
		WRITE_ONCE(a->phase, LYA_TC_AGENT_IDLE);
	mutex_unlock(&a->lock);
	if (ret)
		lya_tc_agents_poison(s, ret);
	return ret;
}
AGENT_TEXT int lya_tc_agent_process(struct lya_tc_agents *s, const struct lya_tc_command *cmd, unsigned int timeout)
{
	struct lya_tc_agent *a;
	int ret;

	if (!cmd || !lya_tc_agent_valid(s, cmd->agent_id) || !lya_tc_agent_timeout(timeout))
		return -EINVAL;
	a = lya_tc_agent_find(s, cmd->agent_id);
	if (!a)
		return READ_ONCE(s->poisoned) ? -EIO : -ENOENT;
	mutex_lock(&a->lock);
	ret = a->id != cmd->agent_id ? -ESTALE : a->phase == LYA_TC_AGENT_POISONED ? -EIO :
		a->phase < LYA_TC_AGENT_IDLE || a->phase >= LYA_TC_AGENT_UNREGISTERING ? -EBUSY : 0;
	if (!ret && a->rpc_users == ~0U)
		ret = -EOVERFLOW;
	if (!ret)
		a->rpc_users++;
	mutex_unlock(&a->lock);
	if (ret)
		return ret;
	mutex_lock(&a->work_lock);
	ret = lya_tc_agent_process_one(s, a, cmd, timeout);
	mutex_unlock(&a->work_lock);
	mutex_lock(&a->lock);
	a->rpc_users--;
	mutex_unlock(&a->lock);
	return ret;
}
AGENT_TEXT int lya_tc_agent_wait(struct lya_tc_agents *s, __u64 owner, __u32 id,
		unsigned int timeout, __u64 *ticket)
{
	struct lya_tc_agent *a;
	long waited;
	int ret;

	if (!lya_tc_agent_valid(s, id) || !owner || !ticket || !lya_tc_agent_timeout(timeout))
		return -EINVAL;
	ret = s->io.authorize(s->io.context, owner, id, LYA_TC_AGENT_WAIT);
	if (ret)
		return ret;
	a = lya_tc_agent_find(s, id);
	if (!a)
		return READ_ONCE(s->poisoned) ? -EIO : -ENOENT;
	mutex_lock(&a->lock);
	ret = a->id != id ? -ENOENT : a->owner != owner ? -EACCES :
		a->phase == LYA_TC_AGENT_POISONED ? -EIO :
		a->phase == LYA_TC_AGENT_NEW || a->phase == LYA_TC_AGENT_REGISTERING ? -EAGAIN :
		a->phase == LYA_TC_AGENT_UNREGISTERING || a->phase == LYA_TC_AGENT_DEAD ? -ESHUTDOWN :
		a->waiting || a->phase == LYA_TC_AGENT_CLAIMED || a->phase == LYA_TC_AGENT_RESPONDING ? -EBUSY : 0;
	if (!ret)
		a->waiting = true;
	mutex_unlock(&a->lock);
	if (ret)
		return ret;
	waited = wait_event_interruptible_timeout(a->request_wq,
		READ_ONCE(a->phase) == LYA_TC_AGENT_REQUESTED || READ_ONCE(a->phase) == LYA_TC_AGENT_POISONED ||
		READ_ONCE(a->phase) == LYA_TC_AGENT_DEAD, msecs_to_jiffies(timeout));
	mutex_lock(&a->lock);
	a->waiting = false;
	ret = waited < 0 ? waited : a->phase == LYA_TC_AGENT_POISONED ? -EIO : a->phase == LYA_TC_AGENT_DEAD ? -ESHUTDOWN :
		a->phase == LYA_TC_AGENT_REQUESTED ? 0 : !waited ? -ETIMEDOUT : -EBUSY;
	if (!ret) {
		*ticket = a->sequence;
		WRITE_ONCE(a->phase, LYA_TC_AGENT_CLAIMED);
	}
	mutex_unlock(&a->lock);
	return ret;
}
AGENT_TEXT int lya_tc_agent_respond(struct lya_tc_agents *s, __u64 owner, __u32 id, __u64 ticket)
{
	struct lya_tc_agent *a;
	int ret;

	if (!lya_tc_agent_valid(s, id) || !owner || !ticket)
		return -EINVAL;
	ret = s->io.authorize(s->io.context, owner, id, LYA_TC_AGENT_RESPOND);
	if (ret)
		return ret;
	a = lya_tc_agent_find(s, id);
	if (!a)
		return READ_ONCE(s->poisoned) ? -EIO : -ENOENT;
	mutex_lock(&a->lock);
	ret = a->id != id ? -ESTALE : a->owner != owner ? -EACCES : a->phase == LYA_TC_AGENT_POISONED ? -EIO :
		a->phase != LYA_TC_AGENT_CLAIMED || a->sequence != ticket ? -ESTALE : 0;
	if (!ret)
		WRITE_ONCE(a->phase, LYA_TC_AGENT_RESPONDING);
	mutex_unlock(&a->lock);
	if (ret)
		return ret;
	ret = s->io.sync(s->io.context, &a->buffer, true);
	if (ret) {
		lya_tc_agents_poison(s, ret);
		return ret;
	}
	mutex_lock(&a->lock);
	if (a->phase == LYA_TC_AGENT_RESPONDING)
		WRITE_ONCE(a->phase, LYA_TC_AGENT_RESPONDED);
	else
		ret = -EIO;
	mutex_unlock(&a->lock);
	if (!ret)
		wake_up_all(&a->response_wq);
	return ret;
}
AGENT_TEXT int lya_tc_agent_unregister(struct lya_tc_agents *s, __u64 owner, __u32 id)
{
	struct lya_tc_agent *a;
	struct lya_tc_mailbox_descriptor *d = NULL;
	int ret;
	bool preparing = false, pinned = false;

	if (!lya_tc_agent_valid(s, id) || !owner)
		return -EINVAL;
	if (id == LYA_TC_AGENT_FS || id == LYA_TC_AGENT_MISC || id == LYA_TC_AGENT_SOCKET ||
	    id == LYA_TC_AGENT_RPMB || id == LYA_TC_AGENT_TUI)
		return -EPERM;
	ret = s->io.authorize(s->io.context, owner, id, LYA_TC_AGENT_UNREGISTER);
	if (ret)
		return ret;
	a = lya_tc_agent_find(s, id);
	if (!a)
		return READ_ONCE(s->poisoned) ? -EIO : -ENOENT;
	mutex_lock(&a->lock);
	ret = a->id != id ? -ESTALE : a->owner != owner ? -EACCES : a->phase == LYA_TC_AGENT_POISONED ? -EIO :
		a->phase != LYA_TC_AGENT_IDLE || a->rpc_users ? -EBUSY : 0;
	if (!ret) {
		preparing = true;
		WRITE_ONCE(a->phase, LYA_TC_AGENT_UNREGISTERING);
		ret = lya_tc_agent_descriptor(s, a, true, &d, &pinned);
	}
	mutex_unlock(&a->lock);
	if (ret) {
		if (preparing && pinned)
			lya_tc_agents_poison(s, ret);
		else if (preparing) {
			mutex_lock(&a->lock);
			if (a->phase == LYA_TC_AGENT_UNREGISTERING)
				WRITE_ONCE(a->phase, LYA_TC_AGENT_IDLE);
			mutex_unlock(&a->lock);
		}
		return ret;
	}
	ret = lya_tc_agent_submit(s, a, d, true);
	mutex_lock(&a->lock);
	if (!ret && a->phase == LYA_TC_AGENT_UNREGISTERING)
		WRITE_ONCE(a->phase, LYA_TC_AGENT_DEAD);
	else if (!ret)
		ret = -EIO;
	mutex_unlock(&a->lock);
	wake_up_all(&a->request_wq);
	return ret;
}
