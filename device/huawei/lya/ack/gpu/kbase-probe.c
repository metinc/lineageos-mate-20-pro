// SPDX-License-Identifier: Apache-2.0
/* Native check of the Mali Job Manager device, with no display or EGL clients. */
#include <asm/unistd.h>
#include <linux/fcntl.h>
#include <linux/ioctl.h>
#include <linux/mman.h>
#include <linux/poll.h>
#include <linux/time_types.h>
#include <stddef.h>
#include <stdint.h>

struct kbase_version {
	uint16_t major, minor;
};

struct kbase_properties {
	uint64_t buffer;
	uint32_t size, flags;
};

union kbase_allocation {
	struct { uint64_t va_pages, commit_pages, extension, flags; } in;
	struct { uint64_t flags, gpu_va; } out;
};

struct kbase_sync {
	uint64_t handle, address, size;
	uint8_t type, padding[7];
};

#define KBASE_VERSION _IOWR(0x80, 0, struct kbase_version)
#define KBASE_SET_FLAGS _IOW(0x80, 1, uint32_t)
#define KBASE_SUBMIT _IOW(0x80, 2, struct kbase_submit)
#define KBASE_PROPERTIES _IOW(0x80, 3, struct kbase_properties)
#define KBASE_ALLOC _IOWR(0x80, 5, union kbase_allocation)
#define KBASE_SYNC _IOW(0x80, 15, struct kbase_sync)
#define KBASE_PAGE_SIZE 4096
#define KBASE_TRACKING_HANDLE (3 * KBASE_PAGE_SIZE)
#define KBASE_CACHED_CPU (1U << 12)
#define KBASE_SAME_VA (1U << 13)
#define KBASE_VALUE_WRITEBACK (1U << 4)
#define KBASE_SYNC_TO_CPU (1U << 1)
#define KBASE_R16_SCRAMBLE (1U << 22)
#define KBASE_R18_SCRAMBLE (1U << 26)

struct kbase_submit {
	uint64_t atoms;
	uint32_t count, stride;
};

struct kbase_atom {
	uint64_t job, user_data[2], external_resources;
	uint16_t external_count;
	uint8_t jit_ids[2], dependencies[4];
	uint8_t id, priority, device, slot;
	uint32_t requirements;
	uint8_t padding[8];
};

struct kbase_event {
	uint32_t code;
	uint8_t id, padding[3];
	uint64_t user_data[2];
};

_Static_assert(sizeof(struct kbase_atom) == 56 && offsetof(struct kbase_atom, requirements) == 44,
	       "Job Manager v2 atom layout");
_Static_assert(sizeof(struct kbase_event) == 24, "Job Manager v2 event layout");

static uint8_t properties[8192];

static long call6(long nr, long arg0, long arg1, long arg2, long arg3, long arg4, long arg5)
{
	register long x0 __asm__("x0") = arg0;
	register long x1 __asm__("x1") = arg1;
	register long x2 __asm__("x2") = arg2;
	register long x3 __asm__("x3") = arg3;
	register long x4 __asm__("x4") = arg4;
	register long x5 __asm__("x5") = arg5;
	register long x8 __asm__("x8") = nr;

	__asm__ volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3), "r"(x4),
			 "r"(x5), "r"(x8) : "memory");
	return x0;
}

#define call(nr, a, b, c) call6(nr, a, b, c, 0, 0, 0)
#define SAY(text) call(__NR_write, 1, (long)(text), sizeof(text) - 1)

static void print_word(uint32_t value)
{
	char out[] = "0x00000000\n";
	unsigned int i;

	for (i = 0; i < 8; i++)
		out[9 - i] = "0123456789abcdef"[(value >> (4 * i)) & 15];
	SAY(out);
}

static uint32_t word(const uint8_t *bytes)
{
	return bytes[0] | (uint32_t)bytes[1] << 8 |
	       (uint32_t)bytes[2] << 16 | (uint32_t)bytes[3] << 24;
}

static uint32_t read_gpu_id(unsigned int size)
{
	unsigned int offset = 0;

	while (size - offset >= 4) {
		uint32_t key = word(properties + offset);
		unsigned int length = 1U << (key & 3);

		offset += 4;
		if (size - offset < length)
			break;
		if ((key >> 2) == 55 && (length == 4 || (length == 8 && !word(properties + offset + 4))))
			return word(properties + offset);
		offset += length;
	}
	return 0;
}

static long map_allocation(long fd, unsigned int pages, uint64_t flags)
{
	union kbase_allocation mem = { .in = { pages, pages, 0, flags | 0xf | KBASE_SAME_VA } };
	long ret = call(__NR_ioctl, fd, KBASE_ALLOC, (long)&mem);

	if (ret || !mem.out.gpu_va) {
		SAY("KBase memory allocation failed: ");
		print_word(ret);
		return ret ? ret : -1;
	}
	SAY("KBASE_ALLOCATION_FLAGS=");
	print_word(mem.out.flags);
	return call6(__NR_mmap, 0, pages * KBASE_PAGE_SIZE, PROT_READ | PROT_WRITE,
		     MAP_SHARED, fd, mem.out.gpu_va);
}

