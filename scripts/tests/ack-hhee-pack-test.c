/* Execute the extracted ACK allocator against a page-protection model. */
#include <stdint.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
#define PAGE_SHIFT 12
#define PAGE_SIZE (1UL << PAGE_SHIFT)
#define PMD_SIZE (2UL << 20)
#define SZ_2M PMD_SIZE
#define GFP_KERNEL 0
typedef uint32_t u32;
typedef void (*bpf_jit_fill_hole_t)(void *, unsigned int);
static unsigned checks, allocations, releases, protected_writes;
#define check(x) do { checks++; if (!(x)) { fprintf(stderr,"CHECK failed %d: %s\n",__LINE__,#x); exit(2); } } while (0)
#define WARN_ONCE(x, ...) ({ bool bad = !!(x); check(!bad); bad; })
#define BITS_TO_LONGS(n) (((n)+63)/64)
#define struct_size(p, member, n) (sizeof(*(p)) + sizeof((p)->member[0])*(n))
#define round_up(n, a) (((n)+(a)-1)&~((a)-1))
#define num_possible_nodes() 1
#define DEFINE_MUTEX(n) int n
static void mutex_lock(int *p) { check(!*p); *p=1; }
static void mutex_unlock(int *p) { check(*p==1); *p=0; }
struct list_head { struct list_head *next, *prev; };
#define LIST_HEAD(n) struct list_head n = { &(n), &(n) }
#define entry(p, type, member) ((type *)((char *)(p)-offsetof(type,member)))
#define list_for_each_entry(pos, head, member) \
 for (struct list_head *it=(head)->next; it!=(head) && ((pos)=entry(it,__typeof__(*(pos)),member),1); it=it->next)
