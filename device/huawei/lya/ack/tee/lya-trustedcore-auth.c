// SPDX-License-Identifier: GPL-2.0-only
#include <linux/crc32.h>
#include <linux/errno.h>
#include <linux/string.h>
#include "lya-trustedcore-command-auth.h"
#define AUTH_TEXT __attribute__((section(".cfc.text")))

static AUTH_TEXT bool lya_tc_auth_agent(__u32 id)
{
	return id == 0x2dcb || id == 0x2dcc || id == 0x2dcd;
}
static AUTH_TEXT int lya_tc_auth_match(const struct lya_tc_auth *a, const struct lya_tc_command *c, bool token)
{
	__u64 uuid_phys, token_phys;

	if (!a || !c || !a->uuid || a->uuid_bytes != 17 || !a->uuid_phys)
		return -EINVAL;
	uuid_phys = ((__u64)c->uuid_h_phys << 32) | c->uuid_phys;
	token_phys = ((__u64)c->token_h_phys << 32) | c->token_phys;
	if (uuid_phys != a->uuid_phys || c->dev_file_id != a->dev_file_id || c->context_id != a->context_id)
		return -EACCES;
	if (a->uuid[0] != 1 && (!a->session || a->session->phase != LYA_TC_SESSION_KEYS_READY))
		return -EACCES;
	if (token && (!a->token || a->token_bytes != LYA_TC_TOKEN_BYTES || !a->token_phys || token_phys != a->token_phys))
		return -EACCES;
	return 0;
}
static AUTH_TEXT void lya_tc_auth_counter(const struct lya_tc_auth *a, bool increment)
{
	__u8 plain[8];
	__u64 value;
	const __u8 *key = (const __u8 *)a->session->info.scrambling;
	unsigned int i;

	for (i = 0; i < sizeof(plain); i++)
		plain[i] = a->token[32 + i] ^ key[i % 4];
	memcpy(&value, plain, sizeof(value));
	value = increment ? value + 1 : value - 1; /* Original unsigned wrap. */
	memcpy(plain, &value, sizeof(value));
	for (i = 0; i < sizeof(plain); i++)
		a->token[32 + i] = plain[i] ^ key[i % 4];
	memzero_explicit(plain, sizeof(plain));
	memzero_explicit(&value, sizeof(value));
}
AUTH_TEXT int lya_tc_auth_timestamp(void *context, struct lya_tc_command *c)
{
	const struct lya_tc_auth *a = context;
	unsigned int i;
	__u8 nonzero = 0;
	int ret;

	if (!a || !c)
		return -EINVAL;
	/* Agent/PENDING2 never dereference UUID, matching the vendor filter. */
	if (c->agent_id || c->ret_val == 0xffff2001U)
		return 0;
	ret = lya_tc_auth_match(a, c, false);
	if (ret || a->uuid[0] == 1)
		return ret;
	ret = lya_tc_auth_match(a, c, true);
	if (ret)
		return ret;
	for (i = 0; i < LYA_TC_TOKEN_BYTES; i++)
		nonzero |= a->token[i];
	if (!nonzero)
		return -EBADMSG;
	lya_tc_auth_counter(a, true);
	a->token[41] = LYA_TC_TOKEN_UNSYNCED;
	return 0;
}
AUTH_TEXT int lya_tc_auth_checksum(void *context, struct lya_tc_command *c)
{
	const struct lya_tc_auth *a = context;
	__u32 scrambler;
	int ret;

	if (!a || !c)
		return -EINVAL;
	if (c->agent_id || c->ret_val == 0xffff2001U)
		return 0;
	if (lya_tc_auth_agent(c->cmd_id)) {
		c->chksum = 0;
		return 0;
	}
	ret = lya_tc_auth_match(a, c, false);
	if (ret)
		return ret;
	c->chksum = 0;
	if (a->uuid[0] == 1)
		return 0;
	c->chksum = crc32_le(0, (const __u8 *)c, __builtin_offsetof(struct lya_tc_command, chksum)) ^
		a->session->info.scrambling[2];
	scrambler = a->session->info.scrambling[1];
	if (c->operation_phys || c->operation_h_phys) {
		c->operation_phys ^= scrambler;
		c->operation_h_phys ^= scrambler;
	}
	c->pid ^= scrambler;
	c->real_pid ^= scrambler;
	return 0;
}
AUTH_TEXT int lya_tc_auth_verify(const struct lya_tc_auth *a, const struct lya_tc_command *c)
{
	int ret;

	if (!a || !c || c->ret_val)
		return -EINVAL;
	if (lya_tc_auth_agent(c->cmd_id))
		return 0;
	ret = lya_tc_auth_match(a, c, false);
	if (ret)
		return ret;
	if (a->uuid[0] == 1 || c->cmd_id == 3 || c->cmd_id == 0x10 || c->agent_id)
		return 0;
	return c->chksum == (crc32_le(0, (const __u8 *)c, __builtin_offsetof(struct lya_tc_command, chksum)) ^
		a->session->info.scrambling[2]) ? 0 : -EBADMSG;
}
AUTH_TEXT int lya_tc_auth_sync(const struct lya_tc_auth *a, const struct lya_tc_command *c)
{
	int ret = lya_tc_auth_match(a, c, true);

	if (ret)
		return ret;
	if (a->uuid[0] == 1 && c->cmd_id == 2)
		return 0;
	if (a->token[41] == LYA_TC_TOKEN_SYNCED)
		return 0;
	if (a->token[41] != LYA_TC_TOKEN_UNSYNCED || !a->session || a->session->phase != LYA_TC_SESSION_KEYS_READY)
		return -EBADMSG;
	lya_tc_auth_counter(a, false);
	return 0;
}