static int write_value_job(long fd, uint64_t scramble, uint32_t stride)
{
	const uint64_t expected = UINT64_C(0x1122334455667788);
	struct kbase_atom atom = { .id = 1, .requirements = KBASE_VALUE_WRITEBACK };
	struct kbase_submit submit = { (uintptr_t)&atom, 1, stride };
	struct kbase_event event;
	struct pollfd pollfd = { .fd = fd, .events = POLLIN };
	const struct __kernel_timespec timeout = { .tv_sec = 3 };
	volatile uint32_t *descriptor;
	volatile uint64_t *result;
	long mapped = map_allocation(fd, 1, 0);
	long target = mapped, ret;

	if (mapped <= 0) {
		SAY("KBase memory mapping failed: ");
		print_word(mapped);
		return 8;
	}
	SAY("KBASE_CONTEXT_AND_ALLOCATION_PASS\n");
	if (scramble) {
		target = map_allocation(fd, 2, KBASE_CACHED_CPU | scramble);
		if (target <= 0) {
			SAY("KBase scrambled pages unavailable: ");
			print_word(target);
			return 12;
		}
		SAY("KBASE_SCRAMBLED_ALLOCATION_AND_MMAP_PASS\n");
	}
	descriptor = (volatile uint32_t *)mapped;
	result = (volatile uint64_t *)(target + (scramble ? KBASE_PAGE_SIZE : 0) + 128);
	/* Bifrost 64-bit job header followed by its Write Value payload. */
	descriptor[4] = (1U << 16) | (2U << 1) | 1;
	descriptor[8] = (uintptr_t)result;
	descriptor[9] = (uintptr_t)result >> 32;
	descriptor[10] = 7; /* Immediate 64. */
	descriptor[12] = (uint32_t)expected;
	descriptor[13] = expected >> 32;
	__asm__ volatile("dmb ish" ::: "memory");
	atom.job = mapped;
	ret = call(__NR_ioctl, fd, KBASE_SUBMIT, (long)&submit);
	if (ret) {
		SAY("KBase job submission failed: ");
		print_word(ret);
		return 9;
	}
	if (call(__NR_ppoll, (long)&pollfd, 1, (long)&timeout) != 1 ||
	    call(__NR_read, fd, (long)&event, sizeof(event)) != sizeof(event)) {
		SAY("KBase write-value job timed out\n");
		return 10;
	}
	SAY("KBASE_JOB_EVENT=");
	print_word(event.code);
	if (scramble && event.code == 1) {
		struct kbase_sync sync = { .handle = target, .address = target,
					  .size = 2 * KBASE_PAGE_SIZE, .type = KBASE_SYNC_TO_CPU };

		ret = call(__NR_ioctl, fd, KBASE_SYNC, (long)&sync);
		if (ret) {
			SAY("KBase allocation cache sync failed: ");
			print_word(ret);
			return 13;
		}
	}
	__asm__ volatile("dmb ish" ::: "memory");
	if (event.code != 1 || event.id != atom.id || *result != expected) {
		SAY("KBase write-value job result mismatch\n");
		return 11;
	}
	if (scramble)
		SAY("KBASE_SCRAMBLED_WRITE_VALUE_PASS\n");
	else
		SAY("KBASE_WRITE_VALUE_PASS\n");
	return 0;
}

static int probe(uint16_t minor)
{
	struct kbase_version version = { 11, minor };
	struct kbase_properties props = { 0 };
	uint32_t context_flags = 0;
	uint32_t id;
	long size, ret;
	long fd = call(__NR_openat, AT_FDCWD, (long)"/dev/mali0", O_RDWR | O_NONBLOCK | O_CLOEXEC);

	if (fd < 0) {
		SAY("Cannot open /dev/mali0\n");
		return 1;
	}
	ret = call(__NR_ioctl, fd, KBASE_VERSION, (long)&version);
	if (ret < 0 || version.major != 11 ||
	    (version.minor != 13 && version.minor != minor)) {
		SAY("KBase version check failed\n");
		return 2;
	}
	SAY("KBASE_API_11_MINOR=");
	print_word(version.minor);
	if (call(__NR_ioctl, fd, KBASE_SET_FLAGS, (long)&context_flags)) {
		SAY("KBase context check failed\n");
		return 6;
	}
	size = call(__NR_ioctl, fd, KBASE_PROPERTIES, (long)&props);
	if (size <= 0 || size > (long)sizeof(properties)) {
		SAY("KBase property size check failed: ");
		print_word(size);
		return 3;
	}
	props.buffer = (uintptr_t)properties;
	props.size = size;
	ret = call(__NR_ioctl, fd, KBASE_PROPERTIES, (long)&props);
	if (ret != size) {
		SAY("KBase property read failed\n");
		return 4;
	}
	id = read_gpu_id(size);
	SAY("KBASE_RAW_GPU_ID=");
	print_word(id);
	if ((id >> 16) != 0x7211)
		return 5;
	if (version.minor == 13 &&
	    call6(__NR_mmap, 0, KBASE_PAGE_SIZE, PROT_NONE, MAP_SHARED, fd, KBASE_TRACKING_HANDLE) <= 0) {
		SAY("Stock KBase mapping context setup failed\n");
		return 15;
	}
	if (version.minor == 49) {
		union kbase_allocation rejected = {
			.in = { 2, 2, 0, 0xf | KBASE_CACHED_CPU | KBASE_SAME_VA | KBASE_R18_SCRAMBLE }
		};

		if (!call(__NR_ioctl, fd, KBASE_ALLOC, (long)&rejected)) {
			SAY("Modern KBase accepted an import flag on native allocation\n");
			return 14;
		}
		SAY("KBASE_MODERN_ALLOCATION_FLAGS_PASS\n");
	}
	uint64_t scramble = version.minor == 13 ? KBASE_R16_SCRAMBLE :
			    version.minor == 16 ? KBASE_R18_SCRAMBLE : 0;
	uint32_t stride = sizeof(struct kbase_atom);

	if (version.minor == 13)
		stride = offsetof(struct kbase_atom, padding);
	int status = write_value_job(fd, scramble, stride);

	call(__NR_close, fd, 0, 0);
	if (!status && version.minor == 49)
		return probe(16);
	return status;
}

__attribute__((noreturn)) void _start(void)
{
	call(__NR_exit, probe(49), 0, 0);
	__builtin_unreachable();
}
