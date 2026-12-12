// SPDX-License-Identifier: GPL-2.0
/* One-shot owned-skb tests of the kernel's actual helper 43. No packets leave
 * this module: no netdev registration, attachment, receive or transmit calls.
 * Load from the same process that owns prog_fd, then unload after reading
 * passed_tests. The SCHED_CLS program is retained only to resolve its helper.
 */
#include <linux/bpf.h>
#include <linux/err.h>
#include <linux/etherdevice.h>
#include <linux/filter.h>
#include <linux/if_arp.h>
#include <linux/init.h>
#include <linux/ip.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/netdevice.h>
#include <linux/skbuff.h>
#include <linux/slab.h>
#include <linux/tcp.h>

#define PREFIX "lya_skb_head_test: "
#define TEST_HELPER_ID 43
#define TEST_MTU 1500
#define TEST_GSO_PAYLOAD (5 * PAGE_SIZE)

static int prog_fd = -1;
module_param(prog_fd, int, 0);
MODULE_PARM_DESC(prog_fd, "SCHED_CLS fd in the finit_module caller; never executed");
static unsigned int passed_tests;
module_param(passed_tests, uint, 0444);
MODULE_PARM_DESC(passed_tests, "Completed one-shot cases; expected 10");

struct packet_state {
	u32 len, data_len, head_len;
	int network, transport, csum_start;
	u16 csum_offset, gso_size, gso_segs;
	u32 gso_type;
	__be16 protocol;
	u8 ip_summed, nr_frags;
	struct page *pages[MAX_SKB_FRAGS];
	u32 frag_offset[MAX_SKB_FRAGS], frag_size[MAX_SKB_FRAGS];
};

static int fail_case(const char *name, const char *why, int error)
{
	pr_err(PREFIX "FAIL case=%s reason=%s errno=%d\n", name, why, error);
	return error;
}

/* Each skb owns its struct (users == 1). Page references are transferred to
 * skb_add_rx_frag, so kfree_skb handles all attached fragments on every exit.
 * The caller owns the dummy dev, which is only metadata, never registered.
 */
static struct sk_buff *make_packet(struct net_device *dev, u32 linear,
				  u32 fragmented, bool gso)
{
	struct sk_buff *skb;
	struct iphdr *ip;
	struct tcphdr *tcp;
	u32 left = fragmented, chunk;
	int index = 0;

	if (linear < sizeof(*ip) + sizeof(*tcp) ||
	    DIV_ROUND_UP(fragmented, PAGE_SIZE) > MAX_SKB_FRAGS ||
	    linear + fragmented > 65535)
		return NULL;
	skb = alloc_skb(linear, GFP_KERNEL);
	if (!skb)
		return NULL;
	memset(skb_put(skb, linear), 0x5a, linear);
	while (left) {
		struct page *page = alloc_page(GFP_KERNEL);

		if (!page)
			goto failed;
		chunk = min_t(u32, left, PAGE_SIZE);
		memset(page_address(page), 0xa0 + index, chunk);
		skb_add_rx_frag(skb, index++, page, 0, chunk, PAGE_SIZE);
		left -= chunk;
	}
	skb->dev = dev;
	skb->protocol = htons(ETH_P_IP);
	skb_reset_mac_header(skb);
	skb_reset_network_header(skb);
	skb_set_transport_header(skb, sizeof(*ip));
	skb_reset_mac_len(skb);
	ip = ip_hdr(skb);
	memset(ip, 0, sizeof(*ip));
	ip->version = 4;
	ip->ihl = 5;
	ip->ttl = 64;
	ip->protocol = IPPROTO_TCP;
	ip->tot_len = htons(skb->len);
	ip->saddr = htonl(0xc0000201);
	ip->daddr = htonl(0xc0000202);
	tcp = tcp_hdr(skb);
	memset(tcp, 0, sizeof(*tcp));
	tcp->source = htons(12345);
	tcp->dest = htons(443);
	tcp->doff = 5;
	tcp->ack = 1;
	tcp->window = htons(4096);
	if (gso) {
		skb_shinfo(skb)->gso_type = SKB_GSO_TCPV4;
		skb_shinfo(skb)->gso_size = TEST_MTU - sizeof(*ip) - sizeof(*tcp);
		skb_shinfo(skb)->gso_segs = DIV_ROUND_UP(skb->len - sizeof(*ip) -
						       sizeof(*tcp),
						       skb_shinfo(skb)->gso_size);
		skb->ip_summed = CHECKSUM_PARTIAL;
		skb->csum_start = skb_transport_header(skb) - skb->head;
		skb->csum_offset = offsetof(struct tcphdr, check);
	}
	bpf_compute_data_end(skb);
	return skb;
failed:
	kfree_skb(skb);
	return NULL;
}

