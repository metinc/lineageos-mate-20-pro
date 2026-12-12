/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef JIT_HOST_SHIM_H
#define JIT_HOST_SHIM_H
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int16_t s16;
typedef int64_t s64;
typedef unsigned gfp_t;
#define PAGE_SIZE 4096UL
#define PAGE_SHIFT 12
#define PAGE_MASK (~(PAGE_SIZE-1))
#define PAGE_KERNEL 0
#define GFP_KERNEL 1
#define GFP_USER 2
#define __GFP_HIGHMEM 4
#define __GFP_ZERO 8
#define CAP_SYS_ADMIN 21
#define RLIMIT_MEMLOCK 8
#define KSYM_NAME_LEN 128
#define BPF_TAG_SIZE 8
#define BPF_SYM_NAME_LEN (sizeof("bpf_prog_")+BPF_TAG_SIZE*2)
#define BPF_SYM_ELF_TYPE 't'
#define __read_mostly
#define __cacheline_aligned
#undef __always_inline
#define __always_inline inline
#define __weak
#define __init
#define EXPORT_SYMBOL_GPL(x)
#define CONFIG_BPF_JIT 1
#define CONFIG_KALLSYMS 1
#define CONFIG_HAVE_EBPF_JIT 1
#define MODULES_VADDR 0x10000000UL
#define MODULES_END (MODULES_VADDR+64*1024*1024UL)
#define min_t(t,a,b) ((t)(a)<(t)(b)?(t)(a):(t)(b))
#define max_t(t,a,b) ((t)(a)>(t)(b)?(t)(a):(t)(b))
#define round_up(n,a) (((n)+(a)-1)&~((a)-1))
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x,v) ((x)=(v))
#define ARRAY_SIZE(x) (sizeof(x)/sizeof((x)[0]))
static _Atomic unsigned long checks;
#define CHECK(x) do {atomic_fetch_add(&checks,1);if(!(x)){fprintf(stderr,"FAIL %s:%d: %s\n",__FILE__,__LINE__,#x);abort();}}while(0)
#define BUG_ON(x) CHECK(!(x))
#define WARN_ON_ONCE(x) ({bool jit_warn=!!(x);CHECK(!jit_warn);jit_warn;})
#define BUILD_BUG_ON(x) _Static_assert(!(x),"build invariant")
#define kmemcheck_annotate_bitfield(x,y) ((void)0)
#define IS_ERR(x) ((uintptr_t)(x)>=(uintptr_t)-4095)
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((long)(intptr_t)(x))

typedef _Atomic long atomic_long_t;
typedef _Atomic int atomic_t;
static long atomic_long_read(const atomic_long_t *p){return atomic_load(p);}
static void atomic_long_set(atomic_long_t *p,long v){atomic_store(p,v);}
static long atomic_long_add_return(long n,atomic_long_t *p){return atomic_fetch_add(p,n)+n;}
static void atomic_long_add(long n,atomic_long_t *p){atomic_fetch_add(p,n);}
static void atomic_long_sub(long n,atomic_long_t *p){atomic_fetch_sub(p,n);}
static bool atomic_dec_and_test(atomic_t *p){return atomic_fetch_sub(p,1)==1;}
static void atomic_set(atomic_t *p,int n){atomic_store(p,n);}
struct user_struct {atomic_long_t locked_vm;atomic_t refs;};
static struct user_struct user_a={.refs=1},user_b={.refs=1};
static _Thread_local struct user_struct *current_user=&user_a;
static _Thread_local unsigned long memlock_bytes=64*PAGE_SIZE;
static _Thread_local bool administrator=true;
static struct user_struct *get_current_user(void){atomic_fetch_add(&current_user->refs,1);return current_user;}
static void free_uid(struct user_struct *u){CHECK(u&&atomic_fetch_sub(&u->refs,1)>1);}
static unsigned long rlimit(unsigned which){CHECK(which==RLIMIT_MEMLOCK);return memlock_bytes;}
static bool capable(int cap){CHECK(cap==CAP_SYS_ADMIN);return administrator;}

