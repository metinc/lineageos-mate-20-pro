// SPDX-License-Identifier: GPL-2.0
/* One-shot tests of the compiled helpers 50, 31 and 40 on owned skbs.
 * No registration, attachment, receive, transmit or segmentation is performed.
 * The retained SCHED_CLS fd only supplies the real helper function pointers.
 */
#include <linux/bpf.h>
#include <linux/err.h>
#include <linux/etherdevice.h>
#include <linux/filter.h>
#include <linux/if_arp.h>
#include <linux/init.h>
#include <linux/ip.h>
#include <linux/ipv6.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/netdevice.h>
#include <linux/skbuff.h>
#include <linux/slab.h>
#include <linux/tcp.h>

#define PREFIX "lya_skb_adjust_test: "
#define EXPECTED_BASE_CASES 71
#define EXPECTED_CHAIN_CASES 4
#define ENOTSUPP_TEST 524

static int prog_fd = -1;
module_param(prog_fd, int, 0);
static bool chain_only;
module_param(chain_only, bool, 0);
static unsigned int passed_tests;
module_param(passed_tests, uint, 0444);
MODULE_PARM_DESC(prog_fd, "SCHED_CLS fd owned by the finit_module caller");
MODULE_PARM_DESC(chain_only, "Run four strict helper31/40/50 CLAT chains instead of 71 helper50 cases");
MODULE_PARM_DESC(passed_tests, "Successful cases including cleanup and full-chain checksum");

enum shape { LINEAR, PAGE_FRAG, FRAG_LIST };
enum flaw {
	VALID, BAD_FLAGS, BAD_MODE, BAD_PROTOCOL, NO_MAC, BAD_MAC, BAD_NETWORK,
	ENCAPSULATED, MSS_UNDER, MSS_OVER, MSS_BY_FRAGS, GSO_UDP, GSO_WRONG_IP
};

struct test_case {
	const char *name;
	bool ip6, ether, clone, gso;
	u8 checksum, shape, flaw;
	s32 delta;
	int expected;
};

struct state {
	u32 len, data_len, linear, gso_type, sum;
	int mac, network, transport, csum_start;
	u16 csum_offset, gso_size, gso_segs, mac_len;
	__be16 protocol;
	u8 checksum, level, encapsulation, nr_frags;
	bool frag_list;
};

struct fixture {
	struct sk_buff *skb, *original, *held_child;
	struct page *held_pages[MAX_SKB_FRAGS];
	u32 held_nr, l2, iplen, transport;
	u8 *initial;
	struct state old;
};

struct helpers {
	const struct bpf_func_proto *adjust, *proto, *update;
};

static int failure(const char *name, const char *reason, int error)
{
	pr_err(PREFIX "FAIL case=%s reason=%s errno=%d\n", name, reason, error);
	return error;
}

/* Independent byte-wise Internet checksum oracle. No csum_partial/add/sub,
 * skb_checksum or kernel checksum-fold implementation is used here. Values
 * returned are non-complemented network-order sums represented as host u16.
 */
static u16 fold_sum(u64 sum)
{
	while (sum >> 16)
		sum = (sum & 0xffff) + (sum >> 16);
	return sum;
}

static u16 byte_sum(const u8 *bytes, u32 len)
{
	u64 sum = 0;
	u32 i;

	for (i = 0; i + 1 < len; i += 2)
		sum += ((u32)bytes[i] << 8) | bytes[i + 1];
	if (i < len)
		sum += (u32)bytes[i] << 8;
	return fold_sum(sum);
}

static u16 skb_sum_value(const struct sk_buff *skb)
{
	u32 native = (__force u32)skb->csum;

	return ntohs((__force __be16)fold_sum(native));
}

static bool sums_equal(u16 left, u16 right)
{
	/* One's complement has two encodings of zero. */
	return left == right || (!(u16)~left && !right) || (!left && !(u16)~right);
}

static void put_be16(u8 *p, u16 value)
{
	p[0] = value >> 8;
	p[1] = value;
}

