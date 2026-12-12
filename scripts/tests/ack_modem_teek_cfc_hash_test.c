// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef uint8_t u8;
typedef uint32_t __le32;
#define MAX_SHA_256_SZ 32
#if __BYTE_ORDER__ == __ORDER_LITTLE_ENDIAN__
#define cpu_to_le32(value) (value)
#else
#define cpu_to_le32(value) __builtin_bswap32(value)
#endif

struct shash_desc { unsigned int step; };

static unsigned int failure_step, markers;
static int marker_error;
static struct shash_desc hashing;
static unsigned char payload[MAX_SHA_256_SZ];

static u32 get_random_u32(void) { return 0x89abcdef; }

static int hash_step(struct shash_desc *desc, unsigned int step)
{
	assert(desc == &hashing && ++desc->step == step);
	return step == failure_step ? -EIO : 0;
}

static int crypto_shash_init(struct shash_desc *desc)
{
	return hash_step(desc, 1);
}

static int crypto_shash_update(struct shash_desc *desc, const u8 *digest, unsigned int len)
{
	assert(digest == payload && len == sizeof(payload) && digest[31] == 31);
	return hash_step(desc, 2);
}

static int crypto_shash_finup(struct shash_desc *desc, const u8 *salt, unsigned int len, u8 *digest)
{
	const u8 expected[] = {0xef, 0xcd, 0xab, 0x89};

	assert(digest == payload && len == sizeof(expected) && !memcmp(salt, expected, len));
	return hash_step(desc, 3);
}

static void record_salted_task_hash(u32 salt)
{
	assert(hashing.step == 3 && salt == get_random_u32());
	markers++;
}

static int lya_tc_cfc_record(void (*marker)(u32), u32 salt)
{
	assert(marker == record_salted_task_hash);
	marker(salt);
	return marker_error;
}

#include "cfc-session-hash.inc"

int main(void)
{
	for (unsigned int i = 0; i < sizeof(payload); i++)
		payload[i] = i;
	for (failure_step = 1; failure_step <= 3; failure_step++) {
		hashing.step = 0;
		assert(rehash_session_task(&hashing, payload) == -EIO && !markers);
	}
	hashing.step = 0;
	assert(!rehash_session_task(&hashing, payload) && markers == 1);
	marker_error = -ETIMEDOUT;
	hashing.step = 0;
	assert(rehash_session_task(&hashing, payload) == -ETIMEDOUT && markers == 2);
	puts("TRUSTEDCORE_SESSION_CFC_HASH_VERIFIED");
	return 0;
}