typedef pthread_mutex_t spinlock_t;
#define DEFINE_SPINLOCK(n) spinlock_t n=PTHREAD_MUTEX_INITIALIZER
static void spin_lock_bh(spinlock_t *p){CHECK(!pthread_mutex_lock(p));}
static void spin_unlock_bh(spinlock_t *p){CHECK(!pthread_mutex_unlock(p));}
struct list_head {struct list_head *next,*prev;};
#define LIST_HEAD(n) struct list_head n={&(n),&(n)}
static void INIT_LIST_HEAD(struct list_head *h){h->next=h->prev=h;}
static bool list_empty(const struct list_head *h){return h->next==h;}
static void list_add_tail_rcu(struct list_head *n,struct list_head *h){CHECK(n->next==n&&n->prev==n);n->prev=h->prev;n->next=h;h->prev->next=n;h->prev=n;}
static void list_del_rcu(struct list_head *n){CHECK(n->next!=n&&n->prev!=n);n->prev->next=n->next;n->next->prev=n->prev;}
#define list_for_each_entry_rcu(p,h,m) for(struct list_head *jit_list=(h)->next;jit_list!=(h)&&((p)=container_of(jit_list,__typeof__(*(p)),m),1);jit_list=jit_list->next)
struct latch_tree_node {unsigned unused;};
struct latch_tree_root {struct latch_tree_node *nodes[1024];unsigned count;};
struct latch_tree_ops {bool (*less)(struct latch_tree_node*,struct latch_tree_node*);int (*comp)(void*,struct latch_tree_node*);};
static void latch_tree_insert(struct latch_tree_node *n,struct latch_tree_root *r,const struct latch_tree_ops *ops){CHECK(r->count<1024);unsigned k=0;while(k<r->count&&ops->less(r->nodes[k],n))k++;for(unsigned j=r->count;j>k;j--)r->nodes[j]=r->nodes[j-1];r->nodes[k]=n;r->count++;}
static void latch_tree_erase(struct latch_tree_node *n,struct latch_tree_root *r,const struct latch_tree_ops *ops){(void)ops;unsigned k=0;while(k<r->count&&r->nodes[k]!=n)k++;CHECK(k<r->count);for(unsigned j=k;j+1<r->count;j++)r->nodes[j]=r->nodes[j+1];r->count--;}
static struct latch_tree_node *latch_tree_find(void *key,struct latch_tree_root *r,const struct latch_tree_ops *ops){for(unsigned i=0;i<r->count;i++)if(!ops->comp(key,r->nodes[i]))return r->nodes[i];return NULL;}
static _Thread_local unsigned rcu_readers;
static void rcu_read_lock(void){rcu_readers++;}
static void rcu_read_unlock(void){CHECK(rcu_readers>0);rcu_readers--;}
static char *bin2hex(char *dst,const void *src,size_t n){static const char h[]="0123456789abcdef";const unsigned char *s=src;for(size_t i=0;i<n;i++){*dst++=h[s[i]>>4];*dst++=h[s[i]&15];}return dst;}
#define strlcpy jit_host_strlcpy
static size_t strlcpy(char *d,const char *s,size_t n){size_t l=strlen(s);if(n){size_t c=l<n-1?l:n-1;memcpy(d,s,c);d[c]=0;}return l;}

struct work_struct {void (*fn)(struct work_struct*);};
struct rcu_head {void (*fn)(struct rcu_head*);};
struct bpf_prog;
struct bpf_ksym {unsigned long start,end;char name[BPF_SYM_NAME_LEN];struct list_head lnode;struct latch_tree_node tnode;};
struct bpf_prog_aux {
 atomic_t refcnt;u32 id;u8 tag[BPF_TAG_SIZE];u32 jited_len;
 struct bpf_prog *prog;struct user_struct *user;
 bool kallsyms_allowed,ksym_registered;struct bpf_ksym ksym;
 union {struct work_struct work;struct rcu_head rcu;};
};
struct bpf_insn {u8 code;u8 dst_reg:4,src_reg:4;s16 off;int32_t imm;};
struct bpf_prog {u16 pages;bool jited;u32 len;unsigned type;struct bpf_prog_aux *aux;void *orig_prog;void *bpf_func;struct bpf_insn insnsi[];};
struct bpf_binary_header {u32 pages;u8 image[] __attribute__((aligned(4)));};
typedef void (*bpf_jit_fill_hole_t)(void *,unsigned int);
static bool bpf_prog_was_classic(const struct bpf_prog *p){return p->orig_prog!=NULL;}
static unsigned bpf_prog_size(unsigned n){return sizeof(struct bpf_prog)+n*sizeof(struct bpf_insn);}
static struct bpf_binary_header *bpf_jit_binary_hdr(const struct bpf_prog *p){return (void *)((uintptr_t)p->bpf_func&PAGE_MASK);}
static void __bpf_prog_free(struct bpf_prog *p);
static void bpf_prog_free(struct bpf_prog *p);
static void bpf_prog_kallsyms_del(struct bpf_prog *p);
static void bpf_jit_binary_free(struct bpf_binary_header *p);