static void list_add_tail(struct list_head *p, struct list_head *h) {
 p->prev=h->prev;p->next=h;h->prev->next=p;h->prev=p;
}
static void list_del(struct list_head *p) { p->prev->next=p->next;p->next->prev=p->prev; }
static void *kzalloc(size_t n,int flags) { (void)flags;return calloc(1,n); }
#define kfree free
static void bitmap_zero(unsigned long *p,unsigned n) { memset(p,0,BITS_TO_LONGS(n)*8); }
static void bitmap_set(unsigned long *p,unsigned start,unsigned n) {
 for(unsigned i=start;i<start+n;i++)p[i/64]|=1UL<<(i%64);
}
static void bitmap_clear(unsigned long *p,unsigned start,unsigned n) {
 for(unsigned i=start;i<start+n;i++)p[i/64]&=~(1UL<<(i%64));
}
static unsigned long bitmap_find_next_zero_area(unsigned long *p,unsigned n,unsigned start,unsigned len,unsigned mask) {
 check(mask==0);
 for(unsigned i=start;i+len<=n;i++) {
  bool free=true;for(unsigned j=i;j<i+len;j++)if(p[j/64]&(1UL<<(j%64)))free=false;
  if(free)return i;
 }
 return n;
}
struct area { unsigned char *p; size_t n; unsigned char *protected; };
static struct area areas[64];
static void *bpf_jit_alloc_exec(size_t n) {
 for(unsigned i=0;i<64;i++)if(!areas[i].p) {
  areas[i]=(struct area){aligned_alloc(PAGE_SIZE,n),n,calloc(n/PAGE_SIZE,1)};
  check(areas[i].p && areas[i].protected);allocations++;return areas[i].p;
 }
 return NULL;
}
static void bpf_jit_free_exec(void *p) {
 if(!p)return;
 for(unsigned i=0;i<64;i++)if(areas[i].p==p) {
  free(areas[i].p);free(areas[i].protected);areas[i]=(struct area){0};releases++;return;
 }
 check(false);
}
static struct area *area_for(void *p) {
 for(unsigned i=0;i<64;i++)if(areas[i].p && (uintptr_t)p>=(uintptr_t)areas[i].p && (uintptr_t)p<(uintptr_t)areas[i].p+areas[i].n)return &areas[i];
 check(false);return NULL;
}
static void set_vm_flush_reset_perms(void *p) { check(area_for(p)!=NULL); }
static int set_memory_rox(unsigned long p,unsigned long n) {
 check(area_for((void *)p)->n==n*PAGE_SIZE);return 0;
}
static int bpf_arch_text_invalidate(void *p,unsigned n) { (void)n;check(area_for(p)!=NULL);return 0; }
struct bpf_binary_header { u32 size; unsigned char image[] __attribute__((aligned(8))); };
#define IS_ERR(p) ((uintptr_t)(p)>=(uintptr_t)-4095)
#define PTR_ERR(p) ((intptr_t)(p))
#define kvfree free
#define pr_err(...) do {} while (0)
static unsigned copy_mode, uncharged;
static inline void bpf_jit_uncharge_modmem(unsigned n) { uncharged+=n; }
static void *bpf_arch_text_copy(void *dst,void *src,size_t n) {
 if(copy_mode==3)return (void *)(intptr_t)-EINVAL;
 memcpy(dst,src,n);
 if(copy_mode==1)memcpy(dst,&(u32){0xd4203000},4);
 if(copy_mode==2)((unsigned char *)dst)[n-1]^=1;
 return dst;
}
#include "allocator.inc"
static void fill(void *p,unsigned n) {
 for(unsigned i=0;i<n;i+=4)memcpy((char *)p+i,&(u32){0xd4203000},4);
}
static void copy_and_authorize(void *p,u32 n,u32 value) {
 struct area *a=area_for(p);size_t off=(unsigned char *)p-a->p;
 check(off+n<=a->n);
 bool writable=true;
 for(size_t i=off/PAGE_SIZE;i<(off+n+PAGE_SIZE-1)/PAGE_SIZE;i++)if(a->protected[i])writable=false;
 if(writable) { memcpy(p,&n,4);memcpy((char *)p+8,&value,4); }
 else protected_writes++;
 u32 got;memcpy(&got,p,4);check(got==n);
 memcpy(&got,(char *)p+8,4);check(got==value);
 for(size_t i=off/PAGE_SIZE;i<(off+n+PAGE_SIZE-1)/PAGE_SIZE;i++)a->protected[i]=1;
}
int main(void) {
 void *p[16];u32 sizes[16];
 for(unsigned round=0;round<4;round++) {
  for(unsigned i=0;i<16;i++) {
   sizes[i]=round_up(i%3==0 ? 9000U : 2200U,BPF_PROG_CHUNK_SIZE);
   p[i]=bpf_prog_pack_alloc(sizes[i],fill);check(p[i]);copy_and_authorize(p[i],sizes[i],100*round+i);
  }
  /* Keep half the programs alive while freeing and replacing neighbors. */
  for(unsigned i=0;i<16;i+=2) {
   bpf_prog_pack_free(p[i],sizes[i]);p[i]=bpf_prog_pack_alloc(sizes[i],fill);
   check(p[i]);copy_and_authorize(p[i],sizes[i],1000+100*round+i);
  }
  for(unsigned i=0;i<16;i++)bpf_prog_pack_free(p[i],sizes[i]);
 }
#ifdef CONFIG_HUAWEI_LYA_HHEE_JIT
 for(copy_mode=0;copy_mode<4;copy_mode++) {
  struct bpf_binary_header *ro=bpf_prog_pack_alloc(PAGE_SIZE,fill);
  struct bpf_binary_header *rw=calloc(1,PAGE_SIZE);check(ro && rw);rw->size=PAGE_SIZE;
  unsigned before=uncharged;
  int rc=bpf_jit_binary_pack_finalize(ro,rw);
  if(copy_mode) {
   check(rc==(copy_mode==3 ? -EINVAL : -EIO));check(uncharged==before+PAGE_SIZE);
  } else { check(rc==0 && ro->size==PAGE_SIZE);bpf_prog_pack_free(ro,PAGE_SIZE);check(uncharged==before); }
 }
#endif
 check(allocations==releases);check(!protected_writes);
 printf("HHEE_PACK_LIFETIME_PASSED checks=%u allocations=%u releases=%u\n",checks,allocations,releases);
 return 0;
}
