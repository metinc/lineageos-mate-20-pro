/* SPDX-License-Identifier: GPL-2.0-only */
/* Standalone EMUI 9 board-budget policy for the opt-in ACK allocator. */
#define _POSIX_C_SOURCE 200809L
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/file.h>
#include <time.h>
#include <unistd.h>

#include "lya-board-budget.h"

#define INTERVAL_S 5
#define FRAME_SAMPLES 5

static volatile sig_atomic_t stopping;

static void stop(int unused)
{
	(void)unused;
	stopping = 1;
}

static bool read_number(int fd, int *number)
{
	char text[32], *end;
	ssize_t size = pread(fd, text, sizeof(text) - 1, 0);
	long value;

	if (size <= 0 || size == sizeof(text) - 1)
		return false;
	text[size] = '\0';
	errno = 0;
	value = strtol(text, &end, 10);
	if (errno || end == text || *end != '\n' || end[1] ||
	    value < INT_MIN || value > INT_MAX)
		return false;
	*number = value;
	return true;
}

static bool write_budget(int fd, int budget)
{
	char text[32];
	int length = snprintf(text, sizeof(text), "%d\n", budget);
	int actual;

	return pwrite(fd, text, length, 0) == length &&
	       read_number(fd, &actual) && actual == budget;
}

int main(int argc, char **argv)
{
	struct sigaction action = { .sa_handler = stop };
	const struct timespec interval = { .tv_sec = INTERVAL_S };
	int frame_fd, brightness_fd, budget_fd, original, applied, current;
	unsigned int level = 0, samples = 0, changes = 0, read_errors = 0;
	int64_t last_sample_ns = 0;
	int peak_frame_mc = INT_MIN, result = EXIT_SUCCESS;
	bool restored;

	if (argc != 4) {
		fprintf(stderr, "Usage: %s SHELL_FRAME_TEMP ACTUAL_BRIGHTNESS BOARD_SUSTAINABLE_POWER\n", argv[0]);
		return EXIT_FAILURE;
	}
	frame_fd = open(argv[1], O_RDONLY | O_CLOEXEC);
	brightness_fd = open(argv[2], O_RDONLY | O_CLOEXEC);
	budget_fd = open(argv[3], O_RDWR | O_CLOEXEC);
	if (frame_fd < 0 || brightness_fd < 0 || budget_fd < 0 ||
	    flock(budget_fd, LOCK_EX | LOCK_NB) ||
	    !read_number(budget_fd, &original) || original <= 0) {
		fputs("Cannot open the frame, panel and board policy inputs\n", stderr);
		return EXIT_FAILURE;
	}
	applied = original;
	sigemptyset(&action.sa_mask);
	if (sigaction(SIGTERM, &action, NULL) || sigaction(SIGINT, &action, NULL))
		return EXIT_FAILURE;

	while (!stopping) {
		struct timespec now;
		int64_t now_ns;
		int frame, brightness, next;

		if (clock_gettime(CLOCK_BOOTTIME, &now)) {
			result = EXIT_FAILURE;
			break;
		}
		now_ns = now.tv_sec * INT64_C(1000000000) + now.tv_nsec;
		if (now_ns - last_sample_ns >= 2 * INTERVAL_S * INT64_C(1000000000))
			samples = 0;
		if (!read_number(frame_fd, &frame) || !read_number(brightness_fd, &brightness) ||
		    brightness < 0) {
			samples = 0;
			++read_errors;
			goto wait;
		}
		last_sample_ns = now_ns;
		/* The first four frame reads after an estimator reset are battery temperature. */
		if (samples < FRAME_SAMPLES)
			++samples;
		if (samples < FRAME_SAMPLES)
			goto wait;
		if (frame > peak_frame_mc)
			peak_frame_mc = frame;
		next = lya_board_budget(&level, frame, brightness != 0);
		if (next != applied) {
			if (!read_number(budget_fd, &current) || current != applied) {
				result = EXIT_FAILURE;
				break;
			}
			applied = next;
			if (!write_budget(budget_fd, applied)) {
				result = EXIT_FAILURE;
				break;
			}
			++changes;
		}
wait:
		if (!stopping)
			nanosleep(&interval, NULL);
	}

	restored = read_number(budget_fd, &current) &&
		   (current == original || (current == applied && write_budget(budget_fd, original)));
	fprintf(stderr, "board_budget changes=%u read_errors=%u peak_frame_mc=%d last=%d restored=%d\n",
		changes, read_errors, peak_frame_mc, applied, restored);
	return restored ? result : EXIT_FAILURE;
}
