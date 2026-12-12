/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOOT_DISPLAY_CORE_H
#define LYA_BOOT_DISPLAY_CORE_H

/* Measured boot pipeline; never programs a new RDMA address or mode. */
#define LYA_DISPLAY_WIDTH 1440U
#define LYA_DISPLAY_HEIGHT 3120U
#define LYA_DISPLAY_PITCH (LYA_DISPLAY_WIDTH * 4U)
#define LYA_DISPLAY_BYTES (LYA_DISPLAY_PITCH * LYA_DISPLAY_HEIGHT)
#define LYA_DISPLAY_LOGO_START 0x36500000UL
#define LYA_DISPLAY_LOGO_END 0x3a400000UL

struct lya_display_io {
	void *context;
	unsigned int (*rdma_read)(void *context, unsigned int offset);
	unsigned int (*refresh_read)(void *context, unsigned int offset);
	void (*refresh_write)(void *context, unsigned int offset, unsigned int value);
	void (*sync_io)(void *context);
};

static inline int lya_display_valid(const struct lya_display_io *io,
				    unsigned long expected_frame,
				    unsigned long *frame)
{
	unsigned long base = io->rdma_read(io->context, 0x60);

	if (io->rdma_read(io->context, 0x1c) != 0x28 ||
	    io->rdma_read(io->context, 0x64) != 360 ||
	    io->rdma_read(io->context, 0x00) || io->rdma_read(io->context, 0x04) ||
	    io->rdma_read(io->context, 0x08) != 359 ||
	    io->rdma_read(io->context, 0x0c) != 3119 ||
	    io->rdma_read(io->context, 0xd4) != 0xf001 ||
	    io->rdma_read(io->context, 0xd8) || (base & 15) ||
	    base < LYA_DISPLAY_LOGO_START ||
	    base > LYA_DISPLAY_LOGO_END - LYA_DISPLAY_BYTES ||
	    (expected_frame && base != expected_frame))
		return 0;
	*frame = base;
	return 1;
}

static inline void lya_display_refresh(const struct lya_display_io *io)
{
	io->sync_io(io->context);
	io->refresh_write(io->context, 0x48,
			  io->refresh_read(io->context, 0x48) | 1);
	io->sync_io(io->context);
	io->refresh_write(io->context, 0x24,
			  io->refresh_read(io->context, 0x24) | 1);
	io->sync_io(io->context);
}

#endif
