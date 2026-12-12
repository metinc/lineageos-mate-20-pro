/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only KMS framebuffer diagnostic: no modeset, plane update or DRM master. */
#define _GNU_SOURCE
#include <drm/drm.h>
#include <drm/drm_fourcc.h>
#include <drm/drm_mode.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/dma-buf.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

static void fail(const char *stage)
{
	perror(stage);
	exit(1);
}

static uint32_t crc32(const unsigned char *p, size_t len)
{
	uint32_t crc = ~0U;
	while (len--) {
		crc ^= *p++;
		for (unsigned int bit = 0; bit < 8; bit++)
			crc = (crc >> 1) ^ (0xedb88320U & (0U - (crc & 1)));
	}
	return ~crc;
}

int main(int argc, char **argv)
{
	struct drm_mode_card_res res = {0};
	struct drm_mode_crtc crtc = {0};
	struct drm_mode_fb_cmd2 fb = {0};
	struct drm_prime_handle prime = {0};
	struct dma_buf_sync sync = {.flags = DMA_BUF_SYNC_START | DMA_BUF_SYNC_READ};
	uint32_t crtcs[8];
	unsigned char *map, *copy, *row;
	size_t bytes, offset;
	int fd = -1, red, blue, out;
	char path[64];
	FILE *stream;

	if (argc != 2) {
		fprintf(stderr, "usage: lya-kms-capture OUTPUT.ppm\n");
		return 64;
	}
	/* DMA-BUF CPU-access waits are interruptible; never wait indefinitely
	 * on a queued producer when collecting a diagnostic snapshot. */
	alarm(5);
	for (unsigned int i = 0; i < 16; i++) {
		char name[64] = {0};
		struct drm_version version = {.name_len = sizeof(name) - 1, .name = name};
		snprintf(path, sizeof(path), "/dev/dri/card%u", i);
		fd = open(path, O_RDWR | O_CLOEXEC);
		if (fd < 0)
			continue;
		if (!ioctl(fd, DRM_IOCTL_VERSION, &version) && !strcmp(name, "lya-boot-display"))
			break;
		close(fd);
		fd = -1;
	}
	if (fd < 0)
		fail("find LYA KMS device");
	if (ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res) || !res.count_crtcs || res.count_crtcs > 8)
		fail("KMS resources");
	res.crtc_id_ptr = (uintptr_t)crtcs;
	/* GETRESOURCES treats returned counts as input capacities on the next
	 * call. Request only CRTCs; the other arrays have no backing storage. */
	res.count_fbs = 0;
	res.count_connectors = 0;
	res.count_encoders = 0;
	if (ioctl(fd, DRM_IOCTL_MODE_GETRESOURCES, &res))
		fail("KMS CRTC list");
	for (unsigned int i = 0; i < res.count_crtcs; i++) {
		crtc.crtc_id = crtcs[i];
		if (!ioctl(fd, DRM_IOCTL_MODE_GETCRTC, &crtc) && crtc.fb_id && crtc.mode_valid)
			break;
	}
	if (!crtc.fb_id || !crtc.mode_valid)
		fail("no active KMS framebuffer");
	fb.fb_id = crtc.fb_id;
	if (ioctl(fd, DRM_IOCTL_MODE_GETFB2, &fb))
		fail("GETFB2 (CAP_SYS_ADMIN required)");
	if (!fb.handles[0] || fb.handles[1] || fb.modifier[0] != DRM_FORMAT_MOD_LINEAR ||
	    fb.width != 1440 || fb.height != 3120 || fb.pitches[0] < fb.width * 4 ||
	    fb.pitches[0] > 65536 || fb.offsets[0] > 65536) {
		fprintf(stderr, "unsupported KMS layout\n");
		return 1;
	}
	if (fb.pixel_format == DRM_FORMAT_ABGR8888 || fb.pixel_format == DRM_FORMAT_XBGR8888) {
		red = 0;
		blue = 2;
	} else if (fb.pixel_format == DRM_FORMAT_ARGB8888 || fb.pixel_format == DRM_FORMAT_XRGB8888) {
		red = 2;
		blue = 0;
	} else {
		fprintf(stderr, "unsupported KMS format %#x\n", fb.pixel_format);
		return 1;
	}
	prime.handle = fb.handles[0];
	prime.flags = DRM_CLOEXEC;
	if (ioctl(fd, DRM_IOCTL_PRIME_HANDLE_TO_FD, &prime))
		fail("export framebuffer for read");
	bytes = (size_t)fb.pitches[0] * fb.height;
	offset = fb.offsets[0];
	off_t allocation = lseek(prime.fd, 0, SEEK_END);
	if (allocation < 0 || (uint64_t)allocation < offset + bytes) {
		fprintf(stderr, "framebuffer allocation is smaller than its layout\n");
		return 1;
	}
	map = mmap(NULL, offset + bytes, PROT_READ, MAP_SHARED, prime.fd, 0);
	if (map == MAP_FAILED)
		fail("read-only framebuffer mmap");
	copy = malloc(bytes);
	row = malloc((size_t)fb.width * 3);
	if (!copy || !row)
		fail("capture memory");
	if (ioctl(prime.fd, DMA_BUF_IOCTL_SYNC, &sync))
		fail("begin framebuffer CPU read");
	memcpy(copy, map + offset, bytes);
	uint32_t first = crc32(copy, bytes);
	uint32_t second = crc32(map + offset, bytes);
	sync.flags = DMA_BUF_SYNC_END | DMA_BUF_SYNC_READ;
	if (ioctl(prime.fd, DMA_BUF_IOCTL_SYNC, &sync))
		fail("end framebuffer CPU read");
	munmap(map, offset + bytes);
	close(prime.fd);
	/* GETFB2 selects the KMS primary state, which may precede hardware
	 * completion. Equality is a useful stability check, not an atomic
	 * snapshot guarantee or proof of framebuffer/panel correspondence. */
	printf("KMS_CAPTURE device=%s crtc=%u fb=%u width=%u height=%u pitch=%u offset=%u format=%#x crc32=%08x resample=%08x stable=%u\n",
	       path, crtc.crtc_id, fb.fb_id, fb.width, fb.height, fb.pitches[0],
	       fb.offsets[0], fb.pixel_format, first, second, first == second);
	struct drm_gem_close gem = {.handle = fb.handles[0]};
	ioctl(fd, DRM_IOCTL_GEM_CLOSE, &gem);
	close(fd);
	out = open(argv[1], O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
	if (out < 0)
		fail("create capture");
	stream = fdopen(out, "wb");
	if (!stream)
		fail("capture stream");
	fprintf(stream, "P6\n%u %u\n255\n", fb.width, fb.height);
	for (unsigned int y = 0; y < fb.height; y++) {
		const unsigned char *src = copy + (size_t)y * fb.pitches[0];
		for (unsigned int x = 0; x < fb.width; x++) {
			row[x * 3] = src[x * 4 + red];
			row[x * 3 + 1] = src[x * 4 + 1];
			row[x * 3 + 2] = src[x * 4 + blue];
		}
		if (fwrite(row, 3, fb.width, stream) != fb.width)
			fail("write capture");
	}
	if (fclose(stream))
		fail("finish capture");
	free(copy);
	free(row);
	alarm(0);
	return 0;
}
