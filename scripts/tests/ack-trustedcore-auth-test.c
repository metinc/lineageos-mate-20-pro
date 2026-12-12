/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-trustedcore-auth.h"
#include "legacy-auth.h"

/* Independent scalar CRC backend; fixture CRCs come from Python's zlib. */
uint32_t crc32_le(uint32_t crc, const void *data, size_t length)
{
	const unsigned char *bytes = data;
	for (size_t i = 0; i < length; ++i) {
		crc ^= bytes[i];
		for (unsigned bit = 0; bit < 8; ++bit)
			crc = (crc >> 1) ^ (0xedb88320u & (0u - (crc & 1u)));
	}
	return crc;
}

int main(int argc, char **argv)
{
	uint32_t count, crc_key, operation_key, golden_crc;
	unsigned corruptions = 0;
	assert(argc == 2);
	FILE *input = fopen(argv[1], "rb");
	assert(input && fread(&count, sizeof(count), 1, input) == 1 && count == 256);
	assert(lya_tc_prepare_invoke_wire(NULL, 0, 0) < 0);
	assert(!lya_tc_verify_invoke_wire(NULL, 0));
	lya_tc_scramble_operation(NULL, 0);
	for (unsigned i = 0; i < count; ++i) {
		struct lya_tc_command plain, prepared, golden, received;
		TC_NS_SMC_CMD original;
		assert(fread(&crc_key, 4, 1, input) == 1);
		assert(fread(&operation_key, 4, 1, input) == 1);
		assert(fread(&golden_crc, 4, 1, input) == 1);
		assert(fread(&plain, sizeof(plain), 1, input) == 1);
		assert(fread(&golden, sizeof(golden), 1, input) == 1);
		assert(lya_tc_command_crc(&plain) == golden_crc);
		memcpy(&original, &plain, sizeof(original));
		original.chksum = crc32(0, (const uint8_t *)&original, CHKSUM_LENGTH) ^ crc_key;
		scrambling_operation(&original, operation_key);
		prepared = plain;
		assert(lya_tc_prepare_invoke_wire(&prepared, crc_key, operation_key) == 0);
		assert(memcmp(&original, &prepared, sizeof(prepared)) == 0);
		assert(memcmp(&golden, &prepared, sizeof(prepared)) == 0);

		/* Incoming replies are checked before any caller acts on their fields. */
		received = plain;
		received.chksum = golden_crc ^ crc_key;
		memcpy(&original, &received, sizeof(original));
		assert(verify_cmdbuff(&original, crc_key) == 0);
		assert(lya_tc_verify_invoke_wire(&received, crc_key));
		assert(!lya_tc_verify_invoke_wire(&received, crc_key ^ 1u));
		if (i < 8) {
			for (unsigned byte = 0; byte < sizeof(received); ++byte) {
				for (unsigned bit = 0; bit < 8; ++bit) {
					struct lya_tc_command damaged = received;
					((unsigned char *)&damaged)[byte] ^= 1u << bit;
					assert(!lya_tc_verify_invoke_wire(&damaged, crc_key));
					memcpy(&original, &damaged, sizeof(original));
					assert(verify_cmdbuff(&original, crc_key) != 0);
					++corruptions;
				}
			}
		}
	}
	assert(fgetc(input) == EOF && fclose(input) == 0);
	assert(corruptions == 6720);
	printf("TRUSTEDCORE_AUTH_PASS fixtures=%u corruptions=%u wrong_keys=%u\n",
	       count, corruptions, count);
	return 0;
}
