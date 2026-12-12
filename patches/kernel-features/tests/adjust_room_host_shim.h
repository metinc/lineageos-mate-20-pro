/* Controlled SKB storage, allocation, fragmentation and checksum primitives.
 * Actual kernel allocators, fragment lists and concurrency are not executed. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <errno.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32;
typedef uint64_t u64; typedef int32_t s32; typedef int64_t s64;
typedef u16 __be16; typedef u32 __wsum;
typedef int gfp_t;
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
/* EXTRACTED_CACHE_GEOMETRY */
#define NET_IP_ALIGN 2
#define PAGE_SIZE 4096U
#define max(a,b) ((a)>(b)?(a):(b))
#define SKB_DATAREF_MASK 0xffff
#define SKB_DATAREF_SHIFT 16
#define IS_ENABLED(x) (x)
#define CONFIG_HAVE_EFFICIENT_UNALIGNED_ACCESS 1
#define CAP_SYS_ADMIN 21
#define __read_mostly
#define ENOTSUPP 524
#define U32_MAX UINT32_MAX
#define U16_MAX UINT16_MAX
#define ETH_P_IP 0x0800
#define ETH_P_IPV6 0x86dd
#define CHECKSUM_NONE 0
#define CHECKSUM_UNNECESSARY 1
#define CHECKSUM_COMPLETE 2
#define CHECKSUM_PARTIAL 3
/* EXTRACTED_GSO_ENUM */
#define GSO_BY_FRAGS 0xffffU
struct iphdr { u8 bytes[20]; };
struct ipv6hdr { u8 bytes[40]; };
static unsigned long assertions;
#define CHECK(x) do { assertions++; if (!(x)) { fprintf(stderr,"FAIL %s:%d %s\n",__FILE__,__LINE__,#x); abort(); } } while(0)
static unsigned allocations,frees,live_allocations,expand_calls,pull_calls;
static unsigned fail_expand_at,fail_pull_at;
static bool fail_expand,fail_pull;
static int capable(int cap) { CHECK(cap==CAP_SYS_ADMIN); return 1; }
static void might_sleep_if(bool x) { CHECK(!x); }
static bool gfpflags_allow_blocking(gfp_t flags) { CHECK(flags==GFP_ATOMIC); return false; }
static void *tracked_alloc(size_t n) { void *p=calloc(1,n?n:1); CHECK(p); allocations++; live_allocations++; return p; }
static void tracked_free(void *p) { if(p) { CHECK(live_allocations); live_allocations--; frees++; free(p); } }
typedef struct { int counter; } atomic_t;
static int atomic_read(const atomic_t *a) { return a->counter; }
static u16 htons(u16 x) { return (x>>8)|(x<<8); }
/* Host GSO fields retain actual u16 width to detect arithmetic wrap. */
struct modeled_fragment { u8 *bytes; u32 length,refs; };
struct skb_shared_info {
 atomic_t dataref; u16 gso_size,gso_type,gso_segs; u8 nr_frags;
 struct sk_buff *frag_list;
 struct modeled_fragment *fragment; u32 fragment_offset,fragment_len;
};
struct modeled_backing { u8 *bytes; size_t capacity; struct skb_shared_info shinfo; };
struct net_device { u32 mtu,hard_header_len; };
struct sk_buff {
 u8 *head,*data,*tail,*end; u32 len,data_len;
 u16 mac_header,network_header,transport_header,mac_len,protocol,csum_start,csum_offset;
 __wsum csum; u8 ip_summed,csum_level; bool encapsulation,cloned; atomic_t users;
 struct net_device *dev; struct modeled_backing *backing;
 _Alignas(void *) u8 cb[48];
};
struct qdisc_skb_cb { u8 placeholder[32]; };
struct bpf_skb_data_end { struct qdisc_skb_cb qdisc_cb; void *data_end; };
#define skb_shinfo(s) (&(s)->backing->shinfo)
static struct modeled_fragment *new_fragment(u32 n) {
 struct modeled_fragment *f=tracked_alloc(sizeof(*f)); f->bytes=tracked_alloc(n); f->length=n; f->refs=1; return f;
}
static void put_fragment(struct modeled_fragment *f) {
 if(f) { CHECK(f->refs); if(--f->refs==0) { tracked_free(f->bytes); tracked_free(f); } }
}
static struct modeled_backing *new_backing(size_t n) {
 struct modeled_backing *b=tracked_alloc(sizeof(*b)); b->bytes=tracked_alloc(n); b->capacity=n; b->shinfo.dataref.counter=1; return b;
}
static void put_backing(struct modeled_backing *b) {
 CHECK(b->shinfo.dataref.counter>0);
 if(--b->shinfo.dataref.counter==0) { put_fragment(b->shinfo.fragment); tracked_free(b->bytes); tracked_free(b); }
}
static int pskb_expand_head(struct sk_buff *s,int nhead,int ntail,int flags) {
 CHECK(flags==GFP_ATOMIC && nhead>=0 && ntail>=0 && s->users.counter==1);
 if(++expand_calls==fail_expand_at || fail_expand) return -ENOMEM;
 size_t d=s->data-s->head,t=s->tail-s->head,n=s->backing->capacity+nhead+ntail;
 struct modeled_backing *b=new_backing(n); memcpy(b->bytes+nhead,s->head,t);
 b->shinfo=s->backing->shinfo; b->shinfo.dataref.counter=1;
 if(b->shinfo.fragment)b->shinfo.fragment->refs++;
 put_backing(s->backing);s->backing=b;
 s->head=b->bytes;s->data=b->bytes+nhead+d;s->tail=b->bytes+nhead+t;s->end=b->bytes+n;
 s->mac_header+=nhead;s->network_header+=nhead;s->transport_header+=nhead;
 if(s->ip_summed==CHECKSUM_PARTIAL)s->csum_start+=nhead;
 s->cloned=false;return 0;
}
static u8 *__pskb_pull_tail(struct sk_buff *s,int amount) {
 CHECK(amount>=0 && (u32)amount<=s->data_len && s->users.counter==1);
 if(++pull_calls==fail_pull_at || fail_pull)return NULL;
 int needed=amount-(s->end-s->tail);
 if(needed>0 || (s->cloned && skb_shinfo(s)->dataref.counter!=1))
  if(pskb_expand_head(s,0,needed>0?needed+128:0,GFP_ATOMIC))return NULL;
 struct skb_shared_info *info=skb_shinfo(s);
 CHECK(info->fragment && info->fragment_len==s->data_len);
 memcpy(s->tail,info->fragment->bytes+info->fragment_offset,amount);
 s->tail+=amount;s->data_len-=amount;info->fragment_offset+=amount;info->fragment_len-=amount;
 if(!s->data_len) { put_fragment(info->fragment);info->fragment=NULL;info->nr_frags=0;info->frag_list=NULL; }
 return s->tail;
}
static void packet_copy(const struct sk_buff *s,u8 *out) {
 u32 linear=s->len-s->data_len;memcpy(out,s->data,linear);
 if(s->data_len) { const struct skb_shared_info *i=skb_shinfo(s);CHECK(i->fragment&&i->fragment_len==s->data_len);memcpy(out+linear,i->fragment->bytes+i->fragment_offset,s->data_len); }
}
/* Primitive model uses unfolded one's-complement sums. The test oracle below
 * independently recomputes byte pairs from the complete resulting packet. */
