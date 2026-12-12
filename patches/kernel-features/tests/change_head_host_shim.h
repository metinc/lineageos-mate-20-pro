/* Controlled allocator/SKB model for extracted helper code. This is not the
 * real kernel allocator, fragment implementation, or network/GSO stack. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int64_t s64;
#define __force
#undef __always_inline
#define __always_inline inline __attribute__((always_inline))
#define likely(x) (x)
#define unlikely(x) (x)
#define FIELD_SIZEOF(t,f) sizeof(((t*)0)->f)
#define BUILD_BUG_ON(x) _Static_assert(!(x), #x)
#define BUG_ON(x) CHECK(!(x))
#define ALIGN(x,a) (((x)+(a)-1)&~((a)-1))
#define GFP_ATOMIC 0
#define NET_SKB_PAD 32
#define NET_IP_ALIGN 2
#define PAGE_SIZE 4096U
#define SMP_CACHE_BYTES 64U
#define SKB_DATAREF_MASK 0xffff
#define IS_ENABLED(x) (x)
#define CONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS 1
#define CAP_SYS_ADMIN 21
#define __read_mostly
static unsigned long assertions;
#define CHECK(x) do { assertions++; if (!(x)) { fprintf(stderr,"FAIL %s:%d %s\n",__FILE__,__LINE__,#x); abort(); } } while(0)
static unsigned allocations, frees, live_allocations, cow_allocations;
static bool fail_expand;
static int capable(int cap) { CHECK(cap==CAP_SYS_ADMIN); return 1; }
static void *tracked_alloc(size_t n) { void *p=calloc(1,n); CHECK(p); allocations++; live_allocations++; return p; }
static void tracked_free(void *p) { if(p) { CHECK(live_allocations); live_allocations--; frees++; free(p); } }
typedef struct { int counter; } atomic_t;
static int atomic_read(const atomic_t *a) { return a->counter; }
/* Deliberately synthetic metadata layout. SKB_MAX_ALLOC is derived using the
 * production macro and this host struct; it is not a claimed device value. */
struct skb_shared_info { atomic_t dataref; u32 gso_size,gso_type,gso_segs,nr_frags; const u8 *fragment; u32 fragment_len; };
struct modeled_backing { u8 *bytes; size_t capacity; struct skb_shared_info shinfo; };
struct net_device { u32 mtu,hard_header_len; };
struct sk_buff {
 u8 *head,*data,*tail,*end; u32 len,data_len;
 u16 mac_header,network_header,transport_header,mac_len,protocol,csum_start,csum_offset;
 u32 csum; u8 ip_summed; bool encapsulation,cloned; unsigned users;
 struct net_device *dev; struct modeled_backing *backing;
 _Alignas(void *) u8 cb[48];
};
struct qdisc_skb_cb { u8 placeholder[32]; };
struct bpf_skb_data_end { struct qdisc_skb_cb qdisc_cb; void *data_end; };
#define skb_shinfo(s) (&(s)->backing->shinfo)
static struct modeled_backing *new_backing(size_t n) {
 struct modeled_backing *b=tracked_alloc(sizeof(*b)); b->bytes=tracked_alloc(n); b->capacity=n; b->shinfo.dataref.counter=1; return b;
}
static void put_backing(struct modeled_backing *b) {
 CHECK(b->shinfo.dataref.counter>0);
 if (--b->shinfo.dataref.counter==0) { tracked_free(b->bytes); tracked_free(b); }
}
/* This simulation preserves fragment/GSO descriptors and checksum/header
 * positions, and tracks shared data ownership; actual pskb_expand_head and
 * fragment refcounts are not executed. */
static int pskb_expand_head(struct sk_buff *s,int nhead,int ntail,int flags) {
 CHECK(flags==GFP_ATOMIC && nhead>=0 && ntail==0 && s->users==1);
 cow_allocations++;
 if (fail_expand) return -ENOMEM;
 size_t d=s->data-s->head,t=s->tail-s->head,n=s->backing->capacity+nhead;
 struct modeled_backing *b=new_backing(n);
 memcpy(b->bytes+nhead,s->head,t);
 b->shinfo=s->backing->shinfo; b->shinfo.dataref.counter=1;
 put_backing(s->backing); s->backing=b;
 s->head=b->bytes; s->data=b->bytes+nhead+d; s->tail=b->bytes+nhead+t; s->end=b->bytes+n;
 s->mac_header+=nhead; s->network_header+=nhead; s->transport_header+=nhead;
 s->csum_start+=nhead; s->cloned=false; return 0;
}
static struct sk_buff *make_skb(u32 len,unsigned headroom,bool gso,u32 fragmented) {
 CHECK(fragmented<=len); struct sk_buff *s=tracked_alloc(sizeof(*s));
 s->backing=new_backing(headroom+len-fragmented+64); s->head=s->backing->bytes;
 s->data=s->head+headroom; s->tail=s->data+len-fragmented; s->end=s->head+s->backing->capacity;
 s->len=len; s->data_len=fragmented; s->users=1;
 s->mac_header=headroom; s->network_header=headroom; s->transport_header=headroom+20;
 s->csum_start=headroom+20; s->csum_offset=16; s->protocol=0x0008; s->csum=0x12345678; s->ip_summed=3;
 s->backing->shinfo.gso_size=gso?1460:0; s->backing->shinfo.gso_type=gso?17:0; s->backing->shinfo.gso_segs=gso?32:0;
 static const u8 fragment_sentinel[4]={0x89,0xab,0xcd,0xef};
 if(fragmented) { s->backing->shinfo.fragment=fragment_sentinel; s->backing->shinfo.fragment_len=fragmented; s->backing->shinfo.nr_frags=1; }
 for(u32 i=0;i<len-fragmented;i++) s->data[i]=(u8)(i*13+7);
 return s;
}
static struct sk_buff *clone_skb(struct sk_buff *s) {
 struct sk_buff *c=tracked_alloc(sizeof(*c)); *c=*s;
 s->cloned=c->cloned=true; s->backing->shinfo.dataref.counter++; return c;
}
static void free_skb(struct sk_buff *s) { put_backing(s->backing); tracked_free(s); }
static void *data_end(const struct sk_buff *s) { return ((const struct bpf_skb_data_end*)s->cb)->data_end; }
