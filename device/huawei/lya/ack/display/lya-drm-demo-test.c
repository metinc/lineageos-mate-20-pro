/* SPDX-License-Identifier: Apache-2.0 */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define LYA_DRM_DEMO_TEST
#include "lya-drm-demo.c"

static unsigned int operations, fail_at, presented, allocated, padded;
static int wrong_driver;
static void *maps[2];
static size_t sizes[2];

long lya_demo_syscall(long n, long a, long b, long c, long d, long e, long f)
{
	(void)d;
	(void)e;
	(void)f;
	if (n == __NR_write)
		return c;
	if (++operations == fail_at)
		return -5;
	if (n == __NR_openat) {
		assert(a == -100 && !strcmp((char *)b, "/dev/dri/card0"));
		return 7;
	}
	if (n == __NR_close) {
		assert(a == 7);
		return 0;
	}
	if (n == __NR_clock_nanosleep) {
		long *delay = (long *)c;
		assert(a == 1 && !b && ((delay[0] == 0 && delay[1] == 500000000) ||
					(delay[0] == 8 && !delay[1])));
		return 0;
	}
	if (n == __NR_mmap) {
		unsigned int i = allocated - 1;
		assert(i < 2 && !a && c == 3 && d == 1 && e == 7 && b > 0);
		maps[i] = calloc(1, b);
		assert(maps[i]);
		sizes[i] = b;
		return (long)maps[i];
	}
	if (n == __NR_munmap) {
		for (unsigned int i = 0; i < 2; i++)
			if (maps[i] == (void *)a) {
				assert(b == (long)sizes[i]);
				free(maps[i]);
				maps[i] = NULL;
				return 0;
			}
		assert(0);
	}
	assert(n == __NR_ioctl && a == 7);
	unsigned long command = b;
	if (command == DRM_IOCTL_VERSION) {
		struct drm_version *v = (void *)c;
		const char *name = wrong_driver ? "another-drm-driver" : "lya-boot-display";
		assert(v->name_len >= strlen(name));
		memcpy(v->name, name, strlen(name));
		return 0;
	}
	if (command == DRM_IOCTL_MODE_GETRESOURCES) {
		struct drm_mode_card_res *r = (void *)c;
		assert(r->count_crtcs == 4 && r->count_connectors == 4);
		*(__u32 *)(unsigned long)r->crtc_id_ptr = 11;
		*(__u32 *)(unsigned long)r->connector_id_ptr = 12;
		r->count_crtcs = r->count_connectors = 1;
		return 0;
	}
	if (command == DRM_IOCTL_MODE_GETCONNECTOR) {
		struct drm_mode_get_connector *r = (void *)c;
		assert(r->connector_id == 12);
		if ((r->count_encoders && !r->encoders_ptr) ||
		    (r->count_props && (!r->props_ptr || !r->prop_values_ptr)))
			return -14;
		r->connection = 1;
		if (r->modes_ptr) {
			assert(r->count_modes == 8);
			struct drm_mode_modeinfo *m = (void *)(unsigned long)r->modes_ptr;
			m->hdisplay = 1440;
			m->vdisplay = 3120;
		} else {
			assert(!r->count_modes);
		}
		r->count_modes = 1;
		r->count_encoders = 1;
		r->count_props = 6;
		return 0;
	}
	if (command == DRM_IOCTL_MODE_CREATE_DUMB) {
		struct drm_mode_create_dumb *r = (void *)c;
		assert(r->width == 1440 && r->height == 3120 && r->bpp == 32 && allocated < 2);
		r->handle = ++allocated;
		r->pitch = 5760 + padded;
		r->size = (__u64)r->pitch * r->height;
		return 0;
	}
	if (command == DRM_IOCTL_MODE_MAP_DUMB) {
		struct drm_mode_map_dumb *r = (void *)c;
		assert(r->handle && r->handle <= allocated);
		r->offset = r->handle * 4096;
		return 0;
	}
	if (command == DRM_IOCTL_MODE_ADDFB2) {
		struct drm_mode_fb_cmd2 *r = (void *)c;
		assert(r->pixel_format == DRM_FORMAT_XRGB8888 && r->handles[0] == allocated);
		r->fb_id = 100 + allocated;
		return 0;
	}
	if (command == DRM_IOCTL_MODE_SETCRTC) {
		struct drm_mode_crtc *r = (void *)c;
		assert(r->crtc_id == 11 && r->count_connectors == 1 && r->mode_valid);
		assert(*(__u32 *)(unsigned long)r->set_connectors_ptr == 12);
		unsigned int i = r->fb_id - 101;
		assert(i < 2 && maps[i]);
		unsigned int pitch = 5760 + padded;
		__u32 *row = (void *)((char *)maps[i] + 100 * pitch);
		assert(row[200] == 0xffff0000 && row[700] == 0xff00ff00 && row[1200] == 0xff0000ff);
		row = (void *)((char *)maps[i] + 1500 * pitch);
		assert(row[presented * 240 + 10] == 0xffffffff);
		presented++;
		return 0;
	}
	assert(command == DRM_IOCTL_MODE_RMFB || command == DRM_IOCTL_MODE_DESTROY_DUMB);
	return 0;
}

static void reset(unsigned int failure)
{
	for (unsigned int i = 0; i < 2; i++) {
		free(maps[i]);
		maps[i] = NULL;
	}
	memset(buffers, 0, sizeof(buffers));
	memset(driver_name, 0, sizeof(driver_name));
	operations = allocated = presented = 0;
	fail_at = failure;
	wrong_driver = padded = 0;
}

int main(void)
{
	unsigned long stack[] = { 2, (unsigned long)"lya-drm-demo", (unsigned long)"--show", 0 };
	reset(0);
	assert(lya_main(stack) == 0 && presented == 5);
	unsigned int total = operations, cases = 1;
	reset(0);
	padded = 128;
	assert(lya_main(stack) == 0 && presented == 5);
	cases++;
	for (unsigned int failure = 1; failure <= total; failure++) {
		reset(failure);
		assert(lya_main(stack) == 1);
		cases++;
	}
	reset(0);
	wrong_driver = 1;
	assert(lya_main(stack) == 1 && !allocated && !presented);
	cases++;
	reset(0);
	stack[0] = 1;
	assert(lya_main(stack) == 64 && !operations);
	cases++;
	reset(0);
	struct drm_mode_get_connector stale = { .connector_id = 12, .count_encoders = 1, .count_props = 6 };
	assert(lya_demo_syscall(__NR_ioctl, 7, DRM_IOCTL_MODE_GETCONNECTOR, (long)&stale, 0, 0, 0) == -14);
	cases++;
	reset(0);
	printf("DRM_DEMO_HOST_TEST_PASS %u cases; pitch, pixels, driver guard and all syscall failure positions\n", cases);
}
