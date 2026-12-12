/* SPDX-License-Identifier: Apache-2.0 */
/* Fixed-purpose RAM-only DRM test. Requires --show and our exact DRM driver.
 * No libc, storage access, physical mappings, properties or reboot calls.
 */
#include <drm/drm.h>
#include <drm/drm_mode.h>
#include <drm/drm_fourcc.h>
#include <asm-generic/unistd.h>

typedef unsigned long size_t;
#ifdef LYA_DRM_DEMO_TEST
extern long lya_demo_syscall(long, long, long, long, long, long, long);
#define call lya_demo_syscall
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
void *memset(void *p, int value, size_t n)
{
	unsigned char *b = p;
	for (size_t i = 0; i < n; i++)
		b[i] = value;
	return p;
}
void *memcpy(void *dst, const void *src, size_t n)
{
	unsigned char *d = dst;
	const unsigned char *s = src;
	for (size_t i = 0; i < n; i++)
		d[i] = s[i];
	return dst;
}
static int equal(const char *a, const char *b)
{
	while (*a && *a == *b) {
		a++;
		b++;
	}
	return *a == *b;
}
static void log_value(const char *stage, long value)
{
	char buffer[160], digits[24];
	unsigned int n = 0, count = 0;
	while (*stage && n < 100)
		buffer[n++] = *stage++;
	buffer[n++] = ' ';
	if (value < 0)
		buffer[n++] = '-';
	unsigned long v = value < 0 ? -(unsigned long)value : (unsigned long)value;
	do {
		digits[count++] = '0' + v % 10;
		v /= 10;
	} while (v);
	while (count)
		buffer[n++] = digits[--count];
	buffer[n++] = '\n';
	call(__NR_write, 1, (long)buffer, n, 0, 0, 0);
}
static int request(int fd, unsigned long command, void *data)
{
	long result = call(__NR_ioctl, fd, command, (long)data, 0, 0, 0);
	if (result) {
		log_value("DRM_IOCTL_COMMAND", command);
		log_value("DRM_IOCTL_ERROR", result);
	}
	return result;
}
static int pause_ms(unsigned int ms)
{
	struct { long sec, nsec; } delay = { ms / 1000, (ms % 1000) * 1000000UL };
	return call(__NR_clock_nanosleep, 1, 0, (long)&delay, 0, 0, 0);
}

struct buffer {
	struct drm_mode_create_dumb dumb;
	__u32 fb;
	void *map;
};
static struct buffer buffers[2];
static __u32 crtcs[4], connectors[4];
static struct drm_mode_modeinfo modes[8];
static char driver_name[64];

static void draw(struct buffer *b, unsigned int phase)
{
	for (unsigned int y = 0; y < 3120; y++) {
		__u32 *row = (__u32 *)((char *)b->map + y * b->dumb.pitch);
		for (unsigned int x = 0; x < 1440; x++) {
			__u32 color = x < 480 ? 0xffff0000 : (x < 960 ? 0xff00ff00 : 0xff0000ff);
			if (x < 16 || x >= 1424 || y < 16 || y >= 3104 ||
			    (y >= 1400 && y < 1720 && x >= phase * 240 && x < phase * 240 + 240))
				color = 0xffffffff;
			row[x] = color;
		}
	}
}

static int create_buffer(int fd, struct buffer *b)
{
	b->dumb.width = 1440;
	b->dumb.height = 3120;
	b->dumb.bpp = 32;
	if (request(fd, DRM_IOCTL_MODE_CREATE_DUMB, &b->dumb))
		return -1;
	if (b->dumb.pitch < 1440 * 4 || b->dumb.pitch > 8192 ||
	    b->dumb.size < (__u64)b->dumb.pitch * 3120 || b->dumb.size > 64 * 1024 * 1024)
		return -1;
	struct drm_mode_map_dumb map = { .handle = b->dumb.handle };
	if (request(fd, DRM_IOCTL_MODE_MAP_DUMB, &map))
		return -1;
	long address = call(__NR_mmap, 0, b->dumb.size, 3, 1, fd, map.offset);
	if (!address || (unsigned long)address >= (unsigned long)-4095)
		return -1;
	b->map = (void *)address;
	struct drm_mode_fb_cmd2 fb = {
		.width = 1440, .height = 3120, .pixel_format = DRM_FORMAT_XRGB8888,
		.handles = { b->dumb.handle }, .pitches = { b->dumb.pitch },
	};
	if (request(fd, DRM_IOCTL_MODE_ADDFB2, &fb))
		return -1;
	b->fb = fb.fb_id;
	log_value("DRM_DUMB_PITCH", b->dumb.pitch);
	log_value("DRM_DUMB_BYTES", b->dumb.size);
	return 0;
}