static void save_state(const struct sk_buff *skb, struct packet_state *s)
{
	int i;

	memset(s, 0, sizeof(*s));
	s->len = skb->len;
	s->data_len = skb->data_len;
	s->head_len = skb_headlen(skb);
	s->network = skb_network_header(skb) - skb->data;
	s->transport = skb_transport_header(skb) - skb->data;
	s->csum_start = skb_checksum_start_offset(skb);
	s->csum_offset = skb->csum_offset;
	s->ip_summed = skb->ip_summed;
	s->protocol = skb->protocol;
	s->gso_size = skb_shinfo(skb)->gso_size;
	s->gso_segs = skb_shinfo(skb)->gso_segs;
	s->gso_type = skb_shinfo(skb)->gso_type;
	s->nr_frags = skb_shinfo(skb)->nr_frags;
	for (i = 0; i < s->nr_frags; i++) {
		const skb_frag_t *f = &skb_shinfo(skb)->frags[i];

		s->pages[i] = skb_frag_page(f);
		s->frag_offset[i] = f->page_offset;
		s->frag_size[i] = skb_frag_size(f);
	}
}

static bool same_packet_state(const struct sk_buff *skb,
			      const struct packet_state *old, u32 added)
{
	struct packet_state now;

	save_state(skb, &now);
	now.len -= added;
	now.head_len -= added;
	now.network -= added;
	now.transport -= added;
	/* csum_start is meaningful only for CHECKSUM_PARTIAL. */
	if (old->ip_summed == CHECKSUM_PARTIAL)
		now.csum_start -= added;
	else
		now.csum_start = old->csum_start;
	return !memcmp(&now, old, sizeof(now));
}

static int run_case(const struct bpf_func_proto *helper, struct net_device *dev,
		    const char *name, u32 linear, u32 fragmented, bool gso,
		    bool clone, u32 added, u64 flags, int expected)
{
	struct sk_buff *skb = NULL, *original = NULL;
	struct packet_state before, original_before;
	struct bpf_skb_data_end *cb;
	u8 *payload = NULL, *after = NULL;
	struct page *held_pages[MAX_SKB_FRAGS] = { NULL };
	unsigned int held_nr = 0;
	u8 *old_head, *old_data;
	u32 old_tail, old_end;
	u16 old_mac_header, old_mac_len;
	int error = -EINVAL, returned = -EINVAL;
	u32 i;

	original = make_packet(dev, linear, fragmented, gso);
	if (!original)
		return fail_case(name, "allocate-packet", -ENOMEM);
	skb = original;
	if (clone) {
		skb = skb_clone(original, GFP_KERNEL);
		if (!skb) {
			error = fail_case(name, "allocate-clone", -ENOMEM);
			goto out;
		}
		if (!skb_cloned(skb) || skb_shared(skb) || skb_shared(original)) {
			error = fail_case(name, "clone-must-share-data-only", -EINVAL);
			goto out;
		}
		save_state(original, &original_before);
	}
	save_state(skb, &before);
	/* Keep one audit reference per original fragment. After both skb structs
	 * are released, exactly this reference must remain, even after COW. */
	for (i = 0; i < before.nr_frags; i++) {
		held_pages[held_nr++] = before.pages[i];
		get_page(before.pages[i]);
	}
	payload = kmalloc(before.len, GFP_KERNEL);
	after = kmalloc(before.len, GFP_KERNEL);
	if (!payload || !after) {
		error = fail_case(name, "allocate-comparison", -ENOMEM);
		goto out;
	}
	if (skb_copy_bits(skb, 0, payload, before.len)) {
		error = fail_case(name, "snapshot-payload", -EINVAL);
		goto out;
	}
	old_head = skb->head;
	old_data = skb->data;
	old_tail = skb_tail_pointer(skb) - skb->head;
	old_end = skb_end_offset(skb);
	old_mac_header = skb->mac_header;
	old_mac_len = skb->mac_len;
	cb = (struct bpf_skb_data_end *)skb->cb;
	cb->data_end = NULL; /* The actual helper must refresh this even on error. */
	preempt_disable();
	rcu_read_lock();
	returned = (int)helper->func((u64)(unsigned long)skb, added, flags, 0, 0);
	rcu_read_unlock();
	preempt_enable();
	if (returned != expected) {
		pr_err(PREFIX "case=%s returned=%d expected=%d\n", name,
		       returned, expected);
		error = fail_case(name, "helper-return", -EINVAL);
		goto out;
	}
	if (cb->data_end != skb->data + skb_headlen(skb)) {
		error = fail_case(name, "data-end-refresh", -EINVAL);
		goto out;
	}
	if (expected) {
		if (skb->head != old_head || skb->data != old_data ||
		    skb_tail_pointer(skb) - skb->head != old_tail ||
		    skb_end_offset(skb) != old_end ||
		    skb->mac_header != old_mac_header || skb->mac_len != old_mac_len ||
		    !same_packet_state(skb, &before, 0)) {
			error = fail_case(name, "rejection-mutated-packet", -EINVAL);
			goto out;
		}
	} else {
		if (!same_packet_state(skb, &before, added) ||
		    skb_mac_header(skb) != skb->data ||
		    skb->mac_len != before.network + added || skb_cloned(skb)) {
			error = fail_case(name, "growth-metadata-or-cow", -EINVAL);
			goto out;
		}
		for (i = 0; i < added; i++) {
			if (skb->data[i]) {
				error = fail_case(name, "new-header-not-zero", -EINVAL);
				goto out;
			}
		}
	}
	if (skb_copy_bits(skb, expected ? 0 : added, after, before.len) ||
	    memcmp(payload, after, before.len)) {
		error = fail_case(name, "payload-changed", -EINVAL);
		goto out;
	}
	if (clone && (!same_packet_state(original, &original_before, 0) ||
		      skb_copy_bits(original, 0, after, before.len) ||
		      memcmp(payload, after, before.len))) {
		error = fail_case(name, "original-clone-changed", -EINVAL);
		goto out;
	}
	error = 0;
out:
	kfree(after);
	kfree(payload);
	if (skb != original)
		kfree_skb(skb);
	kfree_skb(original);
	for (i = 0; i < held_nr; i++) {
		if (page_count(held_pages[i]) != 1)
			error = fail_case(name, "fragment-reference-leak", -EINVAL);
		put_page(held_pages[i]);
	}
	if (!error) {
		passed_tests++;
		pr_info(PREFIX "PASS case=%s old_len=%u fragments=%u gso=%u cloned=%u add=%u result=%d\n",
			name, before.len, before.nr_frags, before.gso_size != 0,
			clone, added, returned);
	}
	return error;
}

