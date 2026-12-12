// SPDX-License-Identifier: GPL-2.0-only
/* Bounded external DMA-BUF import probe. No scanout or buffer contents. */
#include <drm/drm.h>
#include <linux/dma-heap.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

int main(int argc, char **argv)
{
	struct dma_heap_allocation_data alloc = {.len = 4096, .fd_flags = O_RDWR | O_CLOEXEC};
	struct drm_prime_handle prime = {0};
	struct drm_gem_close close_handle = {0};
	int heap, card = -1, i, ret = 1;

	const char *heap_path = argc >= 2 ? argv[1] : "/dev/dma_heap/system";

	if (argc > 3) {
		fprintf(stderr, "usage: %s [heap-path [4096|17971200]]\n", argv[0]);
		return 2;
	}
	if (argc == 3) {
		if (strcmp(argv[2], "4096") && strcmp(argv[2], "17971200")) {
			fprintf(stderr, "unsupported test size\n");
			return 2;
		}
		alloc.len = strtoull(argv[2], NULL, 10);
	}
	heap = open(heap_path, O_RDONLY | O_CLOEXEC);
	if (heap < 0 || ioctl(heap, DMA_HEAP_IOCTL_ALLOC, &alloc)) {
		perror("DMA_HEAP_IOCTL_ALLOC");
		return 1;
	}
	for (i = 0; i < 8; i++) {
		char path[32], name[64] = {0};
		struct drm_version version = {.name_len = sizeof(name) - 1, .name = name};
		int fd;

		snprintf(path, sizeof(path), "/dev/dri/card%d", i);
		fd = open(path, O_RDWR | O_CLOEXEC);
		if (fd < 0)
			continue;
		if (!ioctl(fd, DRM_IOCTL_VERSION, &version) && !strcmp(name, "lya-boot-display")) {
			card = fd;
			break;
		}
		close(fd);
	}
	if (card < 0) {
		fprintf(stderr, "display DRM device not found\n");
		goto out;
	}
	prime.fd = (int)alloc.fd;
	if (ioctl(card, DRM_IOCTL_PRIME_FD_TO_HANDLE, &prime)) {
		perror("DRM_IOCTL_PRIME_FD_TO_HANDLE");
		goto out;
	}
	printf("LYA_EXTERNAL_DMA_HEAP_IMPORT_OK heap=%s handle=%u bytes=%llu\n", heap_path,
	       prime.handle, (unsigned long long)alloc.len);
	close_handle.handle = prime.handle;
	if (ioctl(card, DRM_IOCTL_GEM_CLOSE, &close_handle)) {
		perror("DRM_IOCTL_GEM_CLOSE");
		goto out;
	}
	ret = 0;
out:
	if (card >= 0)
		close(card);
	close((int)alloc.fd);
	close(heap);
	return ret;
}
