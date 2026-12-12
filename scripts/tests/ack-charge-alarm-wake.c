// SPDX-License-Identifier: GPL-2.0-only
/* One bounded BOOTTIME_ALARM wake, never touches charging or USB controls. */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>

static int64_t ns(clockid_t clock)
{
	struct timespec t;
	if (clock_gettime(clock, &t)) {
		perror("clock_gettime");
		exit(1);
	}
	return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

int main(int argc, char **argv)
{
	if (argc != 3)
		return 2;
	char *end;
	long seconds = strtol(argv[1], &end, 10);
	if (!*argv[1] || *end || seconds < 3 || seconds > 30)
		return 2;
	int timer = timerfd_create(CLOCK_BOOTTIME_ALARM, TFD_CLOEXEC);
	if (timer < 0) {
		perror("timerfd_create");
		return 1;
	}
	int64_t boot = ns(CLOCK_BOOTTIME), mono = ns(CLOCK_MONOTONIC);
	struct itimerspec spec = { .it_value = { .tv_sec = seconds } };
	if (timerfd_settime(timer, 0, &spec, NULL)) {
		perror("timerfd_settime");
		return 1;
	}
	int ready = open(argv[2], O_WRONLY | O_CREAT | O_EXCL | O_CLOEXEC, 0600);
	if (ready < 0) {
		perror("ready");
		return 1;
	}
	if (dprintf(ready, "armed boot_ns=%" PRId64 " seconds=%ld\n", boot, seconds) < 0 || close(ready))
		return 1;
	uint64_t count;
	ssize_t bytes;
	do {
		bytes = read(timer, &count, sizeof(count));
	} while (bytes < 0 && errno == EINTR);
	if (bytes != sizeof(count) || count != 1) {
		perror("timerfd_read");
		return 1;
	}
	int64_t elapsed = ns(CLOCK_BOOTTIME) - boot;
	int64_t monotonic_elapsed = ns(CLOCK_MONOTONIC) - mono;
	printf("ALARM_WAKE_PASS count=%" PRIu64 " boot_elapsed_ns=%" PRId64 " monotonic_elapsed_ns=%" PRId64 "\n",
		count, elapsed, monotonic_elapsed);
	return close(timer) ? 1 : 0;
}
