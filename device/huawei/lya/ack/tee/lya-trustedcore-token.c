// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/string.h>
#include "lya-trustedcore-token.h"
#define TOKEN_TEXT __attribute__((section(".cfc.text")))

TOKEN_TEXT int lya_tc_token_init(struct lya_tc_token *s, const struct lya_tc_token_io *io)
{
	if (!s || !io || !io->read_client || !io->write_client || !io->fault)
		return -EINVAL;
	if (s->initialized)
		return -EBUSY;
	mutex_init(&s->lock);
	s->io = *io;
	s->initialized = true;
	return 0;
}
static TOKEN_TEXT int lya_tc_token_view(const struct lya_tc_auth *a, const struct lya_tc_command *c)
{
	if (!a || !c || !a->uuid || a->uuid_bytes != 17 || !a->token || a->token_bytes != LYA_TC_TOKEN_BYTES ||
	    !a->uuid_phys || !a->token_phys || !a->session || a->session->phase != LYA_TC_SESSION_KEYS_READY)
		return -EINVAL;
	if (c->agent_id || c->ret_val == 0xffff2001U || c->dev_file_id != a->dev_file_id ||
	    c->context_id != a->context_id || (((__u64)c->uuid_h_phys << 32) | c->uuid_phys) != a->uuid_phys ||
	    (((__u64)c->token_h_phys << 32) | c->token_phys) != a->token_phys)
		return -EACCES;
	return 0;
}
TOKEN_TEXT int lya_tc_token_prepare(struct lya_tc_token *s, const struct lya_tc_auth *a,
		struct lya_tc_command *c, __u32 pid, __u8 kernel_api, __u8 login_setup)
{
	__u8 client[LYA_TC_TOKEN_CLIENT_BYTES] = { 0 };
	int ret;

