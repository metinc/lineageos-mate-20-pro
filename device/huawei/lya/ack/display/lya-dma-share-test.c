/* SPDX-License-Identifier: Apache-2.0 */
/* Diagnostic only: export one DRM dumb buffer from LYA and import it on
 * Panfrost. It neither submits GPU work nor changes display state.
 */
#include <drm/drm.h>
#include <drm/drm_mode.h>
#include <asm-generic/unistd.h>
#include <asm-generic/fcntl.h>

typedef unsigned long size_t;
#ifdef LYA_DMA_SHARE_TEST
extern long lya_share_syscall(long, long, long, long, long, long, long);
#define call lya_share_syscall
#else
static long call(long n, long a, long b, long c, long d, long e, long f)
{
	register long x0 __asm__("x0") = a, x1 __asm__("x1") = b;
	register long x2 __asm__("x2") = c, x3 __asm__("x3") = d;
	register long x4 __asm__("x4") = e, x5 __asm__("x5") = f;
	register long x8 __asm__("x8") = n;
	__asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
			 "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
	return x0;
}
#endif
static int equal(const char *a, const char *b)
{
	while (*a && *a == *b) { a++; b++; }
	return *a == *b;
}
static void say(const char *s)
{
	size_t n = 0;
	while (s[n]) n++;
	call(__NR_write, 1, (long)s, n, 0, 0, 0);
}
static void node_name(char *out, int render, unsigned int n)
{
	const char *p = render ? "/dev/dri/renderD" : "/dev/dri/card";
	while (*p) *out++ = *p++;
	if (n >= 100) *out++ = '0' + n / 100;
	if (n >= 10) *out++ = '0' + (n / 10) % 10;
	*out++ = '0' + n % 10;
	*out = 0;
}
static int find_node(int render, const char *wanted)
{
	unsigned int first = render ? 128 : 0;
	for (unsigned int i = first; i < first + 64; i++) {
		char path[32], name[64] = {0};
		node_name(path, render, i);
		long fd = call(__NR_openat, -100, (long)path, 2 | 524288, 0, 0, 0);
		if (fd < 0) continue;
		struct drm_version v = { .name_len = sizeof(name) - 1, .name = name };
		if (!call(__NR_ioctl, fd, DRM_IOCTL_VERSION, (long)&v, 0, 0, 0) &&
		    equal(name, wanted)) return fd;
		call(__NR_close, fd, 0, 0, 0, 0, 0);
	}
	return -1;
}
long lya_share_main(unsigned long *stack)
{
	char **argv = (char **)(stack + 1);
	int display = -1, gpu = -1, dmafd = -1, result = 1;
	struct drm_mode_create_dumb dumb = { .width = 256, .height = 256, .bpp = 32 };
	struct drm_prime_handle exported = { .flags = DRM_CLOEXEC | DRM_RDWR, .fd = -1 };
	struct drm_prime_handle imported = {0};
	if (stack[0] != 2 || !equal(argv[1], "--run")) {
		say("usage: lya-dma-share-test --run\n"); return 64;
	}
	display = find_node(0, "lya-boot-display");
	gpu = find_node(1, "panfrost");
	if (display < 0 || gpu < 0) { say("SHARE_DEVICE_MISSING\n"); goto out; }
	if (call(__NR_ioctl, display, DRM_IOCTL_MODE_CREATE_DUMB, (long)&dumb, 0, 0, 0)) {
		say("SHARE_DUMB_FAILED\n"); goto out;
	}
	if (!dumb.handle || dumb.pitch < 1024 || dumb.pitch % 16 || dumb.size < (__u64)dumb.pitch * 256) {
		say("SHARE_DUMB_INVALID\n"); goto out;
	}
	exported.handle = dumb.handle;
	if (call(__NR_ioctl, display, DRM_IOCTL_PRIME_HANDLE_TO_FD, (long)&exported, 0, 0, 0) || exported.fd < 0) {
		say("SHARE_EXPORT_FAILED\n"); goto out;
	}
	dmafd = exported.fd;
	imported.fd = dmafd;
	if (call(__NR_ioctl, gpu, DRM_IOCTL_PRIME_FD_TO_HANDLE, (long)&imported, 0, 0, 0) || !imported.handle) {
		say("SHARE_IMPORT_FAILED\n"); goto out;
	}
	say("SHARE_IMPORT_OK_NO_GPU_JOB\n"); result = 0;
out:
	if (gpu >= 0 && imported.handle) {
		struct drm_gem_close close_bo = { .handle = imported.handle };
		if (call(__NR_ioctl, gpu, DRM_IOCTL_GEM_CLOSE, (long)&close_bo, 0, 0, 0)) result = 1;
	}
	if (dmafd >= 0 && call(__NR_close, dmafd, 0, 0, 0, 0, 0)) result = 1;
	if (display >= 0 && dumb.handle) {
		struct drm_mode_destroy_dumb destroy = { .handle = dumb.handle };
		if (call(__NR_ioctl, display, DRM_IOCTL_MODE_DESTROY_DUMB, (long)&destroy, 0, 0, 0)) result = 1;
	}
	if (gpu >= 0 && call(__NR_close, gpu, 0, 0, 0, 0, 0)) result = 1;
	if (display >= 0 && call(__NR_close, display, 0, 0, 0, 0, 0)) result = 1;
	return result;
}
#ifndef LYA_DMA_SHARE_TEST
__attribute__((naked, noreturn)) void _start(void)
{
	__asm__ volatile("mov x0, sp\nbl lya_share_main\nmov x8, #94\nsvc #0\nb .");
}
#endif
