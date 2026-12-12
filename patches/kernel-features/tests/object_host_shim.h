/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef OBJECT_HOST_SHIM_H
#define OBJECT_HOST_SHIM_H
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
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

typedef uint8_t u8, __u8;
typedef uint16_t u16, __u16, __be16;
typedef int16_t __s16;
typedef uint32_t u32, __u32, __be32;
typedef int32_t __s32;
typedef uint64_t u64, __u64, __be64;
typedef int64_t __s64;
#define __aligned_u64 __u64 __attribute__((aligned(8)))
#define __user
#define __force
#define EXPORT_SYMBOL(x)
#define EXPORT_SYMBOL_GPL(x)
#include "object_uapi.h"
#define PAGE_SIZE 4096
#define GFP_KERNEL 0
#define GFP_ATOMIC 0
#define GFP_USER 0
#define CAP_SYS_ADMIN 21
#define BPF_MAX_REFCNT 32768
#define BPF_OBJ_FLAG_MASK (BPF_F_RDONLY | BPF_F_WRONLY)
#define SHA_DIGEST_WORDS 5
#define SHA_MESSAGE_BYTES 64
#define SHA_WORKSPACE_WORDS 16
#define round_up(n,a) (((n)+(a)-1)&~((a)-1))
#define min_t(t,a,b) ((t)(a)<(t)(b)?(t)(a):(t)(b))
#define container_of(p,t,m) ((t *)((char *)(p)-offsetof(t,m)))
#define WARN_ON_ONCE(x) (!!(x))
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((int)(intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x)>=(uintptr_t)-4095)
#define cpu_to_be32(x) __builtin_bswap32(x)
#define cpu_to_be64(x) __builtin_bswap64(x)
static inline u32 get_unaligned_be32(const void *p) {u32 v; memcpy(&v,p,4); return __builtin_bswap32(v);}
static inline u32 rol32(u32 v,unsigned n) {return (v<<n)|(v>>(32-n));}
static inline u32 ror32(u32 v,unsigned n) {return (v>>n)|(v<<(32-n));}
static _Atomic unsigned long checks;
#define CHECK(x) do {atomic_fetch_add(&checks,1); if (!(x)) {fprintf(stderr,"FAIL %s:%d: %s\n",__FILE__,__LINE__,#x);abort();}} while(0)
typedef _Atomic int atomic_t;
static inline int atomic_read(const atomic_t *a) {return atomic_load(a);}
static inline void atomic_set(atomic_t *a,int n) {atomic_store(a,n);}
static inline void atomic_inc(atomic_t *a) {atomic_fetch_add(a,1);}
static inline bool atomic_dec_and_test(atomic_t *a) {return atomic_fetch_sub(a,1)==1;}
static inline int atomic_cmpxchg(atomic_t *a,int old,int value) {atomic_compare_exchange_strong(a,&old,value);return old;}

