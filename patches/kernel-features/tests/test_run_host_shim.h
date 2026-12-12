/* Host controls for extracted TEST_RUN code. No BPF ISA or real SKB allocator
 * is executed here; references, buffer bounds and critical-section ordering
 * are tracked explicitly. */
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
typedef uint8_t __u8;
typedef uint16_t __u16;
typedef uint32_t __u32;
typedef uint64_t __u64;
#define __aligned_u64 __u64 __attribute__((aligned(8)))
#define __user
#undef __always_inline
#define __always_inline inline
#define __maybe_unused
#define EXPORT_SYMBOL_GPL(x)
#define CONFIG_NET 1
#define PAGE_SIZE 4096U
#define ETH_HLEN 14U
#define ETH_P_IP 0x0800
#define NET_SKB_PAD 32U
#define NET_IP_ALIGN 2U
#define GFP_USER 0
#define GFP_KERNEL 0
#define U32_MAX UINT32_MAX
#define CAP_SYS_ADMIN 21
#define VERIFY_READ 0
#define BPF_PROG_TYPE_SOCKET_FILTER 1
#define BPF_PROG_TYPE_SCHED_CLS 3
#define BPF_PROG_TYPE_SCHED_ACT 4
#define BPF_PROG_TYPE_XDP 6
#define SKB_DATA_ALIGN(x) (((x)+63U)&~63U)
#define min_t(t,a,b) ((t)(a)<(t)(b)?(t)(a):(t)(b))
#define min(a,b) ((a)<(b)?(a):(b))
#define max(a,b) ((a)>(b)?(a):(b))
#define likely(x) (x)
#define unlikely(x) (x)
#define WARN_ON_ONCE(x) ((x)?(++warnings,1):0)
#define do_div(n,d) ((n)/=(d))
#define ERR_PTR(x) ((void *)(intptr_t)(x))
#define PTR_ERR(x) ((long)(intptr_t)(x))
#define IS_ERR(x) ((uintptr_t)(x)>=(uintptr_t)-4095)
#define u64_to_user_ptr(x) ((void *)(uintptr_t)(x))

static unsigned assertions,warnings;
#define CHECK(x) do {assertions++;if(!(x)){fprintf(stderr,"FAIL %s:%d %s\n",__FILE__,__LINE__,#x);abort();}}while(0)
static bool privileged=true;
static int uaccess_call,fail_uaccess_at;
static int allocation_call,fail_allocation_at;
static int live_allocations,rcu_depth,preempt_depth;
static unsigned runs,reschedules,gets,prog_puts;
static int fd_error;
static unsigned signal_after_runs;
static bool signal_now;
static u64 mock_clock,clock_step=100;
static bool capability_seen;
static int capable(int cap){CHECK(cap==CAP_SYS_ADMIN);capability_seen=true;return privileged;}
static int in_interrupt(void){return 0;}
static void rcu_read_lock(void){CHECK(rcu_depth==0);rcu_depth++;}
static void rcu_read_unlock(void){CHECK(rcu_depth==1);rcu_depth--;}
static void preempt_disable(void){CHECK(preempt_depth==0);preempt_depth++;}
static void preempt_enable(void){CHECK(preempt_depth==1);preempt_depth--;}
static void local_bh_disable(void){preempt_disable();}
static void local_bh_enable(void){preempt_enable();}
static bool need_resched(void){return true;}
static void cond_resched(void){CHECK(rcu_depth==0&&preempt_depth==0);reschedules++;}
struct nsproxy;
struct mock_task {struct nsproxy *nsproxy;};
static struct mock_task current_task;
#define current (&current_task)
static bool signal_pending(const void *task){CHECK(task==current);return signal_now||(signal_after_runs&&runs>=signal_after_runs);}
static u64 ktime_get_ns(void){u64 value=mock_clock;mock_clock+=clock_step;return value;}
static bool access_ok(int type,const void *p,size_t n){(void)type;(void)n;return p!=NULL;}
static bool fail_copy(void){CHECK(rcu_depth==0&&preempt_depth==0);return ++uaccess_call==fail_uaccess_at;}
static unsigned long copy_from_user(void *dst,const void *src,unsigned long n){if(fail_copy()||(!src&&n))return n?n:1;memcpy(dst,src,n);return 0;}
static unsigned long copy_to_user(void *dst,const void *src,unsigned long n){if(fail_copy()||(!dst&&n))return n?n:1;memcpy(dst,src,n);return 0;}
#define put_user(value,ptr) ({__typeof__(*(ptr)) _v=(value);copy_to_user((ptr),&_v,sizeof(_v))?-EFAULT:0;})
#define get_user(value,ptr) ({int _e=copy_from_user(&(value),(ptr),sizeof(value));_e?-EFAULT:0;})
static void *memchr_inv(const void *ptr,int c,size_t n){const unsigned char *p=ptr;for(size_t i=0;i<n;i++)if(p[i]!=(unsigned char)c)return(void *)(p+i);return NULL;}
static void *kzalloc(size_t n,int flags){(void)flags;CHECK(rcu_depth==0&&preempt_depth==0);if(++allocation_call==fail_allocation_at)return NULL;void *p=calloc(1,n);CHECK(p);live_allocations++;return p;}
static void kfree(const void *p){if(p){live_allocations--;CHECK(live_allocations>=0);free((void*)p);}}

