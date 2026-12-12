/* SPDX-License-Identifier: GPL-2.0-only
 * Freestanding ARM64 test for the two initial BPF backports.
 * Requires root/CAP_SYS_ADMIN. Creates temporary maps and verifies programs;
 * never pins maps or attaches a program to traffic, cgroups or an interface.
 */
#include <linux/bpf.h>
#include <asm/unistd.h>

typedef __SIZE_TYPE__ usize;
static int map_fd = -1;
static char verifier_log[16384];

void *memset(void *p, int value, usize n)
{
    volatile unsigned char *b = p;
    while (n--) *b++ = value;
    return p;
}

void *memcpy(void *to, const void *from, usize n)
{
    volatile unsigned char *out = to;
    const unsigned char *in = from;
    while (n--) *out++ = *in++;
    return to;
}

static long syscall3(long nr, long a, long b, long c)
{
    register long x8 __asm__("x8") = nr;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory", "cc");
    return x0;
}

static void print(const char *s)
{
    usize n = 0;
    while (s[n]) n++;
    while (n) {
        long written = syscall3(__NR_write, 1, (long)s, n);
        if (written == -4) continue;
        if (written <= 0) break;
        s += written; n -= written;
    }
}

static void number(long n)
{
    char b[24]; unsigned i = sizeof(b) - 1; b[i] = 0;
    unsigned long v = n < 0 ? (unsigned long)(-(n + 1)) + 1 : (unsigned long)n;
    do { b[--i] = '0' + v % 10; v /= 10; } while (v);
    if (n < 0) b[--i] = '-';
    print(b + i);
}

__attribute__((noreturn)) static void finish(int status)
{
    if (map_fd >= 0) syscall3(__NR_close, map_fd, 0, 0);
    syscall3(__NR_exit, status, 0, 0);
    __builtin_unreachable();
}

static void require(const char *name, long actual, long expected)
{
    if (actual == expected) return;
    print("FAIL "); print(name); print(" result="); number(actual);
    print(" expected="); number(expected); print("\n");
    if (verifier_log[0]) { print(verifier_log); print("\n"); }
    finish(1);
}

static long bpf(unsigned cmd, union bpf_attr *attr)
{
    return syscall3(__NR_bpf, cmd, (long)attr, sizeof(*attr));
}

struct key { __u32 prefixlen; __u8 data[24]; };
static long operation(unsigned cmd, struct key *key, void *value, unsigned flags)
{
    union bpf_attr attr = {0};
    attr.map_fd = map_fd; attr.key = (unsigned long)key;
    attr.value = (unsigned long)value; attr.flags = flags;
    return bpf(cmd, &attr);
}

static void check_map(void)
{
    union bpf_attr attr = {0};
    attr.map_type = BPF_MAP_TYPE_LPM_TRIE; attr.key_size = sizeof(struct key);
    attr.value_size = 1; attr.max_entries = 2; attr.map_flags = BPF_F_NO_PREALLOC;
    long fd = bpf(BPF_MAP_CREATE, &attr);
    if (fd < 0) { print("Map creation requires root/CAP_SYS_ADMIN and the candidate kernel.\n"); require("create LPM map", fd, 0); }
    map_fd = fd;
    struct key a = {8, {192}}, b = {16, {192,168}}, c = {16, {10,1}};
    struct key query = {192, {192,168,1}}, next = {0}, bad = {193, {0}};
    __u8 value = 11, result = 0;
    require("insert parent",operation(BPF_MAP_UPDATE_ELEM,&a,&value,BPF_NOEXIST),0);
    value = 22;
    require("insert child",operation(BPF_MAP_UPDATE_ELEM,&b,&value,BPF_NOEXIST),0);
    require("longest prefix lookup",operation(BPF_MAP_LOOKUP_ELEM,&query,&result,0),0);
    require("child value",result,22);
    value = 33;
    require("replace in full map",operation(BPF_MAP_UPDATE_ELEM,&b,&value,BPF_EXIST),0);
    require("updated lookup",operation(BPF_MAP_LOOKUP_ELEM,&query,&result,0),0);
    require("updated value",result,33);
    require("full new insertion",operation(BPF_MAP_UPDATE_ELEM,&c,&value,BPF_ANY),-28);
    require("existing NOEXIST",operation(BPF_MAP_UPDATE_ELEM,&b,&value,BPF_NOEXIST),-17);
    require("invalid prefix update",operation(BPF_MAP_UPDATE_ELEM,&bad,&value,BPF_ANY),-22);
    require("invalid prefix lookup",operation(BPF_MAP_LOOKUP_ELEM,&bad,&result,0),-2);
    require("first key",operation(BPF_MAP_GET_NEXT_KEY,0,&next,0),0);
    require("first prefix",next.prefixlen,16);
    require("next key",operation(BPF_MAP_GET_NEXT_KEY,&b,&next,0),0);
    require("parent prefix",next.prefixlen,8);
    require("iteration end",operation(BPF_MAP_GET_NEXT_KEY,&a,&next,0),-2);
    require("delete child",operation(BPF_MAP_DELETE_ELEM,&b,0,0),0);
    require("parent fallback",operation(BPF_MAP_LOOKUP_ELEM,&query,&result,0),0);
    require("fallback value",result,11);
    require("delete parent",operation(BPF_MAP_DELETE_ELEM,&a,0,0),0);
    require("empty map",operation(BPF_MAP_GET_NEXT_KEY,0,&next,0),-2);
    syscall3(__NR_close,map_fd,0,0); map_fd = -1;
    print("PASS LPM map syscalls, capacity, prefix matching and iteration\n");
}

