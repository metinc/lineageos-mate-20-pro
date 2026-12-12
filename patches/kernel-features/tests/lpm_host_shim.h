/* Host-only infrastructure for exercising the actual LPM implementation.
 * RCU callbacks are queued, but this does not emulate concurrent readers.
 */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#include <limits.h>
#include "lpm_uapi.h"
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
/* Model CPUs explicitly configured for efficient unaligned access. */
typedef uint16_t __be16 __attribute__((aligned(1), may_alias));
typedef uint32_t __be32 __attribute__((aligned(1), may_alias));
typedef uint64_t __be64 __attribute__((aligned(1), may_alias));
#define be16_to_cpu(x) __builtin_bswap16(x)
#define be32_to_cpu(x) __builtin_bswap32(x)
#define be64_to_cpu(x) __builtin_bswap64(x)
static int fls(u32 x) { return x ? 32 - __builtin_clz(x) : 0; }
static int fls64(u64 x) { return x ? 64 - __builtin_clzll(x) : 0; }
#define min(a, b) ((a) < (b) ? (a) : (b))
#define BIT(n) (1U << (n))
#define BUILD_BUG_ON(c) _Static_assert(!(c), "build invariant")
#define unlikely(x) (x)
#define __rcu
#define __read_mostly
#define __init
#define late_initcall(f)
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define PAGE_SIZE 4096U
#define PAGE_SHIFT 12
#define U32_MAX UINT32_MAX
#define KMALLOC_MAX_SIZE (1U << 22)
#define round_up(n, a) (((n) + (a) - 1) & ~((uint64_t)(a) - 1))
#define ERR_PTR(e) ((void *)(intptr_t)(e))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define CAP_SYS_ADMIN 21
static bool administrator = true;
static bool capable(int cap) { assert(cap == CAP_SYS_ADMIN); return administrator; }
enum { GFP_ATOMIC = 1, GFP_USER = 2, __GFP_NOWARN = 4 };
static long fail_after = -1;
static unsigned live_allocations, lock_depth, grace_periods;
static size_t live_bytes;
struct host_allocation { size_t size; max_align_t align; };
static void *kmalloc(size_t size, unsigned flags)
{
    if (lock_depth) assert(flags & GFP_ATOMIC);
    if (fail_after == 0) return NULL;
    if (fail_after > 0) fail_after--;
    struct host_allocation *a = malloc(sizeof(*a) + size);
    assert(a); a->size = size; live_allocations++; live_bytes += size;
    memset(a + 1, 0xa5, size);
    return a + 1;
}
static void *kzalloc(size_t size, unsigned flags)
{
    void *p = kmalloc(size, flags);
    if (p) memset(p, 0, size);
    return p;
}
static void *kmalloc_array(size_t n, size_t size, unsigned flags)
{
    if (size && n > SIZE_MAX / size) return NULL;
    return kmalloc(n * size, flags);
}
static void kfree(void *p)
{
    if (!p) return;
    assert(live_allocations); live_allocations--;
    struct host_allocation *a = (struct host_allocation *)p - 1;
    assert(live_bytes >= a->size); live_bytes -= a->size;
    free(a);
}
struct rcu_head { struct rcu_head *next; void *owner; };
static struct rcu_head *pending;
static void queue_free(void *p, struct rcu_head *head)
{
    head->owner = p; head->next = pending; pending = head;
}
#define kfree_rcu(p, field) queue_free((p), &(p)->field)
static void drain_rcu(void)
{
    while (pending) {
        struct rcu_head *head = pending;
        pending = head->next;
        kfree(head->owner);
    }
}
static void synchronize_rcu(void) { assert(!lock_depth); grace_periods++; drain_rcu(); }
#define rcu_dereference(p) (p)
#define rcu_dereference_protected(p, c) (assert(c), (p))
#define rcu_access_pointer(p) (p)
#define rcu_assign_pointer(p, v) ((p) = (v))
#define RCU_INIT_POINTER(p, v) ((p) = (v))
typedef struct { bool held; } spinlock_t;
#define spin_lock_init(p) ((p)->held = false)
#define lockdep_is_held(p) ((p)->held)
#define spin_lock_irqsave(p, flags) do { assert(!(p)->held); (p)->held = true; lock_depth++; (flags) = 0; } while (0)
#define spin_unlock_irqrestore(p, flags) do { assert((p)->held); (p)->held = false; lock_depth--; (void)(flags); } while (0)
union bpf_attr { struct { u32 map_type, key_size, value_size, max_entries, map_flags; }; };
struct bpf_map { u32 key_size, value_size, max_entries, map_flags, pages; };
static int memlock_error;
static int bpf_map_precharge_memlock(u32 pages) { assert(pages > 0); return memlock_error; }
struct bpf_map_ops {
    struct bpf_map *(*map_alloc)(union bpf_attr *);
    void (*map_free)(struct bpf_map *);
    int (*map_get_next_key)(struct bpf_map *, void *, void *);
    void *(*map_lookup_elem)(struct bpf_map *, void *);
    int (*map_update_elem)(struct bpf_map *, void *, void *, u64);
    int (*map_delete_elem)(struct bpf_map *, void *);
};
struct bpf_map_type_list { const struct bpf_map_ops *ops; unsigned type; };
static struct bpf_map_type_list *registered;
static void bpf_register_map_type(struct bpf_map_type_list *type) { registered = type; }
