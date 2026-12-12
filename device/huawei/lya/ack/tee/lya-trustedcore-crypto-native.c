// SPDX-License-Identifier: GPL-2.0-only
#include <crypto/skcipher.h>
#include <linux/err.h>
#include <linux/random.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <linux/string.h>
#include "lya-trustedcore-crypto.h"

#define CRYPTO_TEXT __attribute__((section(".cfc.text")))

static CRYPTO_TEXT int lya_tc_crypto_random(void *context, void *out, unsigned int bytes)
{
	(void)context;
	return get_random_bytes_wait(out, bytes);
}

static CRYPTO_TEXT int lya_tc_crypto_cbc(void *context, void *output,
		const void *input, unsigned int bytes, const unsigned char *key,
		const unsigned char *iv, bool encrypt)
{
	struct crypto_sync_skcipher *tfm;
	struct scatterlist sg;
	unsigned char *buffer;
	unsigned char local_iv[LYA_TC_AES_BLOCK_BYTES];
	int ret;

	(void)context;
	/* A private kmalloc buffer permits stack/vmalloc caller buffers and keeps
	 * partial output private on failure. Never pass those caller buffers to SG.
	 */
	buffer = kmemdup(input, bytes, GFP_KERNEL);
	if (!buffer)
		return -ENOMEM;
	tfm = crypto_alloc_sync_skcipher("cbc(aes)", 0, 0);
	if (IS_ERR(tfm)) {
		ret = PTR_ERR(tfm);
		goto free_buffer;
	}
	ret = crypto_sync_skcipher_setkey(tfm, key, LYA_TC_AES_KEY_BYTES);
	if (ret)
		goto free_tfm;
	memcpy(local_iv, iv, sizeof(local_iv));
	sg_init_one(&sg, buffer, bytes);
	{
		SYNC_SKCIPHER_REQUEST_ON_STACK(request, tfm);

		skcipher_request_set_sync_tfm(request, tfm);
		skcipher_request_set_callback(request, 0, NULL, NULL);
		skcipher_request_set_crypt(request, &sg, &sg, bytes, local_iv);
		ret = encrypt ? crypto_skcipher_encrypt(request) : crypto_skcipher_decrypt(request);
		skcipher_request_zero(request);
	}
	if (!ret)
		memcpy(output, buffer, bytes);
	memzero_explicit(local_iv, sizeof(local_iv));
free_tfm:
	crypto_free_sync_skcipher(tfm);
free_buffer:
	kfree_sensitive(buffer);
	return ret;
}

CRYPTO_TEXT void lya_tc_crypto_native_init(struct lya_tc_crypto_io *io)
{
	*io = (struct lya_tc_crypto_io) {
		.random = lya_tc_crypto_random,
		.cbc = lya_tc_crypto_cbc,
	};
}