static struct latch_tree_root bpf_kallsyms_tree;

enum memory_kind {VM_MEMORY,KM_MEMORY,MODULE_MEMORY};
struct memory_record {void *ptr;size_t size;enum memory_kind kind;};
static struct memory_record allocations[4096];
static pthread_mutex_t allocation_lock=PTHREAD_MUTEX_INITIALIZER;
static _Atomic long live_memory[3];
static _Thread_local int vm_failure_after,km_failure_after,module_failure_after;
static bool should_fail(int *p){if(*p>0){(*p)--;return *p==0;}return false;}
static void *allocate_memory(size_t size,enum memory_kind kind)
{
 int *fail=kind==VM_MEMORY?&vm_failure_after:kind==KM_MEMORY?&km_failure_after:&module_failure_after;
 if(should_fail(fail))return NULL;
 void *p=NULL;CHECK(posix_memalign(&p,PAGE_SIZE,size)==0&&p);memset(p,0,size);
 pthread_mutex_lock(&allocation_lock);unsigned i=0;while(i<4096&&allocations[i].ptr)i++;CHECK(i<4096);allocations[i]=(struct memory_record){p,size,kind};pthread_mutex_unlock(&allocation_lock);atomic_fetch_add(&live_memory[kind],1);return p;
}
static void release_memory(void *p,enum memory_kind kind)
{
 if(!p)return;
 if(kind==KM_MEMORY){struct bpf_prog_aux *a=p;CHECK(!a->ksym_registered);for(unsigned j=0;j<bpf_kallsyms_tree.count;j++)CHECK(bpf_kallsyms_tree.nodes[j]!=&a->ksym.tnode);}
 pthread_mutex_lock(&allocation_lock);unsigned i=0;while(i<4096&&allocations[i].ptr!=p)i++;CHECK(i<4096&&allocations[i].kind==kind);allocations[i].ptr=NULL;pthread_mutex_unlock(&allocation_lock);atomic_fetch_sub(&live_memory[kind],1);free(p);
}
static void *__vmalloc(size_t n,gfp_t f,int prot){(void)f;(void)prot;return allocate_memory(n,VM_MEMORY);}
static void *kzalloc(size_t n,gfp_t f){(void)f;return allocate_memory(n,KM_MEMORY);}
static void vfree(void *p){release_memory(p,VM_MEMORY);}
static void kfree(void *p){release_memory(p,KM_MEMORY);}
static void *module_alloc(size_t n){return allocate_memory(n,MODULE_MEMORY);}
static void module_memfree(void *p){release_memory(p,MODULE_MEMORY);}
static _Thread_local u32 random_state=1234567;
static u32 get_random_int(void){random_state=random_state*1664525+1013904223;return random_state;}
static void bpf_prog_unlock_ro(struct bpf_prog *p){(void)p;}
static void bpf_prog_unlock_free(struct bpf_prog *p){bpf_prog_unlock_ro(p);__bpf_prog_free(p);}
static void bpf_jit_free(struct bpf_prog *p){CHECK(!p->aux->ksym_registered);if(p->jited)bpf_jit_binary_free(bpf_jit_binary_hdr(p));bpf_prog_unlock_free(p);}
#define INIT_WORK(w,f) ((w)->fn=(f))
struct deferred {void *p;bool rcu;};
static struct deferred deferred[8192];static unsigned deferred_count;
static void schedule_work(struct work_struct *p){CHECK(deferred_count<8192);struct bpf_prog_aux *a=container_of(p,struct bpf_prog_aux,work);CHECK(!a->ksym_registered);deferred[deferred_count++]=(struct deferred){p,false};}
static void call_rcu(struct rcu_head *p,void (*f)(struct rcu_head*)){CHECK(deferred_count<8192);struct bpf_prog_aux *a=container_of(p,struct bpf_prog_aux,rcu);CHECK(!a->ksym_registered);p->fn=f;deferred[deferred_count++]=(struct deferred){p,true};}
static void drain_deferred(void){while(deferred_count){struct deferred d=deferred[--deferred_count];if(d.rcu){struct rcu_head *p=d.p;p->fn(p);}else{struct work_struct *p=d.p;p->fn(p);}}}
static void free_used_maps(struct bpf_prog_aux *a){(void)a;}
static void security_bpf_prog_free(struct bpf_prog_aux *a){(void)a;}
static int prog_idr,prog_idr_lock;
static void bpf_object_free_id(int *idr,int *lock,u32 *id){(void)idr;(void)lock;*id=0;}
#endif