static int __init lya_skb_head_init(void)
{
	const struct bpf_func_proto *helper;
	struct bpf_prog *prog;
	struct net_device *dev;
	int error;

	if (prog_fd < 0)
		return fail_case("setup", "missing-prog-fd", -EINVAL);
	prog = bpf_prog_get_type(prog_fd, BPF_PROG_TYPE_SCHED_CLS);
	if (IS_ERR(prog))
		return fail_case("setup", "get-sched-cls-program", PTR_ERR(prog));
	if (!prog->aux || !prog->aux->ops || !prog->aux->ops->get_func_proto) {
		error = fail_case("setup", "missing-verifier-ops", -EINVAL);
		goto put_prog;
	}
	helper = prog->aux->ops->get_func_proto(TEST_HELPER_ID);
	if (!helper || !helper->func || helper->arg1_type != ARG_PTR_TO_CTX ||
	    helper->ret_type != RET_INTEGER) {
		error = fail_case("setup", "helper-43-unavailable", -EOPNOTSUPP);
		goto put_prog;
	}
	/* Only skb->dev MTU/type metadata is needed. No net_device lifecycle or
	 * networking operation is invoked on this unregistered private object. */
	dev = kzalloc(sizeof(*dev), GFP_KERNEL);
	if (!dev) {
		error = fail_case("setup", "allocate-private-dev", -ENOMEM);
		goto put_prog;
	}
	dev->mtu = TEST_MTU;
	dev->hard_header_len = 0;
	/* This 4.9 tree uses ARPHRD_NONE for raw-IP (see qmi_wwan). */
	dev->type = ARPHRD_NONE;
#define RUN(name, linear, fragmented, gso, clone, added, flags, expected) do { \
	error = run_case(helper, dev, name, linear, fragmented, gso, clone, \
			 added, flags, expected); \
	if (error) \
		goto free_dev; \
} while (0)
	RUN("rawip-mtu1500-plus14", 1500, 0, false, false, ETH_HLEN, 0, 0);
	RUN("cow-clone-plus14", 1500, 0, false, true, ETH_HLEN, 0, 0);
	RUN("nonlinear-fragment-plus14", 100, 1400, false, false, ETH_HLEN, 0, 0);
	RUN("cow-nonlinear-plus14", 100, 1400, false, true, ETH_HLEN, 0, 0);
	RUN("gso-large-payload-plus14", 40, TEST_GSO_PAYLOAD, true, false,
	    ETH_HLEN, 0, 0);
	RUN("zero-head", 1500, 0, false, false, 0, 0, 0);
	RUN("reject-flags", 1500, 0, false, false, ETH_HLEN, 1, -EINVAL);
	RUN("reject-u32-wrap", 1500, 0, false, false, U32_MAX - 1500 + 1,
	    0, -EINVAL);
	RUN("reject-large-gso-head", 40, TEST_GSO_PAYLOAD, true, false,
	    SKB_MAX_ALLOC + 1, 0, -EINVAL);
	RUN("reject-large-nongso-total", 1500, 0, false, false,
	    SKB_MAX_ALLOC - 1500 + 1, 0, -EINVAL);
#undef RUN
	pr_info(PREFIX "COMPLETE passed_tests=%u helper=43 no_network_operations=1\n",
		passed_tests);
free_dev:
	kfree(dev);
put_prog:
	bpf_prog_put(prog);
	return error;
}

static void __exit lya_skb_head_exit(void)
{
	pr_info(PREFIX "UNLOADED passed_tests=%u\n", passed_tests);
}

module_init(lya_skb_head_init);
module_exit(lya_skb_head_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("One-shot owned RAWIP/clone/fragment/GSO helper43 tests");
