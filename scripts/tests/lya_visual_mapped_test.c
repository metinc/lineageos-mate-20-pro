/* Freestanding AArch64/QEMU tests of the production C object.
 * Mock early-ioremap returns virtual aliases; physical addresses are unmapped.
 * No device access or privileged MMU emulation.
 */
typedef unsigned int u32;
typedef unsigned long u64;
typedef unsigned char u8;
extern int check_marker(void);
#define ALIAS 0x100000000UL
#define LOGO 0x36500000UL
#define LOGO_SIZE 0x3f00000UL
#define FRAME_SIZE (1440UL * 3120 * 4)
#define DSS 0xe8600000UL
#define RDMA (DSS + 0x50000)
#define LDI (DSS + 0x7d000)
#define PSTORE 0x2f860000UL
#define FDT 0x10000000UL
#define REG(a) (*(volatile u32 *)((a) + ALIAS))
#define CHECK(x) do { if (!(x)) return __LINE__; } while (0)

void *memcpy(void *to, const void *from, u64 size)
{
    for (u64 i = 0; i < size; i++) ((u8 *)to)[i] = ((const u8 *)from)[i];
    return to;
}

static long syscall6(long n, long a, long b, long c, long d, long e, long f)
{
    register long x8 __asm__("x8") = n;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    register long x3 __asm__("x3") = d;
    register long x4 __asm__("x4") = e;
    register long x5 __asm__("x5") = f;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2),
                     "r"(x3), "r"(x4), "r"(x5) : "memory");
    return x0;
}
static int map(u64 addr, u64 size)
{
    return (u64)syscall6(222, addr + ALIAS, size, 3, 0x32, -1, 0) == addr + ALIAS;
}
static void fill(u64 addr, u64 size, u8 value)
{
    for (u64 i = 0; i < size; i++) ((volatile u8 *)(addr + ALIAS))[i] = value;
}
static int equal_bytes(u64 addr, u64 size, u8 value)
{
    for (u64 i = 0; i < size; i++) if (((volatile u8 *)(addr + ALIAS))[i] != value) return 0;
    return 1;
}
static unsigned init_calls, map_calls, active, fail_call, mock_error;
static void *mapped_ptrs[7];
static u64 mapped_sizes[7];
void early_ioremap_init(void)
{
    if (init_calls++ || active || map_calls) mock_error = 1;
}
void *early_ioremap(u64 phys, u64 size)
{
    if (init_calls != 1 || active >= 7 || !size ||
        ((phys & 4095) + size + 4095) / 4096 > 64) {
        mock_error = 2; return 0;
    }
    ++map_calls;
    if (map_calls == fail_call) return 0;
    int valid = (size == 4096 && (phys == RDMA || phys == LDI || phys == PSTORE));
    if (size == 32 * 5760 && phys >= LOGO && phys + size <= LOGO + LOGO_SIZE)
        valid = 1;
    if (!valid) { mock_error = 3; return 0; }
    for (unsigned i = 0; i < 7; i++) if (!mapped_ptrs[i]) {
        mapped_ptrs[i] = (void *)(phys + ALIAS); mapped_sizes[i] = size; active++;
        return mapped_ptrs[i];
    }
    mock_error = 4; return 0;
}
void early_iounmap(void *ptr, u64 size)
{
    for (unsigned i = 0; i < 7; i++) if (mapped_ptrs[i] == ptr) {
        if (mapped_sizes[i] != size) mock_error = 5;
        mapped_ptrs[i] = 0; active--; return;
    }
    mock_error = 6;
}
static int mappings_ok(void) { return init_calls == 1 && !active && !mock_error; }
static void setup(u32 base)
{
    init_calls = map_calls = active = fail_call = mock_error = 0;
    for (unsigned i = 0; i < 7; i++) mapped_ptrs[i] = 0;
    fill(DSS, 0xc0000, 0);
    fill(PSTORE, 4096, 0x5a);
    REG(FDT) = 0xedfe0dd0;
    REG(RDMA + 0x1c) = 0x28;
    REG(RDMA + 0x60) = base;
    REG(RDMA + 0x64) = 360;
    REG(RDMA + 0x08) = 359;
    REG(RDMA + 0x0c) = 3119;
    REG(RDMA + 0xd4) = 0xf001;
    REG(LDI + 0x24) = 0x52a0;
    REG(LDI + 0x48) = 0xabc0;
}
static int record_ok(char status)
{
    u32 len = REG(PSTORE + 8);
    if (REG(PSTORE) != 0x43474244 || REG(PSTORE + 4) != len || len > 512) return 0;
    if (((u8 *)(PSTORE + ALIAS + 12))[21] != status) return 0;
    return equal_bytes(PSTORE + 12 + len, 4096 - 12 - len, 0x5a);
}
static int check_mmio(int changed, u32 base, u32 mutation_off, u32 mutation_val)
{
    for (u64 p = DSS; p < DSS + 0xc0000; p += 4) {
        u32 expected = 0;
        if (p == RDMA + 0x1c) expected = 0x28;
        if (p == RDMA + 0x60) expected = base;
        if (p == RDMA + 0x64) expected = 360;
        if (p == RDMA + 0x08) expected = 359;
        if (p == RDMA + 0x0c) expected = 3119;
        if (p == RDMA + 0xd4) expected = 0xf001;
        if (p == LDI + 0x24) expected = 0x52a0 | changed;
        if (p == LDI + 0x48) expected = 0xabc0 | changed;
        if (p == RDMA + mutation_off) expected = mutation_val;
        if (REG(p) != expected) return 0;
    }
    return 1;
}
static int check_pixels(u32 base)
{
    for (u64 p = LOGO; p < LOGO + LOGO_SIZE; p += 4) {
        u32 expected = 0x5a5a5a5a;
        if (p >= base && p < base + FRAME_SIZE) {
            u64 index = (p - base) / 4, x = index % 1440, y = index / 1440;
            if (x >= 160 && x < 1280 && y >= 1024 && y < 1152) expected = 0xff00ffff;
        }
        if (REG(p) != expected) return 0;
    }
    return 1;
}
int test_main(void)
{
    CHECK(map(LOGO, LOGO_SIZE)); CHECK(map(DSS, 0xc0000));
    CHECK(map(PSTORE, 4096)); CHECK(map(FDT, 4096));
    const u32 bases[] = {LOGO, LOGO + FRAME_SIZE, LOGO + LOGO_SIZE - FRAME_SIZE};
    for (unsigned i = 0; i < sizeof(bases)/sizeof(*bases); i++) {
        setup(bases[i]); fill(LOGO, LOGO_SIZE, 0x5a);
        CHECK(check_marker() == 0);
        CHECK(record_ok('U')); CHECK(mappings_ok()); CHECK(map_calls == 7);
        CHECK(check_pixels(bases[i]));
        CHECK(check_mmio(1, bases[i], 0xffff, 0));
    }
    const u32 mutations[][2] = {
        {0x1c, 0}, {0x1c, 0x29}, {0x1c, 0x128}, {0x1c, 0x228},
        {0x64, 359}, {0x64, 361}, {0x64, 0xffffffff},
        {0x00, 1}, {0x04, 1}, {0x08, 358}, {0x08, 360}, {0x0c, 3120},
        {0xd4, 0}, {0xd4, 0x101}, {0xd8, 1},
        {0xd4, 1}, {0xd4, 0xf000}, {0xd4, 0xf005},
        {0x60, LOGO-16}, {0x60, LOGO+1}, {0x60, LOGO+LOGO_SIZE-FRAME_SIZE+16},
        {0x60, 0xfffffff0}, {0x60, 0},
    };
    fill(LOGO, LOGO_SIZE, 0x5a);
    for (unsigned i = 0; i < sizeof(mutations)/sizeof(*mutations); i++) {
        setup(LOGO); REG(RDMA + mutations[i][0]) = mutations[i][1];
        CHECK(check_marker() == 0); CHECK(record_ok('S')); CHECK(mappings_ok()); CHECK(map_calls == 2);
        CHECK(check_mmio(0, LOGO, mutations[i][0], mutations[i][1]));
        CHECK(equal_bytes(LOGO, LOGO_SIZE, 0x5a));
    }
    for (unsigned fail = 1; fail <= 7; fail++) {
        setup(LOGO); fail_call = fail;
        CHECK(check_marker() == 0); CHECK(mappings_ok()); CHECK(map_calls == fail);
        if (fail == 1) CHECK(equal_bytes(PSTORE, 4096, 0x5a));
        else CHECK(record_ok('F'));
        CHECK(check_mmio(0, LOGO, 0xffff, 0));
        CHECK(equal_bytes(LOGO, LOGO_SIZE, 0x5a));
    }
    const char ok[] = "PASS: 33 mapped checkpoint cases; exact object, ABI, guards, pixels, MMIO, all allocation failures and cleanup\n";
    syscall6(64, 1, (long)ok, sizeof(ok)-1, 0, 0, 0);
    return 0;
}