	if (!s || !s->initialized || !pid || kernel_api > 1 || login_setup > 1)
		return -EINVAL;
	ret = lya_tc_token_view(a, c);
	if (ret)
		return ret;
	mutex_lock(&s->lock);
	ret = s->phase == LYA_TC_TOKEN_IDLE ? 0 : s->phase == LYA_TC_TOKEN_POISONED ? -EIO : -EBUSY;
	if (!ret && s->bound && (s->auth.session != a->session ||
	    s->auth.dev_file_id != a->dev_file_id || s->auth.context_id != a->context_id ||
	    memcmp(s->uuid + 1, a->uuid + 1, 16) || (a->uuid[0] == 1 && c->cmd_id == 2)))
		ret = -EACCES;
	if (!ret && a->uuid[0] == 1 && c->cmd_id != 2 && c->cmd_id != 3)
		ret = -EOPNOTSUPP;
	if (!ret && (a->uuid[0] != 1 || c->cmd_id == 3)) {
		ret = s->io.read_client(s->io.context, client, sizeof(client));
		if (!ret && memcmp(client + 16, s->persistent + 32, 8))
			ret = -ESTALE;
	}
	if (!ret) {
		memcpy(s->rollback, s->persistent, sizeof(s->rollback));
		if (a->uuid[0] != 1 || c->cmd_id == 3) {
			memcpy(s->persistent, client, 16);
			s->persistent[40] = kernel_api;
			s->persistent[41] = login_setup;
		} else
			memzero_explicit(s->persistent, sizeof(s->persistent));
		memcpy(a->token, s->persistent, sizeof(s->persistent));
		c->pid = pid;
		memcpy(s->uuid, a->uuid, sizeof(s->uuid));
		s->auth = *a;
		s->auth.uuid = s->uuid; /* private immutable UUID snapshot */
		s->request = *c;
		s->origin = LYA_TC_TOKEN_IDLE;
		s->phase = LYA_TC_TOKEN_PREPARED;
	}
	mutex_unlock(&s->lock);
	memzero_explicit(client, sizeof(client));
	return ret;
}
TOKEN_TEXT int lya_tc_token_publish(struct lya_tc_token *s)
{
	int ret;

	if (!s || !s->initialized)
		return -EINVAL;
	mutex_lock(&s->lock);
	ret = s->phase == LYA_TC_TOKEN_PREPARED ? 0 : s->phase == LYA_TC_TOKEN_POISONED ? -EIO : -EBUSY;
	if (!ret) {
		s->bound = true;
		s->phase = LYA_TC_TOKEN_PUBLISHED;
	}
	mutex_unlock(&s->lock);
	return ret;
}
TOKEN_TEXT int lya_tc_token_abort(struct lya_tc_token *s)
{
	int ret;

	if (!s || !s->initialized)
		return -EINVAL;
	mutex_lock(&s->lock);
	ret = s->phase == LYA_TC_TOKEN_PREPARED ? 0 : -EBUSY;
	if (!ret) {
		memcpy(s->persistent, s->rollback, sizeof(s->persistent));
		memzero_explicit(s->rollback, sizeof(s->rollback));
		memzero_explicit(s->auth.token, LYA_TC_TOKEN_BYTES);
		s->phase = s->origin;
	}
	mutex_unlock(&s->lock);
	return ret;
}
TOKEN_TEXT int lya_tc_token_receive(struct lya_tc_token *s, const struct lya_tc_command *c)
{
	__u8 token[LYA_TC_TOKEN_BYTES] = { 0 }, client[LYA_TC_TOKEN_CLIENT_BYTES] = { 0 };
	struct lya_tc_auth a;
	int ret;
	bool fault = false;

	if (!s || !s->initialized || !c)
		return -EINVAL;
	mutex_lock(&s->lock);
	if (s->phase != LYA_TC_TOKEN_PUBLISHED) {
		ret = s->phase == LYA_TC_TOKEN_POISONED ? -EIO : -EBUSY;
		goto out;
	}
	a = s->auth;
	/* OPEN alone can acquire a new context ID from an already verified reply. */
	if (s->uuid[0] == 1 && s->request.cmd_id == 2)
		a.context_id = c->context_id;
	ret = c->cmd_id != s->request.cmd_id ? -EPROTO : lya_tc_token_view(&a, c);
	if (!ret && !c->ret_val)
		ret = lya_tc_auth_verify(&a, c);
	if (!ret) {
		memcpy(token, a.token, sizeof(token));
		a.token = token;
		ret = lya_tc_auth_sync(&a, c);
	}
	if (!ret) {
		memzero_explicit(s->auth.token, LYA_TC_TOKEN_BYTES);
		memcpy(s->persistent, token, sizeof(token));
		memcpy(client, token, 16);
		memcpy(client + 16, token + 32, 8);
		ret = s->io.write_client(s->io.context, client, sizeof(client));
	}
	if (!ret) {
		memzero_explicit(s->persistent, 16);
		memzero_explicit(s->rollback, sizeof(s->rollback));
		s->auth.context_id = a.context_id;
		s->request = *c;
		s->phase = c->ret_val == 0xffff2000U ? LYA_TC_TOKEN_PENDING : LYA_TC_TOKEN_IDLE;
	} else {
		s->phase = LYA_TC_TOKEN_POISONED;
		fault = true;
	}
out:
	mutex_unlock(&s->lock);
	memzero_explicit(token, sizeof(token));
	memzero_explicit(client, sizeof(client));
	if (fault)
		s->io.fault(s->io.context, ret);
	return ret;
}
TOKEN_TEXT int lya_tc_token_resume(struct lya_tc_token *s)
{
	__u8 client[LYA_TC_TOKEN_CLIENT_BYTES] = { 0 };
	int ret;

	if (!s || !s->initialized)
		return -EINVAL;
	mutex_lock(&s->lock);
	ret = s->phase == LYA_TC_TOKEN_PENDING ? 0 : s->phase == LYA_TC_TOKEN_POISONED ? -EIO : -EBUSY;
	if (!ret) {
		if (s->uuid[0] != 1)
			ret = s->io.read_client(s->io.context, client, sizeof(client));
		if (!ret) {
			memcpy(s->rollback, s->persistent, sizeof(s->rollback));
			if (s->uuid[0] != 1) {
				/* Original append copies only the client half, not its timestamp. */
				memcpy(s->persistent, client, 16);
				memcpy(s->auth.token, s->persistent, sizeof(s->persistent));
			}
			s->origin = LYA_TC_TOKEN_PENDING;
			s->phase = LYA_TC_TOKEN_PREPARED;
		}
	}
	mutex_unlock(&s->lock);
	memzero_explicit(client, sizeof(client));
	return ret;
}