long lya_main(unsigned long *stack)
{
	char **argv = (char **)(stack + 1);
	if (stack[0] != 2 || !equal(argv[1], "--show")) {
		log_value("Usage: lya-drm-demo --show; ACK driver only", 64);
		return 64;
	}
	long fd = call(__NR_openat, -100, (long)"/dev/dri/card0", 2 | 524288, 0, 0, 0);
	if (fd < 0) {
		log_value("DRM_OPEN_ERROR", fd);
		return 1;
	}
	int result = 1;
	struct drm_version version = { .name_len = sizeof(driver_name) - 1, .name = driver_name };
	if (request(fd, DRM_IOCTL_VERSION, &version) || !equal(driver_name, "lya-boot-display"))
		goto done;
	log_value("DRM_DRIVER_MATCH", 1);
	struct drm_mode_card_res resources = {
		.crtc_id_ptr = (__u64)crtcs, .connector_id_ptr = (__u64)connectors,
		.count_crtcs = 4, .count_connectors = 4,
	};
	if (request(fd, DRM_IOCTL_MODE_GETRESOURCES, &resources) ||
	    resources.count_crtcs != 1 || resources.count_connectors != 1)
		goto done;
	struct drm_mode_get_connector connector = {
		.connector_id = connectors[0],
	};
	if (request(fd, DRM_IOCTL_MODE_GETCONNECTOR, &connector) ||
	    connector.connection != 1 || connector.count_modes != 1)
		goto done;
	connector.modes_ptr = (__u64)modes;
	connector.count_modes = 8;
	/* Query-only for encoder/property arrays: the first call returned their
	 * lengths, but we did not allocate those unrelated output buffers.
	 */
	connector.count_encoders = 0;
	connector.count_props = 0;
	if (request(fd, DRM_IOCTL_MODE_GETCONNECTOR, &connector) ||
	    connector.count_modes != 1 ||
	    modes[0].hdisplay != 1440 || modes[0].vdisplay != 3120)
		goto done;
	if (create_buffer(fd, &buffers[0]) || create_buffer(fd, &buffers[1]))
		goto done;
	struct drm_mode_crtc crtc = {
		.set_connectors_ptr = (__u64)connectors, .count_connectors = 1,
		.crtc_id = crtcs[0], .mode_valid = 1, .mode = modes[0],
	};
	for (unsigned int frame = 0; frame < 5; frame++) {
		struct buffer *b = &buffers[frame & 1];
		draw(b, frame);
		crtc.fb_id = b->fb;
		if (request(fd, DRM_IOCTL_MODE_SETCRTC, &crtc))
			goto done;
		log_value("DRM_FRAME_PRESENTED", frame);
		if (pause_ms(500))
			goto done;
	}
	log_value("DRM_PATTERN_HOLD_SECONDS", 8);
	if (!pause_ms(8000))
		result = 0;
done:
	for (unsigned int i = 0; i < 2; i++) {
		struct buffer *b = &buffers[i];
		if (b->fb)
			if (request(fd, DRM_IOCTL_MODE_RMFB, &b->fb))
				result = 1;
		if (b->map)
			if (call(__NR_munmap, (long)b->map, b->dumb.size, 0, 0, 0, 0))
				result = 1;
		if (b->dumb.handle) {
			struct drm_mode_destroy_dumb destroy = { .handle = b->dumb.handle };
			if (request(fd, DRM_IOCTL_MODE_DESTROY_DUMB, &destroy))
				result = 1;
		}
	}
	if (call(__NR_close, fd, 0, 0, 0, 0, 0))
		result = 1;
	log_value("DRM_DEMO_EXIT", result);
	return result;
}

#ifndef LYA_DRM_DEMO_TEST
__attribute__((naked, noreturn)) void _start(void)
{
	__asm__ volatile("mov x0, sp\nbl lya_main\nmov x8, #94\nsvc #0\nb .");
}
#endif
