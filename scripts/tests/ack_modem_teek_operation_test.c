/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#define __user
#define TEE_PARAM_NUM 4
#define tloge(...) ((void)0)

union tc_ns_client_param {
	struct { uintptr_t size_addr; uint32_t offset; } memref;
};
struct tc_ns_client_context { union tc_ns_client_param params[TEE_PARAM_NUM]; };
struct tc_ns_dev_file { uint8_t kernel_api; };
struct tc_call_params {
	struct tc_ns_client_context *context;
	struct tc_ns_dev_file *dev;
};
struct tc_ns_operation {
	union { struct { uint32_t size; } memref; } params[TEE_PARAM_NUM];
};
struct mb_cmd_pack { struct tc_ns_operation operation; };
struct tc_ns_shared_mem { void *kernel_addr; };
struct tc_op_params {
	struct mb_cmd_pack *mb_pack;
	struct { void *temp_buffer; uint32_t size; } local_tmpbuf[TEE_PARAM_NUM];
	struct tc_ns_shared_mem *shared_mem[TEE_PARAM_NUM];
};

static int memcpy_s(void *dest, size_t capacity, const void *src, size_t count)
{
	assert(count <= capacity);
	memcpy(dest, src, count);
	return 0;
}

static int read_from_client(void *dest, size_t capacity, const void *src,
	size_t count, uint8_t api)
{
	assert(api == 1);
	return memcpy_s(dest, capacity, src, count);
}

static int write_to_client(void *dest, size_t capacity, const void *src,
	size_t count, uint8_t api)
{
	assert(api == 1);
	return memcpy_s(dest, capacity, src, count);
}

#include "operation-copy.inc"

int main(void)
{
	unsigned char shared[8] = {0};
	unsigned char bounce[3] = {0x11, 0x22, 0x33};
	uint32_t client_size;
	struct tc_ns_shared_mem memory = { .kernel_addr = shared };
	struct tc_ns_dev_file dev = { .kernel_api = 1 };
	struct tc_ns_client_context context = {
		.params[0].memref = { .size_addr = (uintptr_t)&client_size, .offset = 2 },
	};
	struct tc_call_params call = { .context = &context, .dev = &dev };
	struct mb_cmd_pack mailbox = {0};
	struct tc_op_params op = {
		.mb_pack = &mailbox,
		.local_tmpbuf[0] = { .temp_buffer = bounce, .size = sizeof(bounce) },
		.shared_mem[0] = &memory,
	};
	unsigned char want[8] = {0};

	struct {
		uint32_t advertised_size, response_size, copied_size;
	} cases[] = {
		{3, 3, 3},
		{2, 3, 0},
		{8, 4, 0},
		{3, 0, 0},
	};

	for (size_t i = 0; i < sizeof(cases) / sizeof(cases[0]); i++) {
		client_size = cases[i].advertised_size;
		mailbox.operation.params[0].memref.size = cases[i].response_size;
		memset(shared, 0, sizeof(shared));
		memset(want, 0, sizeof(want));
		memcpy(want + 2, bounce, cases[i].copied_size);
		assert(update_for_ref_mem(&call, &op, 0) == 0);
		assert(client_size == cases[i].response_size);
		assert(memcmp(shared, want, sizeof(shared)) == 0);
	}
	assert(update_for_ref_mem(&call, &op, TEE_PARAM_NUM) == -EFAULT);
	puts("TRUSTEDCORE_OPERATION_COPY_VERIFIED");
	return 0;
}
