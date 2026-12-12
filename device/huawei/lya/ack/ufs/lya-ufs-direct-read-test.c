/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/fs.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <unistd.h>

/* Read-only fixed recovery-partition sample; O_DIRECT requires aligned memory. */
int main(void)
{
	unsigned char *buf;
	uint32_t crc = ~0U;
	int fd, block;
	size_t done = 0, i;
	unsigned int bit;
	ssize_t n;
	if (posix_memalign((void **)&buf, 4096, 65536))
		return 1;
	fd = open("/dev/block/sdd40", O_RDONLY | O_DIRECT | O_CLOEXEC);
	if (fd < 0 || ioctl(fd, BLKSSZGET, &block) || block > 4096) {
		perror("direct read setup");
		return 1;
	}
	while (done < 65536) {
		n = pread(fd, buf + done, 65536 - done, done);
		if (n < 0 && errno == EINTR)
			continue;
		if (n <= 0 || n % 4096) {
			perror("aligned direct read");
			return 1;
		}
		done += n;
	}
	for (i = 0; i < done; i++) {
		crc ^= buf[i];
		for (bit = 0; bit < 8; bit++)
			crc = (crc >> 1) ^ (0xedb88320U & (0U - (crc & 1)));
	}
	printf("ACK_UFS_DIRECT_READ_PASS bytes=%zu block=%d crc32=%08x\n", done, block, ~crc);
	close(fd);
	free(buf);
	return 0;
}
