#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <pthread.h>
#include <stdatomic.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int32_t s32;
#define __KERNEL__ 1
#define __aligned(x) __attribute__((aligned(x)))
#define __percpu
#define __rcu
#define __force
#define __init
#define __read_mostly
#define ____cacheline_aligned_in_smp __aligned(64)
#define likely(x) (x)
#define unlikely(x) (x)
#define READ_ONCE(x) __atomic_load_n(&(x), __ATOMIC_RELAXED)
#define WRITE_ONCE(x,v) __atomic_store_n(&(x), (v), __ATOMIC_RELAXED)
#define barrier() __asm__ volatile("" ::: "memory")
#define rcu_assign_pointer(p,v) __atomic_store_n(&(p), (v), __ATOMIC_RELEASE)
#define rcu_dereference_raw(p) __atomic_load_n(&(p), __ATOMIC_ACQUIRE)
#define container_of(ptr,type,member) ((type *)((char *)(ptr)-offsetof(type,member)))
#define offsetofend(type,member) (offsetof(type,member)+sizeof(((type *)0)->member))
#define LIST_POISON1 ((void *)0x100)
#define LIST_POISON2 ((void *)0x122)
#define WARN_ON_ONCE(x) ({ bool _bad=!!(x); assert(!_bad); _bad; })
#define MAX_BPF_STACK 512
#define KMALLOC_SHIFT_MAX 22
#define PAGE_SIZE 4096U
#define PAGE_SHIFT 12
#define U32_MAX UINT32_MAX
#define round_up(x,y) (((x)+((typeof(x))(y)-1)) & ~((typeof(x))(y)-1))
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define PTR_ERR(p) ((long)(intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define ENOTSUPP 524
#define GFP_USER 0
#define __GFP_NOWARN 0
#define CAP_SYS_ADMIN 21
static bool administrator=true;
static int memlock_error, fail_after=-1;
static unsigned grace_periods;
static unsigned active_cpus=1;
static _Thread_local unsigned current_cpu, lock_depth, bucket_depth;
static atomic_size_t live_bytes, live_allocations;
static unsigned charged_pages;
static bool capable(int ignored) { (void)ignored; return administrator; }
static bool rcu_read_lock_held(void) { return true; }
static void synchronize_rcu(void) { assert(!lock_depth); grace_periods++; }
static u32 get_random_int(void) { return 0x196013U; }
static u32 roundup_pow_of_two(u32 x) { return x==1?1:1U<<(32-__builtin_clz(x-1)); }
static int bpf_map_precharge_memlock(unsigned pages) { charged_pages=pages; return memlock_error; }
static unsigned num_possible_cpus(void) { return active_cpus; }
#define nr_cpu_ids active_cpus
#define cpu_possible_mask NULL
static int cpumask_first(void *ignored) { (void)ignored; return 0; }
static int cpumask_next(int cpu, void *ignored) { (void)ignored; return cpu+1; }
#define for_each_possible_cpu(cpu) for ((cpu)=0; (cpu)<(int)active_cpus; (cpu)++)
static int raw_smp_processor_id(void) { return current_cpu; }
typedef struct { pthread_mutex_t mutex; bool bucket; } raw_spinlock_t;
static void raw_spin_lock_init(raw_spinlock_t *lock)
{ assert(pthread_mutex_init(&lock->mutex,NULL)==0); lock->bucket=false; }
static void raw_spin_lock(raw_spinlock_t *lock)
{
    /* A bucket lock must never be followed by an LRU lock. */
    if(!lock->bucket) assert(!bucket_depth);
    assert(pthread_mutex_lock(&lock->mutex)==0);
    lock_depth++; bucket_depth+=lock->bucket;
}
static void raw_spin_unlock(raw_spinlock_t *lock)
{
    assert(lock_depth); lock_depth--; bucket_depth-=lock->bucket;
    assert(pthread_mutex_unlock(&lock->mutex)==0);
}
#define raw_spin_lock_irqsave(l,f) do { (f)=0; raw_spin_lock(l); } while(0)
#define raw_spin_unlock_irqrestore(l,f) do { (void)(f); raw_spin_unlock(l); } while(0)
/* Track requested bytes; the allocation header is solely a host test aid. */
union allocation_header { struct {size_t bytes,stride;} info; max_align_t align; } __attribute__((aligned(64)));
static void *allocate(size_t n)
{
    if(fail_after==0) return NULL;
    if(fail_after>0) fail_after--;
    union allocation_header *h=NULL;
    assert(!posix_memalign((void **)&h,64,sizeof(*h)+n));
    memset(h,0,sizeof(*h)+n); h->info.bytes=n; atomic_fetch_add(&live_bytes,n);
    atomic_fetch_add(&live_allocations,1); return h+1;
}
static void release(void *p)
{
    if(!p)return;
    union allocation_header *h=(union allocation_header *)p-1;
    atomic_fetch_sub(&live_bytes,h->info.bytes); atomic_fetch_sub(&live_allocations,1); free(h);
}
static void *kzalloc(size_t n,int ignored) { (void)ignored; return allocate(n); }
static void kfree(void *p) { release(p); }
static void *bpf_map_area_alloc(size_t n) { return allocate(n); }
static void bpf_map_area_free(void *p) { release(p); }
static void *percpu_alloc(size_t n)
{
    void *p=allocate(n*active_cpus);
    if(p)((union allocation_header *)p-1)->info.stride=n;
    return p;
}
#define alloc_percpu(type) ((type *)percpu_alloc(sizeof(type)))
#define per_cpu_ptr(p,cpu) ((typeof(p))((char *)(p)+((union allocation_header *)(p)-1)->info.stride*(cpu)))
static void free_percpu(void *p) { release(p); }
struct list_head { struct list_head *next,*prev; };
struct hlist_head { struct hlist_node *first; };
struct hlist_node { struct hlist_node *next,**pprev; };
#include "kernel_list.h"
#include "kernel_list_nulls.h"
#include "kernel_rculist_nulls.h"
#include "lru_uapi.h"
struct bpf_map;
struct bpf_map_ops {
    struct bpf_map *(*map_alloc)(union bpf_attr *);
    void (*map_free)(struct bpf_map *);
    int (*map_get_next_key)(struct bpf_map *,void *,void *);
    void *(*map_lookup_elem)(struct bpf_map *,void *);
    void *(*map_lookup_elem_sys_only)(struct bpf_map *,void *);
    int (*map_update_elem)(struct bpf_map *,void *,void *,u64);
    int (*map_delete_elem)(struct bpf_map *,void *);
};
struct bpf_map { const struct bpf_map_ops *ops; u32 map_type,key_size,value_size,max_entries,map_flags,pages; };
struct bpf_map_type_list { const struct bpf_map_ops *ops; enum bpf_map_type type; };
static struct bpf_map_type_list *registered;
static void bpf_register_map_type(struct bpf_map_type_list *t) { assert(!registered); registered=t; }
#define late_initcall(x)
/* Deterministic hash, deliberately allowing collisions. Native builds use jhash. */
static u32 jhash(const void *key,u32 size,u32 seed)
{
    const u8 *p=key; u32 h=seed;
    while(size--)h=(h*33)^*p++;
    return h;
}