static __wsum csum_add(__wsum a,__wsum b) { u32 r=a+b;return r+(r<a); }
static __wsum csum_partial(const void *p,unsigned n,__wsum seed) {
 const u8 *b=p;u32 sum=seed;
 while(n>1) { sum=csum_add(sum,((u32)b[0]<<8)|b[1]);b+=2;n-=2; }
 if(n)sum=csum_add(sum,(u32)b[0]<<8);return sum;
}
static __wsum csum_block_sub(__wsum a,__wsum b,unsigned off) {
 if(off&1)b=((b&0x00ff00ffU)<<8)|((b>>8)&0x00ff00ffU);
 return csum_add(a,~b);
}
static u16 oracle_checksum(const u8 *p,u32 n) {
 uint64_t sum=0;for(u32 i=0;i<n;i++)sum+=(uint64_t)p[i]<<(i&1?0:8);
 while(sum>>16)sum=(sum&0xffff)+(sum>>16);return (u16)sum;
}
static u16 fold_sum(__wsum sum) { while(sum>>16)sum=(sum&0xffff)+(sum>>16);return (u16)sum; }
static struct sk_buff *make_skb(u32 len,u32 linear,unsigned room,unsigned mac,bool ipv6,unsigned checksum,bool gso,bool frag_list) {
 CHECK(linear<=len && mac+(ipv6?40:20)<=len);
 struct sk_buff *s=tracked_alloc(sizeof(*s));s->backing=new_backing(room+linear+64);
 s->head=s->backing->bytes;s->data=s->head+room;s->tail=s->data+linear;s->end=s->head+s->backing->capacity;
 s->len=len;s->data_len=len-linear;s->users.counter=1;s->mac_header=room;s->network_header=room+mac;
 s->transport_header=room+mac+(ipv6?40:20)+8;s->mac_len=mac;
 s->csum_start=s->transport_header;s->csum_offset=16;s->protocol=htons(ipv6?ETH_P_IPV6:ETH_P_IP);
 s->ip_summed=checksum;s->csum_level=checksum==CHECKSUM_UNNECESSARY?2:0;
 struct skb_shared_info *i=skb_shinfo(s);i->gso_size=gso?1460:0;i->gso_type=gso?(ipv6?SKB_GSO_TCPV6:SKB_GSO_TCPV4):0;i->gso_segs=gso?20:0;
 if(s->data_len) { i->fragment=new_fragment(s->data_len);i->fragment_len=s->data_len;i->nr_frags=1;if(frag_list)i->frag_list=(void*)s; }
 for(u32 n=0;n<len;n++) { u8 b=(u8)(n*7+11);if(n<linear)s->data[n]=b;else i->fragment->bytes[n-linear]=b; }
 u8 *all=tracked_alloc(len);packet_copy(s,all);s->csum=csum_partial(all,len,0);tracked_free(all);return s;
}
static struct sk_buff *clone_skb(struct sk_buff *s) { struct sk_buff *c=tracked_alloc(sizeof(*c));*c=*s;s->cloned=c->cloned=true;skb_shinfo(s)->dataref.counter++;return c; }
static void free_skb(struct sk_buff *s) { put_backing(s->backing);tracked_free(s); }
static void *data_end(const struct sk_buff *s) { return ((const struct bpf_skb_data_end*)s->cb)->data_end; }
static unsigned char *skb_push(struct sk_buff *s,unsigned n) { CHECK(n<=(unsigned)(s->data-s->head));s->data-=n;s->len+=n;return s->data; }