struct net_device {unsigned ifindex;};
struct net {struct net_device *loopback_dev;};
struct nsproxy {struct net *net_ns;};
static struct net_device loopback={1};
static struct net init_net={&loopback};
struct sk_buff {u8 *head,*data,*tail,*end;u32 len,data_len;u16 mac_header,network_header,protocol;struct net_device *dev;void *sk;u8 cb[48];};
static struct sk_buff *alloc_skb(unsigned n,int flags){
 struct sk_buff *s=kzalloc(sizeof(*s),flags);if(!s)return NULL;
 s->head=kzalloc(n,flags);if(!s->head){kfree(s);return NULL;}
 s->data=s->tail=s->head;s->end=s->head+n;return s;
}
static void kfree_skb(struct sk_buff *s){if(s){kfree(s->head);kfree(s);}}
static void consume_skb(struct sk_buff *s){kfree_skb(s);}
static void skb_reserve(struct sk_buff *s,unsigned n){CHECK(n<=(unsigned)(s->end-s->tail));s->data+=n;s->tail+=n;}
static void *__skb_put(struct sk_buff *s,unsigned n){CHECK(n<=(unsigned)(s->end-s->tail));void*p=s->tail;s->tail+=n;s->len+=n;return p;}
static void *skb_put(struct sk_buff *s,unsigned n){return __skb_put(s,n);}
static void *__skb_push(struct sk_buff *s,unsigned n){CHECK(n<=(unsigned)(s->data-s->head));s->data-=n;s->len+=n;return s->data;}
static void *skb_push(struct sk_buff *s,unsigned n){return __skb_push(s,n);}
static void *__skb_pull(struct sk_buff *s,unsigned n){CHECK(n<=s->len);s->data+=n;s->len-=n;return s->data;}
static unsigned skb_headroom(const struct sk_buff *s){return s->data-s->head;}
static unsigned skb_headlen(const struct sk_buff *s){return s->len-s->data_len;}
static unsigned skb_tailroom(const struct sk_buff *s){return s->end-s->tail;}
static bool skb_is_nonlinear(const struct sk_buff *s){return s->data_len!=0;}
static void skb_reset_mac_header(struct sk_buff *s){s->mac_header=s->data-s->head;}
static void skb_reset_network_header(struct sk_buff *s){s->network_header=s->data-s->head;}
static u16 eth_type_trans(struct sk_buff *s,struct net_device *dev){CHECK(s->len>=ETH_HLEN);s->dev=dev;skb_reset_mac_header(s);u16 p=(u16)s->data[12]<<8|s->data[13];__skb_pull(s,ETH_HLEN);return (p<<8)|(p>>8);}
static void bpf_compute_data_end(struct sk_buff *s){void *end=s->data+skb_headlen(s);memcpy(s->cb+32,&end,sizeof(end));}
static void *data_end(const struct sk_buff*s){void *end;memcpy(&end,s->cb+32,sizeof(end));return end;}

#define THIS_MODULE NULL
#define AF_UNSPEC 0
#define AF_INET 2
#define AF_INET6 10
#define ETH_P_IPV6 0x86dd
#define CONFIG_IPV6 1
#define IS_ENABLED(x) (x)
#define ENOTSUPP 524
#define HH_DATA_ALIGN(x) (((x)+15)&~15)
static u16 htons(u16 v){return (v<<8)|(v>>8);}
struct in6_addr {u8 bytes[16];};
struct iphdr {u8 prefix[12];u32 saddr,daddr;};
struct ipv6hdr {u8 prefix[8];struct in6_addr saddr,daddr;};
struct sock {int sk_family;u32 sk_rcv_saddr,sk_daddr;struct in6_addr sk_v6_rcv_saddr,sk_v6_daddr;};
struct proto {const char *name;void *owner;size_t obj_size;};
static struct sock *sk_alloc(struct net *net,int family,int flags,struct proto *proto,int kernel){CHECK(net==&init_net&&family==AF_UNSPEC&&proto->obj_size==sizeof(struct sock)&&kernel==1);return kzalloc(sizeof(struct sock),flags);}
static void sock_init_data(void *socket,struct sock *sk){CHECK(!socket&&sk);sk->sk_family=AF_UNSPEC;}
static void sk_free(struct sock *sk){kfree(sk);}
static struct iphdr *ip_hdr(struct sk_buff *s){return(void *)(s->head+s->network_header);}
static struct ipv6hdr *ipv6_hdr(struct sk_buff *s){return(void *)(s->head+s->network_header);}
static size_t skb_end_offset(struct sk_buff *s){return s->end-s->head;}
static int pskb_expand_head(struct sk_buff *s,int nhead,int ntail,int flags){
 CHECK(nhead>=0&&ntail>=0);size_t oldcap=s->end-s->head,newcap=oldcap+nhead+ntail;
 u8 *newhead=kzalloc(newcap,flags);if(!newhead)return -ENOMEM;
 memcpy(newhead+nhead,s->head,oldcap);
 size_t dataoff=s->data-s->head,tailoff=s->tail-s->head;kfree(s->head);
 s->head=newhead;s->data=newhead+nhead+dataoff;s->tail=newhead+nhead+tailoff;s->end=newhead+newcap;s->mac_header+=nhead;s->network_header+=nhead;return 0;
}