static void capture_state(const struct sk_buff *skb, struct state *s)
{
	memset(s, 0, sizeof(*s));
	s->len = skb->len;
	s->data_len = skb->data_len;
	s->linear = skb_headlen(skb);
	s->mac = skb->mac_header - skb_headroom(skb);
	s->network = skb_network_offset(skb);
	s->transport = skb_transport_header(skb) - skb->data;
	s->csum_start = skb_checksum_start_offset(skb);
	s->csum_offset = skb->csum_offset;
	s->sum = (__force u32)skb->csum;
	s->checksum = skb->ip_summed;
	s->level = skb->csum_level;
	s->protocol = skb->protocol;
	s->mac_len = skb->mac_len;
	s->gso_size = skb_shinfo(skb)->gso_size;
	s->gso_segs = skb_shinfo(skb)->gso_segs;
	s->gso_type = skb_shinfo(skb)->gso_type;
	s->nr_frags = skb_shinfo(skb)->nr_frags;
	s->frag_list = skb_has_frag_list(skb);
	s->encapsulation = skb->encapsulation;
}

static int cleanup_fixture(struct fixture *f, const char *name, int error)
{
	u32 i;

	if (f->skb != f->original)
		kfree_skb(f->skb);
	kfree_skb(f->original);
	/* Audit holds keep descriptors/pages live until their final refcount is
	 * checked. frag_list child sharing is genuine and legal, including COW. */
	if (f->held_child) {
		if (atomic_read(&f->held_child->users) != 1)
			error = failure(name, "frag-list-reference-leak", -EINVAL);
		kfree_skb(f->held_child);
	}
	for (i = 0; i < f->held_nr; i++) {
		if (page_count(f->held_pages[i]) != 1)
			error = failure(name, "page-reference-leak", -EINVAL);
		put_page(f->held_pages[i]);
	}
	kfree(f->initial);
	return error;
}

static void fill_packet(u8 *bytes, u32 len, u32 l2, bool ip6, u32 gap,
			bool partial)
{
	u32 iplen = ip6 ? 40 : 20, transport = l2 + iplen + gap;
	u32 tcp_len = len - transport, i;
	u8 pseudo[40] = { 0 };
	u16 psum, sum;

	for (i = 0; i < len; i++)
		bytes[i] = (i * 29 + 7) & 0xff;
	if (l2) {
		memset(bytes, 0x12, 6);
		memset(bytes + 6, 0x34, 6);
		put_be16(bytes + 12, ip6 ? ETH_P_IPV6 : ETH_P_IP);
	}
	memset(bytes + l2, 0, iplen);
	if (ip6) {
		bytes[l2] = 0x60;
		put_be16(bytes + l2 + 4, len - l2 - 40);
		bytes[l2 + 6] = gap ? IPPROTO_FRAGMENT : IPPROTO_TCP;
		bytes[l2 + 7] = 61;
		/* 64:ff9b::192.0.2.x has the same one's-complement address sum
		 * as its IPv4 mapping. The first 20 header bytes still have a
		 * nonzero sum, so the CLAT fixture cannot hide double subtraction. */
		bytes[l2 + 9] = 0x64; bytes[l2 + 10] = 0xff; bytes[l2 + 11] = 0x9b;
		bytes[l2 + 20] = 192; bytes[l2 + 22] = 2; bytes[l2 + 23] = 1;
		bytes[l2 + 25] = 0x64; bytes[l2 + 26] = 0xff; bytes[l2 + 27] = 0x9b;
		bytes[l2 + 36] = 192; bytes[l2 + 38] = 2; bytes[l2 + 39] = 2;
		memcpy(pseudo, bytes + l2 + 8, 32);
		put_be16(pseudo + 34, tcp_len);
		pseudo[39] = IPPROTO_TCP;
		if (gap) {
			memset(bytes + l2 + 40, 0, gap);
			bytes[l2 + 40] = IPPROTO_TCP;
			bytes[l2 + 44] = 0x12; bytes[l2 + 45] = 0x34;
			bytes[l2 + 46] = 0x56; bytes[l2 + 47] = 0x78;
		}
	} else {
		bytes[l2] = 0x45 + gap / 4;
		put_be16(bytes + l2 + 2, len - l2);
		bytes[l2 + 8] = 61;
		bytes[l2 + 9] = IPPROTO_TCP;
		bytes[l2 + 12] = 192; bytes[l2 + 14] = 2; bytes[l2 + 15] = 1;
		bytes[l2 + 16] = 192; bytes[l2 + 18] = 2; bytes[l2 + 19] = 2;
		if (gap)
			memset(bytes + l2 + 20, 1, gap); /* IPv4 NOP options. */
		memcpy(pseudo, bytes + l2 + 12, 8);
		pseudo[9] = IPPROTO_TCP;
		put_be16(pseudo + 10, tcp_len);
		put_be16(bytes + l2 + 10, ~byte_sum(bytes + l2, iplen + gap));
	}
	memset(bytes + transport, 0, 20);
	put_be16(bytes + transport, 12345);
	put_be16(bytes + transport + 2, 443);
	bytes[transport + 12] = 0x50;
	bytes[transport + 13] = 0x10;
	put_be16(bytes + transport + 14, 4096);
	psum = byte_sum(pseudo, ip6 ? 40 : 12);
	sum = fold_sum((u32)psum + byte_sum(bytes + transport, tcp_len));
	put_be16(bytes + transport + 16, partial ? psum : (u16)~sum);
}

