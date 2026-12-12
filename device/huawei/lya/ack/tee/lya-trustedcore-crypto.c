// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/string.h>
#include "lya-trustedcore-crypto.h"

#define CRYPTO_TEXT __attribute__((section(".cfc.text")))

CRYPTO_TEXT int lya_tc_crypto_session(const struct lya_tc_crypto_io *io,
		const void *input, unsigned int input_bytes, void *output,
		unsigned int output_bytes, const unsigned char *key,
		const unsigned char *explicit_iv, bool encrypt)
{
	unsigned int bytes, dest;
	unsigned char iv[LYA_TC_AES_BLOCK_BYTES];
	unsigned long src = (unsigned long)input, dst = (unsigned long)output;
	int ret;

	if (!io || !io->cbc || !input || !output || !key ||
	    input_bytes < sizeof(iv) || output_bytes < sizeof(iv) ||
	    input_bytes > LYA_TC_CRYPTO_MAX_BYTES || output_bytes > LYA_TC_CRYPTO_MAX_BYTES ||
	    src > ~0UL - input_bytes || dst > ~0UL - output_bytes)
		return -EINVAL;
	bytes = input_bytes;
	dest = output_bytes;
	if (!explicit_iv) {
		if (encrypt)
			dest -= sizeof(iv);
		else
			bytes -= sizeof(iv);
	}
	if (!bytes || bytes != dest || (bytes % sizeof(iv)) ||
	    (src != dst && src < dst + output_bytes && dst < src + input_bytes))
		return -EINVAL;
	if (explicit_iv)
		memcpy(iv, explicit_iv, sizeof(iv));
	else if (!encrypt)
		memcpy(iv, (const unsigned char *)input + bytes, sizeof(iv));
	else {
		if (!io->random)
			return -EINVAL;
		ret = io->random(io->context, iv, sizeof(iv));
		if (ret)
			goto out;
	}
	ret = io->cbc(io->context, output, input, bytes, key, iv, encrypt);
	if (!ret && !explicit_iv && encrypt)
		memcpy((unsigned char *)output + bytes, iv, sizeof(iv));
out:
	memzero_explicit(iv, sizeof(iv));
	return ret;
}

CRYPTO_TEXT int lya_tc_crypto_pad(void *data, unsigned int bytes, unsigned int payload)
{
	unsigned int padding;

	if (!data || !bytes || bytes > LYA_TC_CRYPTO_MAX_BYTES ||
	    bytes % LYA_TC_AES_BLOCK_BYTES || payload > bytes)
		return -EINVAL;
	padding = bytes - payload;
	if (padding >= LYA_TC_AES_BLOCK_BYTES)
		return -EINVAL;
	memset((unsigned char *)data + payload, padding, padding);
	return 0;
}
