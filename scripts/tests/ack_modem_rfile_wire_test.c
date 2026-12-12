// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef int32_t s32;

#define ARRAY_SIZE(array) (sizeof(array) / sizeof((array)[0]))
#define ICC_CHANNEL_PAYLOAD 20
#undef static_assert
#define static_assert(expr) _Static_assert(expr, #expr)

static u32 get_unaligned_le32(const u8 *data)
{
	return (u32)data[0] | (u32)data[1] << 8 | (u32)data[2] << 16 | (u32)data[3] << 24;
}

static void put_word(u8 *data, u32 value)
{
	for (unsigned int i = 0; i < sizeof(value); i++)
		data[i] = value >> (8 * i);
}

#include "rfile-wire-records.inc"
#include "rfile-wire-decoder.inc"

#define RFILE_INVALID_ERROR_NO 0xa5a5a5a5
static unsigned long g_err;
static unsigned int vfs_calls;
static int vfs_result;

static int bsp_read(u32 handle, void *buffer, u32 bytes)
{
	assert(handle == 65537 && buffer && bytes == 8);
	vfs_calls++;
	return vfs_result;
}

static int bsp_write(u32 handle, void *buffer, u32 bytes)
{
	return bsp_read(handle, buffer, bytes);
}

static int bsp_write_sync(u32 handle, void *buffer, u32 bytes)
{
	return bsp_read(handle, buffer, bytes);
}

#include "rfile-adapter.inc"

static void check_adapter(void)
{
	RFILE_FILE handle = { ._file = 65537 };
	static int (*const operations[])(void *, unsigned int, unsigned int, void *) = {
		mdrv_file_read, mdrv_file_write, mdrv_file_write_sync,
	};
	u8 buffer[8];

	for (unsigned int i = 0; i < ARRAY_SIZE(operations); i++) {
		assert(operations[i](buffer, 2, UINT32_MAX, &handle) == -1 && g_err == 1);
		assert(operations[i](buffer, UINT32_MAX, 0, &handle) == -1);
		assert(vfs_calls == 2 * i);
		vfs_result = -EIO;
		assert(operations[i](buffer, 4, 2, &handle) == -EIO);
		vfs_result = sizeof(buffer);
		assert(operations[i](buffer, 4, 2, &handle) == 2);
	}
}

int main(void)
{
	const unsigned int header_sizes[] = {
		20, 16, 16, 16, 16, 20, 12, 12, 16, 12, 12, 16, 12, 12, 16, 20, 24, 12,
	};
	const struct { unsigned int op, offset; } paths[] = {
		{ EN_RFILE_OP_OPEN, 16 }, { EN_RFILE_OP_REMOVE, 8 },
		{ EN_RFILE_OP_MKDIR, 8 }, { EN_RFILE_OP_RMDIR, 8 },
		{ EN_RFILE_OP_OPENDIR, 8 }, { EN_RFILE_OP_STAT, 8 },
		{ EN_RFILE_OP_ACCESS, 12 },
	};
	u8 frame[RFILE_LEN_MAX + 1];
	static const u8 path[] = "/modem_secure/item";

	assert(rfile_wire_opcode(NULL, 8) == -EBADMSG);
	assert(rfile_wire_opcode(frame, sizeof(frame)) == -EBADMSG);
	for (unsigned int op = 0; op < ARRAY_SIZE(header_sizes); op++) {
		memset(frame, 0, sizeof(frame));
		put_word(frame, op);
		if (op == EN_RFILE_OP_MASSRD || op == EN_RFILE_OP_MASSWR) {
			assert(rfile_wire_opcode(frame, header_sizes[op]) == -EOPNOTSUPP);
			continue;
		}
		for (unsigned int size = 0; size < header_sizes[op]; size++)
			assert(rfile_wire_opcode(frame, size) == -EBADMSG);
	}
	put_word(frame, UINT32_MAX);
	assert(rfile_wire_opcode(frame, 12) == -EOPNOTSUPP);
	for (unsigned int i = 0; i < ARRAY_SIZE(paths); i++) {
		const unsigned int op = paths[i].op;
		const unsigned int base = header_sizes[op];
		const unsigned int offset = paths[i].offset;

		memset(frame, 0, sizeof(frame));
		put_word(frame, op);
		put_word(frame + offset, sizeof(path));
		memcpy(frame + base, path, sizeof(path));
		assert(rfile_wire_opcode(frame, base + sizeof(path)) == (int)op);
		assert(rfile_wire_opcode(frame, base + sizeof(path) - 1) == -EBADMSG);
		frame[base + 2] = 0;
		assert(rfile_wire_opcode(frame, base + sizeof(path)) == -EBADMSG);
		put_word(frame + offset, UINT32_MAX);
		assert(rfile_wire_opcode(frame, base + sizeof(path)) == -EBADMSG);
	}

	memset(frame, 0, sizeof(frame));
	for (unsigned int op = EN_RFILE_OP_WRITE; op <= EN_RFILE_OP_WRITE_SYNC; op++) {
		put_word(frame, op);
		put_word(frame + 12, 3);
		assert(rfile_wire_opcode(frame, 18) == -EBADMSG);
		assert(rfile_wire_opcode(frame, 19) == (int)op);
		put_word(frame + 12, RFILE_WR_LEN_MAX);
		assert(rfile_wire_opcode(frame, RFILE_LEN_MAX) == (int)op);
	}
	put_word(frame, EN_RFILE_OP_READ);
	put_word(frame + 12, RFILE_RD_LEN_MAX);
	assert(rfile_wire_opcode(frame, 16) == EN_RFILE_OP_READ);
	put_word(frame + 12, RFILE_RD_LEN_MAX + 1);
	assert(rfile_wire_opcode(frame, 16) == -EBADMSG);
	put_word(frame, EN_RFILE_OP_READDIR);
	assert(rfile_wire_opcode(frame, 16) == -EBADMSG);
	put_word(frame + 12, 0);
	assert(rfile_wire_opcode(frame, 16) == EN_RFILE_OP_READDIR);

	put_word(frame, EN_RFILE_OP_RENAME);
	put_word(frame + 8, 4);
	memcpy(frame + 12, "a\0b", 4);
	assert(rfile_wire_opcode(frame, 16) == EN_RFILE_OP_RENAME);
	assert(rfile_wire_opcode(frame, 15) == -EBADMSG);
	frame[13] = 'c';
	assert(rfile_wire_opcode(frame, 16) == -EBADMSG);
	frame[13] = 0;
	frame[15] = 'c';
	assert(rfile_wire_opcode(frame, 16) == -EBADMSG);
	frame[14] = 0;
	frame[15] = 0;
	assert(rfile_wire_opcode(frame, 16) == -EBADMSG);
	check_adapter();
	puts("RFILE frame bounds, path terminators, adapter byte counts and error propagation passed");
	return 0;
}
