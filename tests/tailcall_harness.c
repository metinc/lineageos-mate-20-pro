/* Appended to the unchanged emitter excerpt; compiled with kernel flags.
 * Test setup alone is synthetic. The instruction generators and fragment
 * being executed come directly from the current kernel source.
 */
#define TEST_PAGE_SIZE 4096
#define FALLBACK_VALUE 0x1111
#define FIRST_VALUE 0x2222
#define LAST_VALUE 0x3333

unsigned long __stack_chk_guard = 0x3141592653589793UL;

static long test_syscall6(long nr, long a0, long a1, long a2,
			  long a3, long a4, long a5)
{
	register long x0 asm("x0") = a0;
	register long x1 asm("x1") = a1;
	register long x2 asm("x2") = a2;
	register long x3 asm("x3") = a3;
	register long x4 asm("x4") = a4;
	register long x5 asm("x5") = a5;
	register long x8 asm("x8") = nr;

	asm volatile("svc #0" : "+r"(x0) : "r"(x1), "r"(x2), "r"(x3),
		     "r"(x4), "r"(x5), "r"(x8) : "memory", "cc");
	return x0;
}

static __attribute__((noreturn)) void test_finish(int status)
{
	test_syscall6(93, status, 0, 0, 0, 0, 0);
	__builtin_unreachable();
}

void __attribute__((noreturn)) __stack_chk_fail(void)
{
	test_finish(90);
}

/* A generator diagnostic is a test failure, never silently ignored. */
int printk(const char *fmt, ...)
{
	test_finish(91);
}

void *memset(void *dst, int value, size_t len)
{
	unsigned char *p = dst;
	while (len--)
		*p++ = value;
	return dst;
}

void *memcpy(void *dst, const void *src, size_t len)
{
	unsigned char *d = dst;
	const unsigned char *s = src;
	while (len--)
		*d++ = *s++;
	return dst;
}

static void test_write(const void *data, unsigned long count)
{
	const char *p = data;
	long written;
	while (count) {
		written = test_syscall6(64, 1, (long)p, count, 0, 0, 0);
		if (written <= 0)
			test_finish(92);
		p += written;
		count -= written;
	}
}

static void *test_map(void)
{
	/* MAP_PRIVATE | MAP_ANONYMOUS, initially writable and non-executable. */
	long p = test_syscall6(222, 0, TEST_PAGE_SIZE, 3, 0x22, -1, 0);
	if (p < 0 && p >= -4095)
		test_finish(93);
	return (void *)p;
}

static void test_make_executable(void *p)
{
	/* Switch to read/execute after generation; never map writable code RXW. */
	if (test_syscall6(226, (long)p, TEST_PAGE_SIZE, 5, 0, 0, 0))
		test_finish(94);
}

static void test_target(u32 *image, unsigned int value)
{
	unsigned int i;
	/* An incorrect jump into the skipped prologue returns the wrong value,
	 * without accessing invalid memory or relying on a fault to fail. */
	for (i = 0; i < PROLOGUE_OFFSET; i++)
		image[i] = cpu_to_le32(i & 1 ? A64_RET(A64_LR) :
				      A64_MOVZ(1, A64_R(0), 0x4444, 0));
	image[i++] = cpu_to_le32(A64_MOVZ(1, A64_R(0), value, 0));
	image[i] = cpu_to_le32(A64_RET(A64_LR));
}

extern unsigned long tailcall_invoke(void *code, struct bpf_array *array,
		unsigned long index, unsigned long count, unsigned long *observed);

int tailcall_test_main(unsigned long argc, const char **argv)
{
	static struct bpf_prog first_prog, last_prog;
	struct bpf_array *array;
	struct jit_ctx sizing = { 0 }, actual = { 0 };
	const struct tailcall_case *test;
	unsigned long number = 0, count = 0, result, header[13];
	u32 *image, *first, *last;
	const char *p;
	int instructions;

	if (argc != 2)
		return 95;
	for (p = argv[1]; *p; p++) {
		if (*p < '0' || *p > '9')
			return 95;
		number = number * 10 + *p - '0';
	}
	if (number >= ARRAY_SIZE(tailcall_cases))
		return 95;
	test = &tailcall_cases[number];
	BUILD_BUG_ON(sizeof(*array) + 3 * sizeof(void *) > TEST_PAGE_SIZE);
	array = test_map();
	image = test_map();
	first = test_map();
	last = test_map();

	/* The real emitter has a sizing pass followed by a materializing pass. */
	if (emit_bpf_tail_call(&sizing))
		return 96;
	actual.image = image;
	if (emit_bpf_tail_call(&actual) || actual.idx != sizing.idx)
		return 96;
	instructions = actual.idx;
	emit(A64_MOVZ(1, A64_R(0), FALLBACK_VALUE, 0), &actual);
	emit(A64_RET(A64_LR), &actual);
	test_target(first, FIRST_VALUE);
	test_target(last, LAST_VALUE);
	test_make_executable(image);
	test_make_executable(first);
	test_make_executable(last);

	array->map.max_entries = 3;
	first_prog.bpf_func = (void *)first;
	last_prog.bpf_func = (void *)last;
	array->ptrs[0] = &first_prog;
	array->ptrs[1] = NULL;
	array->ptrs[2] = &last_prog;
	result = tailcall_invoke(image, array, test->index, test->count, &count);

	/* Binary observations are decoded by the runner, not an execution model. */
	header[0] = 0x5441494c43414c4cUL;
	header[1] = number;
	header[2] = result;
	header[3] = count;
	header[4] = test->expected_return;
	header[5] = test->expected_count;
	header[6] = instructions;
	header[7] = offsetof(struct bpf_array, map.max_entries);
	header[8] = offsetof(struct bpf_array, ptrs);
	header[9] = offsetof(struct bpf_prog, bpf_func);
	header[10] = sizeof(struct bpf_array);
	header[11] = sizeof(struct bpf_prog);
	header[12] = PROLOGUE_OFFSET;
	test_write(header, sizeof(header));
	test_write(image, actual.idx * sizeof(u32));
	return result != test->expected_return || count != test->expected_count;
}