static int contains(const char *s, const char *needle)
{
    for (; *s; s++) {
        unsigned i = 0;
        while (needle[i] && s[i] && needle[i] == s[i]) i++;
        if (!needle[i]) return 1;
    }
    return 0;
}

#define INS(code_, dst_, src_, off_, imm_) \
    { .code = (code_), .dst_reg = (dst_), .src_reg = (src_), .off = (off_), .imm = (imm_) }

static void check_program(unsigned type, int allowed)
{
    struct bpf_insn insns[] = {
        INS(BPF_ALU64 | BPF_MOV | BPF_K, 2, 0, 0, 0),
        INS(BPF_ALU64 | BPF_MOV | BPF_X, 3, 10, 0, 0),
        INS(BPF_ALU64 | BPF_ADD | BPF_K, 3, 0, 0, -8),
        INS(BPF_ALU64 | BPF_MOV | BPF_K, 4, 0, 0, 1),
        INS(BPF_ALU64 | BPF_MOV | BPF_K, 5, 0, 0, BPF_HDR_START_NET),
        INS(BPF_JMP | BPF_CALL, 0, 0, 0, BPF_FUNC_skb_load_bytes_relative),
        /* Verify that the helper marks its output byte as initialized. */
        INS(BPF_LDX | BPF_MEM | BPF_B, 0, 10, -8, 0),
        INS(BPF_ALU64 | BPF_MOV | BPF_K, 0, 0, 0, 1),
        INS(BPF_JMP | BPF_EXIT, 0, 0, 0, 0),
    };
    union bpf_attr attr = {0}; memset(verifier_log,0,sizeof(verifier_log));
    print("Checking verifier program type "); number(type); print("\n");
    attr.prog_type = type; attr.insn_cnt = sizeof(insns)/sizeof(insns[0]);
    attr.insns = (unsigned long)insns; attr.license = (unsigned long)"GPL";
    attr.log_buf = (unsigned long)verifier_log; attr.log_size = sizeof(verifier_log); attr.log_level = 1;
    long fd = bpf(BPF_PROG_LOAD,&attr);
    if (allowed) {
        if (fd < 0) require("allowed helper program load",fd,0);
        syscall3(__NR_close,fd,0,0);
    } else {
        if (fd >= 0) syscall3(__NR_close,fd,0,0);
        require("wrong-context helper rejection",fd,-22);
        require("verifier reports unknown helper 68",contains(verifier_log,"unknown func 68"),1);
    }
    memset(verifier_log,0,sizeof(verifier_log));
}

__attribute__((noreturn)) void _start(void)
{
    print("BPF candidate probe: temporary objects only; no program attachment\n");
    check_map();
    check_program(BPF_PROG_TYPE_CGROUP_SKB,1);
    check_program(BPF_PROG_TYPE_SCHED_CLS,1);
    check_program(BPF_PROG_TYPE_SOCKET_FILTER,0);
    check_program(BPF_PROG_TYPE_XDP,0);
    print("PASS actual verifier helper dispatch for four program types\n");
    print("Packet execution and concurrency still require separate runtime tests.\n");
    finish(0);
}