static bool tcp_oracle(const u8 *bytes, u32 len, u32 network, u32 transport,
		       bool ip6, bool partial)
{
	u8 pseudo[40] = { 0 };
	u32 tcp_len;
	u16 psum, stored;

	if (transport > len || len - transport < 20)
		return false;
	tcp_len = len - transport;
	if (ip6) {
		memcpy(pseudo, bytes + network + 8, 32);
		put_be16(pseudo + 34, tcp_len);
		pseudo[39] = IPPROTO_TCP;
	} else {
		memcpy(pseudo, bytes + network + 12, 8);
		pseudo[9] = IPPROTO_TCP;
		put_be16(pseudo + 10, tcp_len);
	}
	psum = byte_sum(pseudo, ip6 ? 40 : 12);
	stored = ((u16)bytes[transport + 16] << 8) | bytes[transport + 17];
	if (partial)
		return sums_equal(stored, psum);
	return fold_sum((u32)psum + byte_sum(bytes + transport, tcp_len)) == 0xffff;
}

static int make_fixture(struct fixture *f, struct net_device *dev,
			const struct test_case *t, bool force_fragment)
{
	u32 gap = force_fragment || (t->delta < 0 && !t->expected) ? 8 : 0;
	u32 payload = t->gso ? 5000 : 193;
	u32 len, linear, copied, i;
	u8 *bytes;
	struct sk_buff *skb;

	memset(f, 0, sizeof(*f));
	f->l2 = t->ether ? ETH_HLEN : 0;
	f->iplen = t->ip6 ? 40 : 20;
	f->transport = f->l2 + f->iplen + gap;
	len = f->transport + 20 + payload;
	bytes = kmalloc(len, GFP_KERNEL);
	if (!bytes)
		return -ENOMEM;
	f->initial = bytes;
	fill_packet(bytes, len, f->l2, t->ip6, gap,
		    t->checksum == CHECKSUM_PARTIAL);
	linear = t->shape == LINEAR ? len :
		 (t->gso ? f->transport + 20 :
		  f->l2 + f->iplen + (t->delta < 0 ? 4 : -4));
	skb = alloc_skb(linear, GFP_KERNEL);
	if (!skb)
		return -ENOMEM;
	f->skb = f->original = skb;
	memcpy(skb_put(skb, linear), bytes, linear);
	if (t->shape == PAGE_FRAG) {
		copied = linear;
		for (i = 0; copied < len; i++) {
			struct page *page;
			u32 count = min_t(u32, len - copied, PAGE_SIZE - 17);

			if (i >= MAX_SKB_FRAGS)
				return -EINVAL;
			page = alloc_page(GFP_KERNEL);
			if (!page)
				return -ENOMEM;
			memcpy((u8 *)page_address(page) + 17, bytes + copied, count);
			skb_add_rx_frag(skb, i, page, 17, count, PAGE_SIZE);
			get_page(page);
			f->held_pages[f->held_nr++] = page;
			copied += count;
		}
	} else if (t->shape == FRAG_LIST) {
		struct sk_buff *child = alloc_skb(len - linear, GFP_KERNEL);

		if (!child)
			return -ENOMEM;
		memcpy(skb_put(child, len - linear), bytes + linear, len - linear);
		skb_shinfo(skb)->frag_list = child;
		skb->len += child->len;
		skb->data_len += child->len;
		skb->truesize += child->truesize;
		f->held_child = skb_get(child);
	}
	dev->hard_header_len = f->l2;
	dev->type = t->ether ? ARPHRD_ETHER : ARPHRD_NONE;
	skb->dev = dev;
	skb->protocol = htons(t->ip6 ? ETH_P_IPV6 : ETH_P_IP);
	skb_reset_mac_header(skb);
	skb_set_network_header(skb, f->l2);
	skb_set_transport_header(skb, f->transport);
	skb_reset_mac_len(skb);
	skb->ip_summed = t->checksum;
	if (t->checksum == CHECKSUM_COMPLETE)
		skb->csum = (__force __wsum)htons(byte_sum(bytes + f->l2, len - f->l2));
	else if (t->checksum == CHECKSUM_PARTIAL) {
		skb->csum_start = skb->transport_header;
		skb->csum_offset = 16;
	} else if (t->checksum == CHECKSUM_UNNECESSARY) {
		skb->csum_level = 2; /* Verify invalidation of stacked checksum metadata. */
	}
	if (t->gso) {
		skb_shinfo(skb)->gso_size = t->ip6 ? 1440 : 1460;
		skb_shinfo(skb)->gso_segs = DIV_ROUND_UP(payload, skb_shinfo(skb)->gso_size);
		skb_shinfo(skb)->gso_type = t->ip6 ? SKB_GSO_TCPV6 : SKB_GSO_TCPV4;
	}
	switch (t->flaw) {
	case BAD_PROTOCOL: skb->protocol = htons(ETH_P_ARP); break;
	case NO_MAC: skb->mac_header = (typeof(skb->mac_header))~0U; break;
	case BAD_MAC: skb->mac_header++; break;
	case BAD_NETWORK: skb->network_header = skb->len + 1; break;
	case ENCAPSULATED: skb->encapsulation = 1; break;
	case MSS_UNDER: skb_shinfo(skb)->gso_size = 8; break;
	case MSS_OVER: skb_shinfo(skb)->gso_size = 65530; break;
	case MSS_BY_FRAGS: skb_shinfo(skb)->gso_size = GSO_BY_FRAGS; break;
	case GSO_UDP: skb_shinfo(skb)->gso_type = SKB_GSO_UDP; break;
	case GSO_WRONG_IP: skb_shinfo(skb)->gso_type = t->ip6 ? SKB_GSO_TCPV4 : SKB_GSO_TCPV6; break;
	default: break;
	}
	bpf_compute_data_end(skb);
	capture_state(skb, &f->old);
	if (t->clone) {
		f->skb = skb_clone(skb, GFP_KERNEL);
		if (!f->skb)
			return -ENOMEM;
		if (!skb_cloned(f->skb) || skb_shared(f->skb) || skb_shared(skb))
			return -EINVAL;
	}
	return 0;
}

