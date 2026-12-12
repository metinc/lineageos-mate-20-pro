/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_CRYPTO_H
#define LYA_TRUSTEDCORE_CRYPTO_H
#include <linux/types.h>

#define LYA_TC_AES_KEY_BYTES 32
#define LYA_TC_AES_BLOCK_BYTES 16
#define LYA_TC_CRYPTO_MAX_BYTES (4U * 1024U * 1024U)

/* Internal kernel protocol, not an authorization or userspace crypto API.
 * CBC has no authentication tag: session/header validation remains mandatory.
 * Buffers must remain exclusively owned until completion. Exact in-place
 * operation is supported; partial overlap is not. The explicit IV is immutable.
 */
struct lya_tc_crypto_io {
	void *context;
	int (*random)(void *, void *, unsigned int);
	int (*cbc)(void *, void *, const void *, unsigned int,
		   const unsigned char *, const unsigned char *, bool);
};
int lya_tc_crypto_session(const struct lya_tc_crypto_io *, const void *, unsigned int,
		void *, unsigned int, const unsigned char *, const unsigned char *, bool);
/* Huawei's padding permits zero added bytes and rejects a whole extra block. */
int lya_tc_crypto_pad(void *, unsigned int, unsigned int);
void lya_tc_crypto_native_init(struct lya_tc_crypto_io *);
#endif
