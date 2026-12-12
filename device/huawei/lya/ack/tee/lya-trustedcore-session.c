// SPDX-License-Identifier: GPL-2.0-only
#include <linux/crc32.h>
#include <linux/errno.h>
#include <linux/string.h>
#include "lya-trustedcore-session.h"

#define SESSION_TEXT __attribute__((section(".cfc.text")))
static const unsigned char session_magic[] = "Trusted-magic";

SESSION_TEXT void lya_tc_session_clear(struct lya_tc_session *s)
{
	if (s)
		memzero_explicit(s, sizeof(*s));
}

SESSION_TEXT int lya_tc_session_get_request(struct lya_tc_session *s,
		const struct lya_tc_crypto_io *io, void *wire, unsigned int bytes)
{
	__u32 challenge = 0;
	int ret;

	if (!s || !io || !io->random || !wire || bytes != LYA_TC_SESSION_WIRE_BYTES)
		return -EINVAL;
	if (s->phase != LYA_TC_SESSION_NEW)
		return -EBUSY;
	ret = io->random(io->context, &challenge, sizeof(challenge));
	if (!ret && !challenge)
		ret = -EFAULT;
	if (!ret) {
		/* GET_SESSION_SECURE_PARAMS sends the challenge in plaintext. Its
		 * response uses the root key, OPEN_SESSION later uses the session key.
		 */
		memset(wire, 0, bytes);
		memcpy((unsigned char *)wire + __builtin_offsetof(struct lya_tc_session_params, payload),
		       &challenge, sizeof(challenge));
		s->info.challenge_word = challenge;
		s->phase = LYA_TC_SESSION_WAITING;
	}
	memzero_explicit(&challenge, sizeof(challenge));
	return ret;
}

SESSION_TEXT int lya_tc_session_get_response(struct lya_tc_session *s,
		const struct lya_tc_crypto_io *io, const struct lya_tc_bootstrap *boot,
		const void *wire, unsigned int bytes)
{
	unsigned char plain[LYA_TC_SESSION_PLAIN_BYTES] = { 0 };
	struct lya_tc_session_params params;
	int ret;

	if (!s || !io || !boot || !wire || bytes != LYA_TC_SESSION_WIRE_BYTES)
		return -EINVAL;
	if (s->phase != LYA_TC_SESSION_WAITING)
		return -EBUSY;
	if (boot->phase != LYA_TC_BOOT_READY || !boot->cfc_enabled) {
		ret = -EACCES;
		goto out;
	}
	ret = lya_tc_crypto_session(io, wire, bytes, plain, sizeof(plain), boot->root.key, NULL, false);
	if (ret)
		goto out;
	memcpy(&params, plain, sizeof(params));
	/* Match the original NUL-inclusive magic comparison. The remaining two
	 * magic bytes and trailing padding are not checked by the vendor helper.
	 * The reply contains scrambling/key material, not an echoed challenge.
	 */
	if (memcmp(params.head.magic, session_magic, sizeof(session_magic)) ||
	    params.head.payload_len != sizeof(params.payload) ||
	    params.head.crc != crc32_le(0, (const unsigned char *)&params.payload, sizeof(params.payload))) {
		ret = -EBADMSG;
		goto out;
	}
	memcpy(s->info.scrambling, params.payload.tee2ree.scrambling, sizeof(s->info.scrambling));
	memcpy(&s->info.crypto_info, &params.payload.tee2ree.crypto_info, sizeof(s->info.crypto_info));
	s->phase = LYA_TC_SESSION_KEYS_READY;
out:
	memzero_explicit(&params, sizeof(params));
	memzero_explicit(plain, sizeof(plain));
	if (ret) {
		lya_tc_session_clear(s);
		s->phase = LYA_TC_SESSION_POISONED;
	}
	return ret;
}

SESSION_TEXT int lya_tc_session_open_params(const struct lya_tc_session *s,
		const struct lya_tc_crypto_io *io, void *wire, unsigned int bytes)
{
	struct lya_tc_session_params params = { 0 };
	unsigned char plain[LYA_TC_SESSION_PLAIN_BYTES] = { 0 };
	unsigned char cipher[LYA_TC_SESSION_WIRE_BYTES] = { 0 };
	int ret;

	if (!s || !io || !wire || bytes != sizeof(cipher))
		return -EINVAL;
	if (s->phase != LYA_TC_SESSION_KEYS_READY)
		return -EACCES;
	params.payload.ree2tee.challenge_word = s->info.challenge_word;
	memcpy(params.head.magic, session_magic, sizeof(session_magic));
	params.head.payload_len = sizeof(params.payload);
	params.head.crc = crc32_le(0, (const unsigned char *)&params.payload, sizeof(params.payload));
	memcpy(plain, &params, sizeof(params));
	ret = lya_tc_crypto_pad(plain, sizeof(plain), sizeof(params));
	if (!ret)
		ret = lya_tc_crypto_session(io, plain, sizeof(plain), cipher, sizeof(cipher),
					  s->info.crypto_info.key, NULL, true);
	if (!ret)
		memcpy(wire, cipher, sizeof(cipher));
	memzero_explicit(cipher, sizeof(cipher));
	memzero_explicit(plain, sizeof(plain));
	memzero_explicit(&params, sizeof(params));
	return ret;
}
