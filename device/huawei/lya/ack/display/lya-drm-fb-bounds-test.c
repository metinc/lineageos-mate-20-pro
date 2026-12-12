/* SPDX-License-Identifier: Apache-2.0 */
/* Create RAM framebuffer objects only; never set a mode or plane. */
#include <drm/drm.h>
#include <drm/drm_mode.h>
#include <drm/drm_fourcc.h>
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>

static int check(int fd, unsigned int width, unsigned int height, int expected)
{
	struct drm_mode_create_dumb dumb = { .width = width, .height = height, .bpp = 32 };
	struct drm_mode_fb_cmd2 fb = {
		.width = width, .height = height, .pixel_format = DRM_FORMAT_XRGB8888,
	};
	int ret, error, failed;

	if (ioctl(fd, DRM_IOCTL_MODE_CREATE_DUMB, &dumb)) {
		perror("CREATE_DUMB");
		return 1;
	}
	fb.handles[0] = dumb.handle;
	fb.pitches[0] = dumb.pitch;
	ret = ioctl(fd, DRM_IOCTL_MODE_ADDFB2, &fb);
	error = ret ? errno : 0;
	failed = error != expected;
	printf("FB_OBJECT %ux%u errno=%d expected=%d\n", width, height, error, expected);
	if (!ret && ioctl(fd, DRM_IOCTL_MODE_RMFB, &fb.fb_id)) {
		perror("RMFB");
		failed = 1;
	}
	struct drm_mode_destroy_dumb destroy = { .handle = dumb.handle };
	if (ioctl(fd, DRM_IOCTL_MODE_DESTROY_DUMB, &destroy)) {
		perror("DESTROY_DUMB");
		failed = 1;
	}
	return failed;
}

int main(int argc, char **argv)
{
	char name[64] = {};
	struct drm_version version = { .name_len = sizeof(name) - 1, .name = name };
	int failed;

	if (argc != 3 || strcmp(argv[1], "--run")) {
		fprintf(stderr, "usage: %s --run /dev/dri/cardN\n", argv[0]);
		return 64;
	}
	int fd = open(argv[2], O_RDWR | O_CLOEXEC);
	if (fd < 0) {
		perror("open DRM");
		return 1;
	}
	if (ioctl(fd, DRM_IOCTL_VERSION, &version) || strcmp(name, "lya-boot-display")) {
		fprintf(stderr, "Unexpected DRM driver\n");
		close(fd);
		return 1;
	}
	failed = check(fd, 1440, 72, 0);
	failed |= check(fd, 1920, 128, 0);
	failed |= check(fd, 1440, 3120, 0);
	failed |= check(fd, 4097, 1, EINVAL);
	close(fd);
	return failed ? 1 : 0;
}
