/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSI_COMMAND_H
#define LYA_DSI_COMMAND_H
/* Retained Kirin980 DSI command host. Caller serializes against scanout and
 * owns powered clocks/rails. Polls are bounded; a partial transfer is fatal.
 * Packet layout follows Huawei mipi_dsi_swrite/lwrite (EMUI9 and Harmony4).
 */
struct lya_dsi_io {
	void *ctx;
	unsigned int (*read)(void *, unsigned int);
	void (*write)(void *, unsigned int, unsigned int);
	void (*delay_us)(void *, unsigned int);
};

static inline int lya_dsi_poll(const struct lya_dsi_io *io,
			       unsigned int mask, unsigned int expected)
{
	unsigned int i;
	for (i = 0; i < 1000; i++) {
		if ((io->read(io->ctx, 0x74) & mask) == expected)
			return 0;
		io->delay_us(io->ctx, 10);
	}
	return -ETIMEDOUT;
}

static inline int lya_dsi_begin_command(const struct lya_dsi_io *io)
{
	if (io->read(io->ctx, 0) != 0x01201210 ||
	    !(io->read(io->ctx, 4) & 1) ||
	    !(io->read(io->ctx, 0x34) & 1) ||
	    io->read(io->ctx, 0x68) ||
	    !(io->read(io->ctx, 0xb0) & 1))
		return -ENODEV;
	return lya_dsi_poll(io, 0x15, 0x15); /* cmd/write/read payload empty */
}

static inline int lya_dsi_write_header(const struct lya_dsi_io *io,
				      unsigned int header)
{
	int ret = lya_dsi_poll(io, 2, 0); /* command not full */

	if (ret)
		return ret;
	io->write(io->ctx, 0x6c, header);
	return lya_dsi_poll(io, 5, 5); /* packet consumed */
}

static inline int lya_dsi_validate_write(unsigned int type, const unsigned char *p,
					 unsigned int n)
{
	if (!p || !n || n > 256)
		return -EINVAL;
	switch (type) {
	case 0x05: /* DCS short write, no parameter */
		return n == 1 || (n == 2 && !p[1]) ? 0 : -EINVAL;
	case 0x15: /* DCS short write, one parameter */
	case 0x23: /* Generic short write, two parameters */
		return n == 2 ? 0 : -EINVAL;
	case 0x29: /* Generic long write */
	case 0x39: /* DCS long write */
		return 0;
	default:
		return -EINVAL;
	}
}

static inline int lya_dsi_packet(const struct lya_dsi_io *io,
				unsigned int type, const unsigned char *p,
				unsigned int n)
{
	unsigned int i, j, word, header;
	int ret = lya_dsi_validate_write(type, p, n);

	if (ret)
		return ret;
	ret = lya_dsi_begin_command(io);
	if (ret)
		return ret;
	if (type == 0x39 || type == 0x29) {
		for (i = 0; i < n; i += 4) {
			ret = lya_dsi_poll(io, 8, 0); /* write payload not full */
			if (ret)
				return ret;
			word = 0;
			for (j = 0; j < 4 && i + j < n; j++)
				word |= (unsigned int)p[i + j] << (8 * j);
			io->write(io->ctx, 0x70, word);
		}
		header = type | (n << 8);
	} else {
		header = type | ((unsigned int)p[0] << 8);
		if (n == 2)
			header |= (unsigned int)p[1] << 16;
	}
	return lya_dsi_write_header(io, header);
}

static inline int lya_dsi_dcs_read(const struct lya_dsi_io *io, unsigned char reg,
				   unsigned char *buf, unsigned int n)
{
	unsigned int i, j, word;
	int ret;

	if (!buf || !n || n > 16)
		return -EINVAL;
	ret = lya_dsi_begin_command(io);
	if (ret)
		return ret;
	if (!(io->read(io->ctx, 0x2c) & 4))
		return -ENODEV; /* Bus turnaround must already be enabled. */
	ret = lya_dsi_poll(io, 0x40, 0);
	if (!ret)
		ret = lya_dsi_write_header(io, 0x37 | (n << 8));
	if (!ret)
		ret = lya_dsi_write_header(io, 0x06 | ((unsigned int)reg << 8));
	if (!ret)
		ret = lya_dsi_poll(io, 0x40, 0); /* Read command no longer busy. */
	if (ret)
		return ret;
	for (i = 0; i < n; i += 4) {
		ret = lya_dsi_poll(io, 0x10, 0);
		if (ret)
			return ret;
		word = io->read(io->ctx, 0x70);
		for (j = 0; j < 4 && i + j < n; j++)
			buf[i + j] = word >> (8 * j);
	}
	return (io->read(io->ctx, 0x74) & 0x10) ? 0 : -EIO;
}

/* Validate the complete installed lcd-kit byte stream before any MMIO. */
static inline int lya_dsi_validate_sequence(const unsigned char *p, unsigned int size)
{
	unsigned int n;
	while (size) {
		if (size < 7 || p[1] != 1 || p[2] || p[3] || p[5] > 1)
			return -EINVAL;
		n = p[6];
		if (n > size - 7 || lya_dsi_validate_write(p[0], p + 7, n))
			return -EINVAL;
		p += 7 + n;
		size -= 7 + n;
	}
	return 0;
}

static inline int lya_dsi_sequence(const struct lya_dsi_io *io,
				 const unsigned char *p, unsigned int size)
{
	unsigned int n;
	int ret = lya_dsi_validate_sequence(p, size);
	if (ret)
		return ret;
	while (size) {
		n = p[6];
		ret = lya_dsi_packet(io, p[0], p + 7, n);
		if (ret)
			return ret;
		io->delay_us(io->ctx, p[4] * (p[5] ? 1000U : 1U));
		p += 7 + n;
		size -= 7 + n;
	}
	return 0;
}
#endif
