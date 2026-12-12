/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_SESSION_H
#define LYA_TRUSTEDCORE_SESSION_H
#include "lya-trustedcore-bootstrap.h"
#include "lya-trustedcore-crypto.h"

#define LYA_TC_SESSION_PAYLOAD_BYTES 60U
#define LYA_TC_SESSION_PLAIN_BYTES 96U
#define LYA_TC_SESSION_WIRE_BYTES 112U

struct lya_tc_encryption_head {
	__u8 magic[16];
	__u32 crc;
	__u32 payload_len;
};
struct lya_tc_session_params {
	struct lya_tc_encryption_head head;
	union {
		struct { __u32 challenge_word; } ree2tee;
		struct {
			__u32 scrambling[3];
			struct lya_tc_root_crypto crypto_info;
		} tee2ree;
	} payload;
};
struct lya_tc_session_info {
	__u32 challenge_word;
	__u32 scrambling[3];
	struct lya_tc_root_crypto crypto_info;
};
enum lya_tc_session_phase {
	LYA_TC_SESSION_NEW,
	LYA_TC_SESSION_WAITING,
	LYA_TC_SESSION_KEYS_READY,
	LYA_TC_SESSION_POISONED,
};
/* Per-session, zero initialized, caller-serialized kernel-private storage.
 * KEYS_READY means only the vendor response format has passed validation.
 * It does not mean a TA is open or a caller is authorized. CRC is not a MAC.
 * The transport must match this state to the correct command/session and
 * complete the CFC, token, identity and lifetime protocols independently.
 */
struct lya_tc_session {
	enum lya_tc_session_phase phase;
	struct lya_tc_session_info info;
};
int lya_tc_session_get_request(struct lya_tc_session *, const struct lya_tc_crypto_io *,
		void *, unsigned int);
int lya_tc_session_get_response(struct lya_tc_session *, const struct lya_tc_crypto_io *,
		const struct lya_tc_bootstrap *, const void *, unsigned int);
int lya_tc_session_open_params(const struct lya_tc_session *, const struct lya_tc_crypto_io *,
		void *, unsigned int);
void lya_tc_session_clear(struct lya_tc_session *);

_Static_assert(sizeof(struct lya_tc_encryption_head) == 24, "TrustedCore encryption header");
_Static_assert(sizeof(struct lya_tc_session_params) == 84, "TrustedCore session parameters");
_Static_assert(__builtin_offsetof(struct lya_tc_session_params, payload) == 24,
	       "TrustedCore session payload offset");
_Static_assert(sizeof(struct lya_tc_session_info) == 64, "TrustedCore session info");
#endif