static u64 call_helper(const struct bpf_func_proto *fn, struct sk_buff *skb,
			 u64 arg2, u64 arg3, u64 arg4)
{
	u64 result;

	preempt_disable();
	rcu_read_lock();
	result = fn->func((u64)(unsigned long)skb, arg2, arg3, arg4, 0);
	rcu_read_unlock();
	preempt_enable();
	return result;
}

static int run_adjust(const struct helpers *h, struct net_device *dev,
		      const struct test_case *t)
{
	struct fixture f;
	struct state now;
	struct bpf_skb_data_end *cb;
	u8 *expected = NULL, *actual = NULL;
	u32 length, off, diff, expected_gso_type;
	int error, returned;

	error = make_fixture(&f, dev, t, false);
	if (error) {
		failure(t->name, "fixture", error);
		goto out;
	}
	length = t->expected ? f.old.len : f.old.len + t->delta;
	expected = kmalloc(length, GFP_KERNEL);
	actual = kmalloc(max(length, f.old.len), GFP_KERNEL);
	if (!expected || !actual) {
		error = failure(t->name, "comparison-allocation", -ENOMEM);
		goto out;
	}
	off = f.l2 + f.iplen;
	diff = t->delta < 0 ? -(s64)t->delta : t->delta;
	if (t->expected) {
		memcpy(expected, f.initial, length);
	} else if (t->delta < 0) {
		memcpy(expected, f.initial, off);
		memcpy(expected + off, f.initial + off + diff, length - off);
	} else {
		memcpy(expected, f.initial, off);
		memset(expected + off, 0, diff);
		memcpy(expected + off + diff, f.initial + off, f.old.len - off);
	}
	cb = (struct bpf_skb_data_end *)f.skb->cb;
	cb->data_end = NULL;
	returned = (int)call_helper(h->adjust, f.skb, (u64)(s64)t->delta,
				   t->flaw == BAD_MODE ? 1 : 0,
				   t->flaw == BAD_FLAGS ? 1 : 0);
	if (returned != t->expected) {
		pr_err(PREFIX "case=%s returned=%d expected=%d\n", t->name, returned, t->expected);
		error = failure(t->name, "helper-return", -EINVAL);
		goto out;
	}
	if (f.skb->len != length || skb_copy_bits(f.skb, 0, actual, length) ||
	    memcmp(expected, actual, length) ||
	    cb->data_end != f.skb->data + skb_headlen(f.skb)) {
		error = failure(t->name, "packet-bytes-length-data-end", -EINVAL);
		goto out;
	}
	capture_state(f.skb, &now);
	if (t->expected) {
		if (memcmp(&now, &f.old, sizeof(now))) {
			error = failure(t->name, "validation-rejection-mutated-metadata", -EINVAL);
			goto out;
		}
	} else {
		u8 want_checksum = t->checksum == CHECKSUM_UNNECESSARY ? CHECKSUM_NONE : t->checksum;

		if (now.mac != 0 || now.network != f.old.network ||
		    now.transport != f.old.transport + t->delta ||
		    now.mac_len != f.old.mac_len || now.protocol != f.old.protocol ||
		    now.checksum != want_checksum ||
		    (t->checksum == CHECKSUM_UNNECESSARY && now.level != 0) ||
		    (t->clone && skb_cloned(f.skb))) {
			error = failure(t->name, "header-offsets-checksum-mode-cow", -EINVAL);
			goto out;
		}
		if (t->checksum == CHECKSUM_PARTIAL &&
		    (now.csum_start != f.old.csum_start + t->delta ||
		     now.csum_offset != f.old.csum_offset)) {
			error = failure(t->name, "partial-checksum-offset", -EINVAL);
			goto out;
		}
		if (!tcp_oracle(actual, length, f.l2, now.transport, t->ip6,
				t->checksum == CHECKSUM_PARTIAL)) {
			error = failure(t->name, "independent-tcp-checksum-or-partial-seed", -EINVAL);
			goto out;
		}
		expected_gso_type = t->gso ? f.old.gso_type | SKB_GSO_DODGY : f.old.gso_type;
		if (now.gso_type != expected_gso_type ||
		    now.gso_size != (t->gso ? f.old.gso_size - t->delta : f.old.gso_size) ||
		    now.gso_segs != (t->gso ? 0 : f.old.gso_segs) ||
		    (t->gso && t->shape == FRAG_LIST && t->delta >= 0 && skb_is_nonlinear(f.skb))) {
			error = failure(t->name, "gso-mss-flags-segments-topology", -EINVAL);
			goto out;
		}
	}
	if (t->checksum == CHECKSUM_COMPLETE &&
	    !sums_equal(skb_sum_value(f.skb), byte_sum(expected + f.l2, length - f.l2))) {
		pr_err(PREFIX "case=%s checksum=%04x oracle=%04x\n", t->name,
		       skb_sum_value(f.skb), byte_sum(expected + f.l2, length - f.l2));
		error = failure(t->name, "independent-complete-checksum", -EINVAL);
		goto out;
	}
	if (t->clone) {
		capture_state(f.original, &now);
		if (memcmp(&now, &f.old, sizeof(now)) ||
		    skb_copy_bits(f.original, 0, actual, f.old.len) ||
		    memcmp(actual, f.initial, f.old.len)) {
			error = failure(t->name, "original-clone-mutated", -EINVAL);
			goto out;
		}
	}
	error = 0;
out:
	kfree(actual);
	kfree(expected);
	error = cleanup_fixture(&f, t->name, error);
	if (!error) {
		passed_tests++;
		pr_info(PREFIX "PASS case=%s delta=%d checksum=%u shape=%u clone=%u gso=%u\n",
			t->name, t->delta, t->checksum, t->shape, t->clone, t->gso);
	}
	return error;
}