typedef pthread_mutex_t spinlock_t;
#define DEFINE_SPINLOCK(n) spinlock_t n=PTHREAD_MUTEX_INITIALIZER
static inline void spin_lock_bh(spinlock_t *l) {CHECK(pthread_mutex_lock(l)==0);}
static inline void spin_unlock_bh(spinlock_t *l) {CHECK(pthread_mutex_unlock(l)==0);}
#define ID_LIMIT 65536
struct idr {void *slots[ID_LIMIT]; unsigned next;};
#define DEFINE_IDR(n) struct idr n={.next=1}
static _Thread_local int idr_failure;
static inline void idr_preload(int flags) {(void)flags;}
static inline void idr_preload_end(void) {}
static int idr_alloc_cyclic(struct idr *i,void *p,int low,int high,int flags)
{
 (void)flags;CHECK(low==1&&high==INT_MAX);
 if(idr_failure) {int e=idr_failure;idr_failure=0;return e;}
 for(unsigned n=0;n<ID_LIMIT-1;n++) {unsigned id=i->next++;if(i->next>=ID_LIMIT)i->next=1;if(!i->slots[id]) {i->slots[id]=p;return id;}}
 return -ENOSPC;
}
static inline void *idr_find(struct idr *i,u32 id) {return id<ID_LIMIT?i->slots[id]:NULL;}
static inline void idr_remove(struct idr *i,u32 id) {CHECK(id>0&&id<ID_LIMIT&&i->slots[id]);i->slots[id]=NULL;}
static void *idr_get_next(struct idr *i,int *id) {for(;*id<ID_LIMIT;(*id)++) if(i->slots[*id])return i->slots[*id];return NULL;}
static _Thread_local bool privileged=true;
static inline bool capable(int cap) {CHECK(cap==CAP_SYS_ADMIN);return privileged;}
static _Thread_local uintptr_t fault_start,fault_end;
static _Thread_local bool fault_read,fault_write;
static bool user_accessible(const void *p,size_t n,bool write)
{
 uintptr_t a=(uintptr_t)p;
 if(!n)return true;
 if(a<65536||n>UINTPTR_MAX-a)return false;
 if((write?fault_write:fault_read)&&a<fault_end&&a+n>fault_start)return false;
 return true;
}
static size_t copy_from_user(void *dst,const void *src,size_t n) {if(!user_accessible(src,n,false))return n?n:1;if(n)memcpy(dst,src,n);return 0;}
static size_t copy_to_user(void *dst,const void *src,size_t n) {if(!user_accessible(dst,n,true))return n?n:1;if(n)memcpy(dst,src,n);return 0;}
#define get_user(v,p) (copy_from_user(&(v),(p),sizeof(*(p)))?-EFAULT:0)
#define put_user(v,p) ({__typeof__(*(p)) object_host_v=(v);copy_to_user((p),&object_host_v,sizeof(*(p)))?-EFAULT:0;})
static inline void *u64_to_ptr(u64 v) {return (void *)(uintptr_t)v;}
static void *memchr_inv(const void *p,int c,size_t n) {const unsigned char *s=p;for(size_t i=0;i<n;i++)if(s[i]!=(unsigned char)c)return (void *)(s+i);return NULL;}
static _Atomic long live_maps,live_progs,live_files,live_vm;
static _Thread_local bool fail_vm;
static void *vzalloc(size_t n) {if(fail_vm) {fail_vm=false;return NULL;}void *p=calloc(1,n);CHECK(p);atomic_fetch_add(&live_vm,1);return p;}
static void vfree(void *p) {if(p){atomic_fetch_sub(&live_vm,1);free(p);}}
#define kfree free
struct work_struct {void (*fn)(struct work_struct *);};
struct rcu_head {void (*fn)(struct rcu_head *);};
struct bpf_map;
struct bpf_map_ops {void (*map_free)(struct bpf_map *);};
struct bpf_map {
 const struct bpf_map_ops *ops;
 u32 map_type,key_size,value_size,max_entries,map_flags,id;
 atomic_t refcnt,usercnt;
 struct work_struct work;
 bool charged,secured;
};
struct bpf_prog;
struct bpf_prog_aux {
 atomic_t refcnt;u32 id;u8 tag[8];u32 jited_len;
 u32 used_map_cnt;struct bpf_map **used_maps;struct bpf_prog *prog;
 struct rcu_head rcu;bool charged,secured;
};
struct bpf_prog {u32 type,len;bool jited;struct bpf_prog_aux *aux;struct bpf_insn insnsi[];};
/* JIT publication has a separate harness; retain final-put ordering here. */
static void bpf_prog_kallsyms_del(struct bpf_prog *p)
{ CHECK(!p->aux->id && !atomic_read(&p->aux->refcnt)); }
struct file_operations {int kind;};
static const struct file_operations bpf_map_fops={1},bpf_prog_fops={2},other_fops={3};
struct file {const struct file_operations *f_op;void *private_data;unsigned refs;int flags;};
struct fd {struct file *file;};
static struct file *fdtable[256];
static pthread_mutex_t fdlock=PTHREAD_MUTEX_INITIALIZER;
static _Thread_local int fd_failure;
static _Thread_local int publication_capture_fd=-1;
static _Thread_local bool capture_then_fail;
static _Atomic unsigned security_fd_checks;
static void bpf_map_put_with_uref(struct bpf_map *map);
static void bpf_prog_put(struct bpf_prog *prog);
static int bpf_map_get_fd_by_id(const union bpf_attr *attr);
static int new_fd(void *object,const struct file_operations *ops,int flags)
{
 atomic_fetch_add(&security_fd_checks,1);
 if(fd_failure) {int e=fd_failure;fd_failure=0;return e;}
 pthread_mutex_lock(&fdlock);
 int n;for(n=3;n<256&&fdtable[n];n++);
 if(n==256) {pthread_mutex_unlock(&fdlock);return -EMFILE;}
 struct file *f=calloc(1,sizeof(*f));CHECK(f);f->f_op=ops;f->private_data=object;f->refs=1;f->flags=flags;fdtable[n]=f;atomic_fetch_add(&live_files,1);
 pthread_mutex_unlock(&fdlock);return n;
}
static int bpf_map_new_fd(struct bpf_map *m,int flags)
{
 if(capture_then_fail) {capture_then_fail=false;union bpf_attr a={.map_id=m->id};publication_capture_fd=bpf_map_get_fd_by_id(&a);CHECK(publication_capture_fd>=3);return -EMFILE;}
 return new_fd(m,&bpf_map_fops,flags);
}
static int bpf_prog_new_fd(struct bpf_prog *p) {return new_fd(p,&bpf_prog_fops,O_RDWR);}
static void file_release(struct file *f)
{
 if(f->f_op==&bpf_map_fops)bpf_map_put_with_uref(f->private_data);
 else if(f->f_op==&bpf_prog_fops)bpf_prog_put(f->private_data);
 atomic_fetch_sub(&live_files,1);free(f);
}
static struct fd fdget(u32 n) {struct fd r={0};pthread_mutex_lock(&fdlock);if(n<256&&(r.file=fdtable[n]))r.file->refs++;pthread_mutex_unlock(&fdlock);return r;}
static void fdput(struct fd f) {if(!f.file)return;pthread_mutex_lock(&fdlock);bool last=--f.file->refs==0;pthread_mutex_unlock(&fdlock);if(last)file_release(f.file);}
static void close_fd(int n) {pthread_mutex_lock(&fdlock);CHECK(n>=3&&n<256&&fdtable[n]);struct file *f=fdtable[n];fdtable[n]=NULL;bool last=--f->refs==0;pthread_mutex_unlock(&fdlock);if(last)file_release(f);}
struct deferred {void *ptr;bool rcu;};
static struct deferred deferred[262144];static unsigned deferred_count;
static pthread_mutex_t deferred_lock=PTHREAD_MUTEX_INITIALIZER;
#define INIT_WORK(w,f) ((w)->fn=(f))
static void schedule_work(struct work_struct *w) {pthread_mutex_lock(&deferred_lock);CHECK(deferred_count<262144);deferred[deferred_count++]=(struct deferred){w,false};pthread_mutex_unlock(&deferred_lock);}
static void call_rcu(struct rcu_head *h,void (*f)(struct rcu_head *)) {h->fn=f;pthread_mutex_lock(&deferred_lock);CHECK(deferred_count<262144);deferred[deferred_count++]=(struct deferred){h,true};pthread_mutex_unlock(&deferred_lock);}
static void drain_deferred(void) {for(;;){pthread_mutex_lock(&deferred_lock);if(!deferred_count){pthread_mutex_unlock(&deferred_lock);return;}struct deferred d=deferred[--deferred_count];pthread_mutex_unlock(&deferred_lock);if(d.rcu){struct rcu_head *h=d.ptr;h->fn(h);}else{struct work_struct *w=d.ptr;w->fn(w);}}}
static void map_free(struct bpf_map *m) {CHECK(m->id==0&&!m->charged&&!m->secured);atomic_fetch_sub(&live_maps,1);free(m);}
static const struct bpf_map_ops map_ops={map_free};
static struct bpf_map *find_and_alloc_map(union bpf_attr *a) {struct bpf_map *m=calloc(1,sizeof(*m));CHECK(m);m->ops=&map_ops;m->map_type=a->map_type;m->key_size=a->key_size;m->value_size=a->value_size;m->max_entries=a->max_entries;m->map_flags=a->map_flags;atomic_fetch_add(&live_maps,1);return m;}
static _Thread_local int security_failure,charge_failure;
static int security_bpf_map_alloc(struct bpf_map *m) {if(security_failure){int e=security_failure;security_failure=0;return e;}m->secured=true;return 0;}
static int bpf_map_charge_memlock(struct bpf_map *m) {if(charge_failure){int e=charge_failure;charge_failure=0;return e;}m->charged=true;return 0;}
static void bpf_map_uncharge_memlock(struct bpf_map *m) {CHECK(m->charged);m->charged=false;}
static void security_bpf_map_free(struct bpf_map *m) {CHECK(m->secured);m->secured=false;}
static void bpf_fd_array_map_clear(struct bpf_map *m) {(void)m;}
static void bpf_prog_uncharge_memlock(struct bpf_prog *p) {CHECK(p->aux->charged);p->aux->charged=false;}
static void security_bpf_prog_free(struct bpf_prog_aux *a) {CHECK(a->secured);a->secured=false;}
static void bpf_prog_free(struct bpf_prog *p) {CHECK(!p->aux->id&&!p->aux->charged&&!p->aux->secured);free(p->aux);free(p);atomic_fetch_sub(&live_progs,1);}
#endif