/* Full Android CLAT sequence. H31 and H40 are called exactly as in clatd.c;
 * neither the oracle nor the fixture hides a wrong intermediate correction.
 * A checksum failure is an explicit chain failure, not an H50 workaround.
 */
static int run_clat_chain(const struct helpers *h, struct net_device *dev,
			  bool ether, bool complete)
{
	struct test_case t = {
		.name = complete ? (ether ? "clat-ether-complete" : "clat-raw-complete") :
				   (ether ? "clat-ether-none" : "clat-raw-none"),
		.ip6 = true, .ether = ether, .checksum = complete ? CHECKSUM_COMPLETE : CHECKSUM_NONE,
		.shape = LINEAR, .delta = -8
	};
	struct fixture f;
	u8 ip4[20] = { 0 }, eth[ETH_HLEN], *expected = NULL, *actual = NULL;
	u32 length, sum6 = 0, i;
	u64 result;
	int error;

	error = make_fixture(&f, dev, &t, true);
	if (error) {
		failure(t.name, "fixture", error);
		goto out;
	}
	length = f.old.len - 28;
	expected = kmalloc(length, GFP_KERNEL);
	actual = kmalloc(length, GFP_KERNEL);
	if (!expected || !actual) {
		error = failure(t.name, "comparison-allocation", -ENOMEM);
		goto out;
	}
	if (ether) {
		memcpy(eth, f.initial, ETH_HLEN);
		put_be16(eth + 12, ETH_P_IP);
		memcpy(expected, eth, ETH_HLEN);
	}
	ip4[0] = 0x45;
	put_be16(ip4 + 2, length - f.l2);
	put_be16(ip4 + 4, 0x5678);
	ip4[8] = 61; ip4[9] = IPPROTO_TCP;
	ip4[12] = 192; ip4[14] = 2; ip4[15] = 1;
	ip4[16] = 192; ip4[18] = 2; ip4[19] = 2;
	put_be16(ip4 + 10, ~byte_sum(ip4, sizeof(ip4)));
	memcpy(expected + f.l2, ip4, sizeof(ip4));
	memcpy(expected + f.l2 + 20, f.initial + f.l2 + 48, length - f.l2 - 20);
	/* Exact native-u16 accumulation from Android's source, on little-endian
	 * ARM64. The independent end oracle still processes bytes in network order. */
	for (i = 0; i < 40; i += 2) {
		u32 word = f.initial[f.l2 + i] | ((u32)f.initial[f.l2 + i + 1] << 8);
		sum6 += ~word;
	}
	result = call_helper(h->proto, f.skb, htons(ETH_P_IP), 0, 0);
	if ((int)result) {
		error = failure(t.name, "helper31", (int)result);
		goto out;
	}
	result = call_helper(h->update, f.skb, sum6, 0, 0);
	if ((!complete && (int)result != -ENOTSUPP_TEST) ||
	    (complete && (u32)result != (__force u32)f.skb->csum)) {
		error = failure(t.name, "helper40", -EINVAL);
		goto out;
	}
	result = call_helper(h->adjust, f.skb, (u64)(s64)-8, 0, 0);
	if ((int)result) {
		error = failure(t.name, "helper50", (int)result);
		goto out;
	}
	if (ether)
		memcpy(f.skb->data, eth, ETH_HLEN);
	memcpy(f.skb->data + f.l2, ip4, sizeof(ip4));
	if (f.skb->len != length || f.skb->protocol != htons(ETH_P_IP) ||
	    skb_network_offset(f.skb) != f.l2 ||
	    skb_transport_header(f.skb) - f.skb->data != f.l2 + 20 ||
	    skb_copy_bits(f.skb, 0, actual, length) || memcmp(actual, expected, length)) {
		error = failure(t.name, "chain-bytes-or-offsets", -EINVAL);
		goto out;
	}
	if (byte_sum(actual + f.l2, 20) != 0xffff ||
	    !tcp_oracle(actual, length, f.l2, f.l2 + 20, false, false)) {
		error = failure(t.name, "independent-ipv4-and-tcp-checksum", -EINVAL);
		goto out;
	}
	if (complete && !sums_equal(skb_sum_value(f.skb),
				   byte_sum(expected + f.l2, length - f.l2))) {
		pr_err(PREFIX "CLAT_CHECKSUM case=%s actual=%04x oracle=%04x initial_ipv6_first20=%04x\n",
		       t.name, skb_sum_value(f.skb), byte_sum(expected + f.l2, length - f.l2),
		       byte_sum(f.initial + f.l2, 20));
		error = failure(t.name, "chain-checksum", -EUCLEAN);
		goto out;
	}
	error = 0;
out:
	kfree(actual);
	kfree(expected);
	error = cleanup_fixture(&f, t.name, error);
	if (!error) {
		passed_tests++;
		pr_info(PREFIX "PASS case=%s helpers=31,40,50\n", t.name);
	}
	return error;
}

#define CASE(n, v6, eth, cs, d, sh, cl, gs, fl, er) \
	{ .name=n, .ip6=v6, .ether=eth, .checksum=cs, .delta=d, .shape=sh, \
	  .clone=cl, .gso=gs, .flaw=fl, .expected=er }
static const struct test_case extra_cases[] = {
	CASE("clone-v4-ether-grow", 0,1,0,8,LINEAR,1,0,VALID,0),
	CASE("clone-v6-raw-shrink", 1,0,2,-8,LINEAR,1,0,VALID,0),
	CASE("page-v6-ether-grow", 1,1,2,8,PAGE_FRAG,0,0,VALID,0),
	CASE("page-v4-raw-shrink", 0,0,2,-8,PAGE_FRAG,0,0,VALID,0),
	CASE("fraglist-v4-ether-grow", 0,1,3,8,FRAG_LIST,0,0,VALID,0),
	CASE("fraglist-v6-raw-shrink", 1,0,2,-8,FRAG_LIST,0,0,VALID,0),
	CASE("clone-page-v4-raw-grow", 0,0,2,8,PAGE_FRAG,1,0,VALID,0),
	CASE("clone-page-v6-ether-shrink", 1,1,2,-8,PAGE_FRAG,1,0,VALID,0),
	CASE("clone-list-v6-raw-grow", 1,0,2,8,FRAG_LIST,1,0,VALID,0),
	CASE("clone-list-v4-ether-shrink", 0,1,2,-8,FRAG_LIST,1,0,VALID,0),
	CASE("gso-v4-grow", 0,1,3,8,LINEAR,0,1,VALID,0),
	CASE("gso-v4-shrink", 0,1,3,-8,LINEAR,0,1,VALID,0),
	CASE("gso-v6-grow", 1,0,3,8,LINEAR,0,1,VALID,0),
	CASE("gso-v6-shrink", 1,0,3,-8,LINEAR,0,1,VALID,0),
	CASE("gso-list-v4-grow", 0,1,3,8,FRAG_LIST,0,1,VALID,0),
	CASE("gso-list-v4-shrink", 0,1,3,-8,FRAG_LIST,0,1,VALID,0),
	CASE("gso-list-v6-grow", 1,0,3,8,FRAG_LIST,0,1,VALID,0),
	CASE("gso-list-v6-shrink", 1,0,3,-8,FRAG_LIST,0,1,VALID,0),
	CASE("reject-flags", 0,1,2,8,LINEAR,0,0,BAD_FLAGS,-EINVAL),
	CASE("reject-mode", 0,1,2,8,LINEAR,0,0,BAD_MODE,-ENOTSUPP_TEST),
	CASE("reject-protocol", 0,1,2,8,LINEAR,0,0,BAD_PROTOCOL,-ENOTSUPP_TEST),
	CASE("reject-odd-grow", 0,0,0,3,LINEAR,0,0,VALID,-EINVAL),
	CASE("reject-odd-shrink", 0,0,0,-3,LINEAR,0,0,VALID,-EINVAL),
	CASE("reject-large-grow", 0,0,0,4096,LINEAR,0,0,VALID,-EFAULT),
	CASE("reject-large-shrink", 0,0,0,-4096,LINEAR,0,0,VALID,-EFAULT),
	CASE("reject-int-min", 0,0,0,(-2147483647-1),LINEAR,0,0,VALID,-EFAULT),
	CASE("reject-past-data", 0,0,0,-4094,LINEAR,0,0,VALID,-ENOTSUPP_TEST),
	CASE("reject-unset-mac", 0,0,0,8,LINEAR,0,0,NO_MAC,-ENOTSUPP_TEST),
	CASE("reject-mac-position", 0,0,0,8,LINEAR,0,0,BAD_MAC,-ENOTSUPP_TEST),
	CASE("reject-network-position", 0,0,0,8,LINEAR,0,0,BAD_NETWORK,-ENOTSUPP_TEST),
	CASE("reject-encapsulation", 1,1,0,8,LINEAR,0,0,ENCAPSULATED,-ENOTSUPP_TEST),
	CASE("reject-gso-mss-underflow", 0,0,3,8,LINEAR,0,1,MSS_UNDER,-ENOTSUPP_TEST),
	CASE("reject-gso-mss-overflow", 1,0,3,-8,LINEAR,0,1,MSS_OVER,-ENOTSUPP_TEST),
	CASE("reject-gso-by-frags", 1,0,3,8,LINEAR,0,1,MSS_BY_FRAGS,-ENOTSUPP_TEST),
	CASE("reject-gso-udp", 0,0,3,8,LINEAR,0,1,GSO_UDP,-ENOTSUPP_TEST),
	CASE("reject-gso-protocol", 0,0,3,8,LINEAR,0,1,GSO_WRONG_IP,-ENOTSUPP_TEST),
	CASE("zero-none", 0,0,0,0,LINEAR,0,0,VALID,0),
	CASE("zero-unnecessary", 1,1,1,0,LINEAR,0,0,VALID,0),
	CASE("grow-max-even4094", 1,1,2,4094,LINEAR,0,0,VALID,0),
};
#undef CASE

static int __init lya_skb_adjust_init(void)
{
	struct bpf_prog *prog;
	struct helpers h;
	struct net_device *dev;
	unsigned int ip6, ether, cs, sign, i;
	int error = 0, chain_error = 0;
	char name[80];

	BUILD_BUG_ON(32 + ARRAY_SIZE(extra_cases) != EXPECTED_BASE_CASES);
	if (prog_fd < 0)
		return failure("setup", "missing-prog-fd", -EINVAL);
	prog = bpf_prog_get_type(prog_fd, BPF_PROG_TYPE_SCHED_CLS);
	if (IS_ERR(prog))
		return failure("setup", "sched-cls-fd", PTR_ERR(prog));
	if (!prog->aux || !prog->aux->ops || !prog->aux->ops->get_func_proto) {
		error = failure("setup", "verifier-ops", -EINVAL);
		goto put_prog;
	}
	h.adjust = prog->aux->ops->get_func_proto(50);
	h.proto = prog->aux->ops->get_func_proto(31);
	h.update = prog->aux->ops->get_func_proto(40);
	if (!h.adjust || !h.proto || !h.update ||
	    !h.adjust->func || !h.proto->func || !h.update->func ||
	    h.adjust->arg1_type != ARG_PTR_TO_CTX) {
		error = failure("setup", "helpers-31-40-50", -EOPNOTSUPP);
		goto put_prog;
	}
	dev = kzalloc(sizeof(*dev), GFP_KERNEL);
	if (!dev) {
		error = failure("setup", "private-dev", -ENOMEM);
		goto put_prog;
	}
	dev->mtu = 1500;
	if (chain_only)
		goto chain_tests;
	for (ip6 = 0; ip6 < 2; ip6++)
	for (ether = 0; ether < 2; ether++)
	for (cs = 0; cs < 4; cs++)
	for (sign = 0; sign < 2; sign++) {
		struct test_case t = { .name = name, .ip6 = ip6, .ether = ether,
			.checksum = cs, .delta = sign ? -8 : 8, .shape = LINEAR };

		snprintf(name, sizeof(name), "ipv%u-%s-csum%u-%s", ip6 ? 6 : 4,
			 ether ? "ether" : "raw", cs, sign ? "shrink" : "grow");
		error = run_adjust(&h, dev, &t);
		if (error)
			goto free_dev;
	}
	for (i = 0; i < ARRAY_SIZE(extra_cases); i++) {
		error = run_adjust(&h, dev, &extra_cases[i]);
		if (error)
			goto free_dev;
	}
	if (passed_tests != EXPECTED_BASE_CASES)
		error = failure("summary", "base-case-count", -EINVAL);
	pr_info(PREFIX "COMPLETE mode=base passed_tests=%u expected=%u no_network_operations=1\n",
		passed_tests, EXPECTED_BASE_CASES);
	goto free_dev;
chain_tests:
	/* Run both COMPLETE chain variants even when their known older-helper
	 * contract fails, so one load preserves both independent observations. */
	for (cs = 0; cs < 2; cs++)
	for (ether = 0; ether < 2; ether++) {
		error = run_clat_chain(&h, dev, ether, cs);
		if (error)
			chain_error = error;
	}
	error = chain_error;
	if (!error && passed_tests != EXPECTED_CHAIN_CASES)
		error = failure("summary", "case-count", -EINVAL);
	pr_info(PREFIX "COMPLETE mode=chain passed_tests=%u expected=%u chain_errno=%d no_network_operations=1\n",
		passed_tests, EXPECTED_CHAIN_CASES, chain_error);
free_dev:
	kfree(dev);
put_prog:
	bpf_prog_put(prog);
	return error;
}

static void __exit lya_skb_adjust_exit(void)
{
	pr_info(PREFIX "UNLOADED passed_tests=%u\n", passed_tests);
}
module_init(lya_skb_adjust_init);
module_exit(lya_skb_adjust_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("One-shot real skb helper50 and Android CLAT chain tests");
