// SPDX-License-Identifier: GPL-2.0
/* One-shot CLAT checksum regression on private real SKBs. No interface is
 * registered, no classifier attached, and no returned TC action dispatched.
 * program_mode executes the caller's reviewed CLAT programs and private map;
 * the caller must set every private-map output ifindex to zero.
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
#include <linux/pkt_cls.h>
#include <linux/skbuff.h>
#include <linux/slab.h>
#include <linux/tcp.h>
#include <net/ip.h>

#define PREFIX "lya_clat_checksum_test: "
#define EXPECTED_HELPER_CASES 82
#define EXPECTED_PROGRAM_FRAGMENT_CASES 76
#define EXPECTED_PROGRAM_NOFRAGMENT_CASES 38
#define ENOTSUPP_TEST 524

static int prog_fd = -1, raw_fd = -1, ether_fd = -1;
static bool program_mode, allow_fragments = true;
static unsigned int test_ifindex = 4242, passed_tests;
static unsigned long observed_packets, observed_bytes;
static unsigned long raw_packets, raw_bytes, ether_packets, ether_bytes;
module_param(prog_fd, int, 0);
module_param(raw_fd, int, 0);
module_param(ether_fd, int, 0);
module_param(program_mode, bool, 0);
module_param(allow_fragments, bool, 0);
module_param(test_ifindex, uint, 0);
module_param(passed_tests, uint, 0444);
module_param(observed_packets, ulong, 0444);
module_param(observed_bytes, ulong, 0444);
module_param(raw_packets, ulong, 0444);
module_param(raw_bytes, ulong, 0444);
module_param(ether_packets, ulong, 0444);
module_param(ether_bytes, ulong, 0444);
MODULE_PARM_DESC(prog_fd, "SCHED_CLS helper-provider FD held by finit_module caller");
MODULE_PARM_DESC(program_mode, "Execute reviewed raw_fd/ether_fd CLAT BPF programs instead of direct helpers");
MODULE_PARM_DESC(allow_fragments, "Run Fragment EH fixtures in program mode (4.14 CLAT variant)");
MODULE_PARM_DESC(test_ifindex, "Private device metadata; map key must match; no registered interface");
MODULE_PARM_DESC(observed_bytes, "Sum of successfully tested post-translation L3 lengths in program mode");

enum shape { LINEAR, PAGE_FRAG, FRAG_LIST };
enum mutation { CORRECT, ORIGINAL, RANGE_ONLY, CAST_ONLY };
struct test_case {
 const char *name;
 bool ether, fragment, clone;
 u8 checksum, shape, seed, mutation;
 u32 payload;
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


static void fill_packet(u8 *bytes, u32 len, u32 l2, const struct test_case *t)
{
 u32 transport = l2 + 40 + (t->fragment ? 8 : 0);
 u32 tcp_len = len - transport, i;
 u8 pseudo[40] = { 0 };
 u16 psum, sum;
 for (i = 0; i < len; i++)
  bytes[i] = (i * 29 + 7 + t->seed * 53) & 0xff;
 if (l2) {
  memset(bytes, 0x12, 6); memset(bytes + 6, 0x34, 6);
  put_be16(bytes + 12, ETH_P_IPV6);
 }
 memset(bytes + l2, 0, 40);
 bytes[l2] = t->seed ? 0x6a : 0x60;
 bytes[l2 + 1] = t->seed ? 0xb5 : 0;
 bytes[l2 + 2] = t->seed ? 0x61 : 0;
 bytes[l2 + 3] = t->seed ? 0x27 : 0;
 put_be16(bytes + l2 + 4, len - l2 - 40);
 bytes[l2 + 6] = t->fragment ? IPPROTO_FRAGMENT : IPPROTO_TCP;
 bytes[l2 + 7] = t->seed ? 117 : 61;
 bytes[l2 + 9] = 0x64; bytes[l2 + 10] = 0xff; bytes[l2 + 11] = 0x9b;
 bytes[l2 + 20] = 192; bytes[l2 + 22] = 2; bytes[l2 + 23] = 1;
 bytes[l2 + 25] = 0x64; bytes[l2 + 26] = 0xff; bytes[l2 + 27] = 0x9b;
 bytes[l2 + 36] = 192; bytes[l2 + 38] = 2; bytes[l2 + 39] = 2;
 memcpy(pseudo, bytes + l2 + 8, 32);
 put_be16(pseudo + 34, tcp_len); pseudo[39] = IPPROTO_TCP;
 if (t->fragment) {
  memset(bytes + l2 + 40, 0, 8); bytes[l2 + 40] = IPPROTO_TCP;
  bytes[l2 + 44] = 0x12; bytes[l2 + 45] = 0x34;
  bytes[l2 + 46] = 0x56; bytes[l2 + 47] = t->seed ? 0x79 : 0x78;
 }
 memset(bytes + transport, 0, 20);
 put_be16(bytes + transport, 12345); put_be16(bytes + transport + 2, 443);
 bytes[transport + 12] = 0x50; bytes[transport + 13] = 0x10;
 put_be16(bytes + transport + 14, 4096);
 psum = byte_sum(pseudo, sizeof(pseudo));
 sum = fold_sum((u32)psum + byte_sum(bytes + transport, tcp_len));
 put_be16(bytes + transport + 16,
          t->checksum == CHECKSUM_PARTIAL ? psum : (u16)~sum);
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
                        const struct test_case *t)
{
 u32 len, linear, copied, i;
 struct sk_buff *skb;
 memset(f, 0, sizeof(*f));
 f->l2 = t->ether ? ETH_HLEN : 0;
 f->iplen = 40;
 f->transport = f->l2 + 40 + (t->fragment ? 8 : 0);
 len = f->transport + 20 + t->payload;
 f->initial = kmalloc(len, GFP_KERNEL);
 if (!f->initial) return -ENOMEM;
 fill_packet(f->initial, len, f->l2, t);
 /* All IPv6/Fragment headers are linear for the real CLAT parser;
  * the TCP header and payload cross a genuine owned nonlinear boundary. */
 linear = t->shape == LINEAR ? len : f->transport + 4;
 skb = alloc_skb(linear, GFP_KERNEL);
 if (!skb) return -ENOMEM;
 f->skb = f->original = skb;
 memcpy(skb_put(skb, linear), f->initial, linear);
 if (t->shape == PAGE_FRAG) {
  copied = linear;
  for (i = 0; copied < len; i++) {
   struct page *page;
   u32 count = min_t(u32, len - copied, PAGE_SIZE - 17);
   if (i >= MAX_SKB_FRAGS) return -EINVAL;
   page = alloc_page(GFP_KERNEL);
   if (!page) return -ENOMEM;
   memcpy((u8 *)page_address(page) + 17, f->initial + copied, count);
   skb_add_rx_frag(skb, i, page, 17, count, PAGE_SIZE);
   get_page(page); f->held_pages[f->held_nr++] = page;
   copied += count;
  }
 } else if (t->shape == FRAG_LIST) {
  struct sk_buff *child = alloc_skb(len - linear, GFP_KERNEL);
  if (!child) return -ENOMEM;
  memcpy(skb_put(child, len - linear), f->initial + linear, len - linear);
  skb_shinfo(skb)->frag_list = child;
  skb->len += child->len; skb->data_len += child->len;
  skb->truesize += child->truesize;
  f->held_child = skb_get(child);
 }
 dev->hard_header_len = f->l2;
 dev->type = t->ether ? ARPHRD_ETHER : ARPHRD_NONE;
 skb->dev = dev; skb->skb_iif = test_ifindex;
 skb->protocol = htons(ETH_P_IPV6);
 memset(skb->cb, 0, sizeof(skb->cb));
 skb_reset_mac_header(skb); skb_set_network_header(skb, f->l2);
 skb_set_transport_header(skb, f->transport); skb_reset_mac_len(skb);
 skb->ip_summed = t->checksum;
 if (t->checksum == CHECKSUM_COMPLETE)
  skb->csum = (__force __wsum)htons(byte_sum(f->initial + f->l2, len - f->l2));
 else if (t->checksum == CHECKSUM_PARTIAL) {
  skb->csum_start = skb->transport_header; skb->csum_offset = 16;
 } else if (t->checksum == CHECKSUM_UNNECESSARY) skb->csum_level = 2;
 bpf_compute_data_end(skb); capture_state(skb, &f->old);
 if (t->clone) {
  f->skb = skb_clone(skb, GFP_KERNEL);
  if (!f->skb) return -ENOMEM;
  if (!skb_cloned(f->skb) || skb_shared(f->skb)) return -EINVAL;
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


static void make_expected(const struct fixture *f, const struct test_case *t,
                          u8 *out, u32 length)
{
 u8 *ip = out + f->l2;
 if (f->l2) { memcpy(out, f->initial, f->l2); put_be16(out + 12, ETH_P_IP); }
 memset(ip, 0, 20);
 ip[0] = 0x45;
 ip[1] = ((f->initial[f->l2] & 15) << 4) | (f->initial[f->l2 + 1] >> 4);
 put_be16(ip + 2, length - f->l2);
 if (t->fragment) memcpy(ip + 4, f->initial + f->l2 + 46, 2);
 else put_be16(ip + 6, IP_DF);
 ip[8] = f->initial[f->l2 + 7]; ip[9] = IPPROTO_TCP;
 memcpy(ip + 12, f->initial + f->l2 + 20, 4);
 memcpy(ip + 16, f->initial + f->l2 + 36, 4);
 put_be16(ip + 10, ~byte_sum(ip, 20));
 memcpy(ip + 20, f->initial + f->transport, length - f->l2 - 20);
}

static int direct_chain(const struct helpers *h, struct fixture *f,
                        const struct test_case *t, const u8 *expected)
{
 u32 delta = 0, i, first = t->mutation == ORIGINAL || t->mutation == CAST_ONLY ? 0 : 20;
 u64 result;
 for (i = first; i < 40; i += 2) {
  u32 word = f->initial[f->l2 + i] | ((u32)f->initial[f->l2 + i + 1] << 8);
  delta += t->mutation == ORIGINAL || t->mutation == RANGE_ONLY ? ~word : (u16)~word;
 }
 result = call_helper(h->proto, f->skb, htons(ETH_P_IP), 0, 0);
 if ((int)result) return failure(t->name, "helper31", (int)result);
 result = call_helper(h->update, f->skb, delta, 0, 0);
 if ((t->checksum == CHECKSUM_COMPLETE && (u32)result != (__force u32)f->skb->csum) ||
     (t->checksum != CHECKSUM_COMPLETE && (int)result != -ENOTSUPP_TEST))
  return failure(t->name, "helper40-return", -EINVAL);
 if (t->fragment) {
  result = call_helper(h->adjust, f->skb, (u64)(s64)-8, 0, 0);
  if ((int)result) return failure(t->name, "helper50", (int)result);
 }
 memcpy(f->skb->data, expected, f->l2 + 20);
 return 0;
}

struct private_key { u32 iif; u8 prefix[16], local6[16]; };
struct private_value { u32 oif; __be32 local4; u64 packets, bytes; };

/* Called under RCU with preemption disabled. The caller owns this unpinned map
 * and promises no concurrent updates; checking each run detects setup drift. */
static bool private_map_ready(const struct bpf_prog *prog)
{
 struct private_key key = { .iif = test_ifindex,
  .prefix = { 0, 0x64, 0xff, 0x9b },
  .local6 = { 0, 0x64, 0xff, 0x9b, 0, 0, 0, 0, 0, 0, 0, 0, 192, 0, 2, 2 } };
 struct bpf_map *map = prog->aux->used_maps[0];
 struct private_value *value = map->ops->map_lookup_elem(map, &key);
 return value && READ_ONCE(value->oif) == 0 &&
        READ_ONCE(value->local4) == htonl(0xc0000202);
}

/* Compare relocated CALL immediates to existing exported helper addresses;
 * the verifier replaces IDs with offsets from exported __bpf_call_base.
 * A specialized lookup is accepted only for the exact reviewed private map. */
static int validate_program(const struct bpf_prog *prog, const char *name)
{
 static const int ids[] = { 1, 23, 31, 39, 40, 50 };
 unsigned int i, j;
 struct bpf_map *map;
 bool saw_proto = false, saw_update = false;
 if (!prog->aux || !prog->aux->ops || !prog->aux->ops->get_func_proto || !prog->bpf_func)
  return failure(name, "missing-program-ops", -EINVAL);
 if (prog->aux->used_map_cnt != 1 || !prog->aux->used_maps || !prog->aux->used_maps[0])
  return failure(name, "expected-one-private-map", -EINVAL);
 map = prog->aux->used_maps[0];
 if (map->map_type != BPF_MAP_TYPE_HASH || map->key_size != 36 || map->value_size != 24 ||
     map->max_entries != 16 || map->map_flags || !map->ops || !map->ops->map_lookup_elem)
  return failure(name, "private-map-geometry", -EINVAL);
 for (i = 0; i < prog->len; i++) {
  const struct bpf_insn *insn = &prog->insnsi[i];
  bool found = false;
  if (insn->code == (BPF_JMP | BPF_CALL | BPF_X))
   return failure(name, "tail-call-not-allowed", -EPERM);
  if (insn->code != (BPF_JMP | BPF_CALL)) continue;
  if (insn->src_reg) return failure(name, "pseudo-call-not-allowed", -EPERM);
  for (j = 0; j < ARRAY_SIZE(ids); j++) {
   const struct bpf_func_proto *fn = prog->aux->ops->get_func_proto(ids[j]);
   if (fn && insn->imm == (s32)((unsigned long)fn->func - (unsigned long)__bpf_call_base)) {
    found = true;
    if (ids[j] == 31) saw_proto = true;
    if (ids[j] == 40) saw_update = true;
    break;
   }
  }
  if (!found && insn->imm == (s32)((unsigned long)map->ops->map_lookup_elem -
                                   (unsigned long)__bpf_call_base)) found = true;
  if (!found) {
   pr_err(PREFIX "program=%s forbidden_call_index=%u imm=%d\n", name, i, insn->imm);
   return failure(name, "helper-outside-reviewed-set", -EPERM);
  }
 }
 if (!saw_proto || !saw_update) return failure(name, "missing-clat-helpers", -EINVAL);
 pr_info(PREFIX "PROGRAM name=%s instructions=%u jited=%u\n", name, prog->len, prog->jited);
 return 0;
}

static int run_case(const struct helpers *h, struct bpf_prog *prog,
                    struct net_device *dev, const struct test_case *t)
{
 struct fixture f;
 struct state now;
 struct bpf_skb_data_end *cb;
 u8 *expected = NULL, *actual = NULL;
 u32 length = 0, action = 0;
 u16 oracle, actual_sum;
 u8 want_checksum;
 int error;
 error = make_fixture(&f, dev, t);
 if (error) { failure(t->name, "fixture", error); goto out; }
 length = f.old.len - 20 - (t->fragment ? 8 : 0);
 expected = kmalloc(length, GFP_KERNEL); actual = kmalloc(f.old.len, GFP_KERNEL);
 if (!expected || !actual) { error = -ENOMEM; goto out; }
 make_expected(&f, t, expected, length);
 if (prog) {
  preempt_disable(); rcu_read_lock();
  if (private_map_ready(prog)) action = BPF_PROG_RUN(prog, f.skb);
  else action = ~0U;
  rcu_read_unlock(); preempt_enable();
  if (action != TC_ACT_PIPE) { error = failure(t->name, "actual-bpf-action", -EINVAL); goto out; }
 } else {
  error = direct_chain(h, &f, t, expected);
  if (error) goto out;
 }
 cb = (struct bpf_skb_data_end *)f.skb->cb;
 if (f.skb->len != length || skb_copy_bits(f.skb, 0, actual, length) ||
     memcmp(actual, expected, length) || cb->data_end != f.skb->data + skb_headlen(f.skb)) {
  error = failure(t->name, "translated-bytes-length-data-end", -EINVAL); goto out;
 }
 capture_state(f.skb, &now);
 want_checksum = t->fragment && t->checksum == CHECKSUM_UNNECESSARY ? CHECKSUM_NONE : t->checksum;
 if (now.mac != 0 || now.network != f.l2 || now.transport != f.l2 + 20 ||
     now.mac_len != f.l2 || now.protocol != htons(ETH_P_IP) ||
     now.checksum != want_checksum || now.gso_type || now.gso_size || now.gso_segs ||
     (t->checksum == CHECKSUM_UNNECESSARY && now.level != (t->fragment ? 0 : 2)) ||
     (t->clone && skb_cloned(f.skb)) || f.skb->mark || f.skb->dev != dev) {
  error = failure(t->name, "translated-metadata", -EINVAL); goto out;
 }
 if (t->checksum == CHECKSUM_PARTIAL &&
     (now.csum_start != f.l2 + 20 || now.csum_offset != 16)) {
  error = failure(t->name, "partial-checksum-offset", -EINVAL); goto out;
 }
 if (byte_sum(actual + f.l2, 20) != 0xffff ||
     !tcp_oracle(actual, length, f.l2, f.l2 + 20, false, t->checksum == CHECKSUM_PARTIAL)) {
  error = failure(t->name, "independent-ipv4-tcp-checksum", -EINVAL); goto out;
 }
 if (t->checksum == CHECKSUM_COMPLETE) {
  oracle = byte_sum(expected + f.l2, length - f.l2); actual_sum = skb_sum_value(f.skb);
  if (t->mutation != CORRECT) {
   static const u16 bad[] = { 0, 0xdb05, 0x7220, 0xee05 };
   if (oracle != 0x7b20 || actual_sum != bad[t->mutation] || sums_equal(actual_sum, oracle)) {
    error = failure(t->name, "mutation-not-detected-exactly", -EUCLEAN); goto out;
   }
   pr_info(PREFIX "MUTATION_REJECTED case=%s actual=%04x oracle=%04x\n", t->name, actual_sum, oracle);
  } else if (!sums_equal(actual_sum, oracle)) {
   pr_err(PREFIX "CHECKSUM case=%s actual=%04x oracle=%04x\n", t->name, actual_sum, oracle);
   error = failure(t->name, "independent-complete-checksum", -EUCLEAN); goto out;
  }
 }
 if (t->clone) {
  capture_state(f.original, &now);
  if (memcmp(&now, &f.old, sizeof(now)) || skb_copy_bits(f.original, 0, actual, f.old.len) ||
      memcmp(actual, f.initial, f.old.len)) {
   error = failure(t->name, "original-clone-mutated", -EINVAL); goto out;
  }
 }
 error = 0;
out:
 kfree(actual); kfree(expected);
 error = cleanup_fixture(&f, t->name, error);
 if (!error) {
  passed_tests++;
  if (prog) {
   observed_packets++; observed_bytes += length - f.l2;
   if (t->ether) { ether_packets++; ether_bytes += length - f.l2; }
   else { raw_packets++; raw_bytes += length - f.l2; }
  }
  pr_info(PREFIX "PASS case=%s actual_program=%u\n", t->name, !!prog);
 }
 return error;
}

static int __init lya_clat_checksum_init(void)
{
 struct bpf_prog *provider, *programs[2] = { NULL, NULL };
 struct net_device *dev = NULL;
 struct helpers h;
 unsigned int ether, fragment, parity, cs, seed, i, expected;
 int error = 0;
 char name[96];
 BUILD_BUG_ON(sizeof(struct private_key) != 36);
 BUILD_BUG_ON(sizeof(struct private_value) != 24);
 if (prog_fd < 0 || !test_ifindex) return failure("setup", "missing-prog-fd-or-ifindex", -EINVAL);
 provider = bpf_prog_get_type(prog_fd, BPF_PROG_TYPE_SCHED_CLS);
 if (IS_ERR(provider)) return PTR_ERR(provider);
 if (!provider->aux || !provider->aux->ops || !provider->aux->ops->get_func_proto) {
  error = -EINVAL; goto out;
 }
 h.proto = provider->aux->ops->get_func_proto(31);
 h.update = provider->aux->ops->get_func_proto(40);
 h.adjust = provider->aux->ops->get_func_proto(50);
 if (!h.proto || !h.update || !h.adjust || !h.proto->func || !h.update->func || !h.adjust->func) {
  error = failure("setup", "missing-helpers", -EOPNOTSUPP); goto out;
 }
 if (program_mode) {
  int fds[2] = { raw_fd, ether_fd };
  for (i = 0; i < 2; i++) {
   programs[i] = bpf_prog_get_type(fds[i], BPF_PROG_TYPE_SCHED_CLS);
   if (IS_ERR(programs[i])) { error = PTR_ERR(programs[i]); programs[i] = NULL; goto out; }
   error = validate_program(programs[i], i ? "ether" : "raw");
   if (error) goto out;
  }
 }
 if (program_mode && programs[0]->aux->used_maps[0] != programs[1]->aux->used_maps[0]) {
  error = failure("setup", "programs-must-share-private-map", -EINVAL); goto out;
 }
 dev = kzalloc(sizeof(*dev), GFP_KERNEL);
 if (!dev) { error = -ENOMEM; goto out; }
 dev->mtu = 1500; dev->ifindex = test_ifindex;
 for (ether = 0; ether < 2; ether++)
 for (fragment = 0; fragment < 2; fragment++) {
  if (program_mode && !allow_fragments && fragment) continue;
  for (parity = 0; parity < 2; parity++)
  for (cs = 0; cs < 4; cs++)
  for (seed = 0; seed < 2; seed++) {
   struct test_case t = { .name=name, .ether=ether, .fragment=fragment,
    .checksum=cs, .seed=seed, .payload=192+parity };
   snprintf(name, sizeof(name), "%s-frag%u-payload%u-csum%u-seed%u",
            ether ? "ether" : "raw", fragment, t.payload, cs, seed);
   error = run_case(&h, programs[ether], dev, &t);
   if (error) goto out;
  }
  for (i = 0; i < 3; i++) {
   struct test_case t = { .name=name, .ether=ether, .fragment=fragment,
    .payload=193, .seed=1, .checksum=CHECKSUM_COMPLETE };
   if (!fragment) {
    t.clone = i == 0; t.shape = i;
    if (i == 2) t.checksum = CHECKSUM_PARTIAL;
   } else {
    t.shape = i == 1 ? FRAG_LIST : PAGE_FRAG; t.clone = i != 2;
    if (i == 2) t.checksum = CHECKSUM_UNNECESSARY;
   }
   snprintf(name, sizeof(name), "%s-frag%u-shape%u-clone%u-csum%u",
            ether ? "ether" : "raw", fragment, t.shape, t.clone, t.checksum);
   error = run_case(&h, programs[ether], dev, &t);
   if (error) goto out;
  }
 }
 if (!program_mode)
 for (ether = 0; ether < 2; ether++)
 for (i = ORIGINAL; i <= CAST_ONLY; i++) {
  struct test_case t = { .name=name, .ether=ether, .fragment=true,
   .payload=193, .checksum=CHECKSUM_COMPLETE, .mutation=i };
  snprintf(name, sizeof(name), "mutation-%s-%u", ether ? "ether" : "raw", i);
  error = run_case(&h, NULL, dev, &t);
  if (error) goto out;
 }
 expected = !program_mode ? EXPECTED_HELPER_CASES : allow_fragments ?
            EXPECTED_PROGRAM_FRAGMENT_CASES : EXPECTED_PROGRAM_NOFRAGMENT_CASES;
 if (passed_tests != expected) error = failure("summary", "case-count", -EINVAL);
 pr_info(PREFIX "COMPLETE mode=%s passed_tests=%u expected=%u packets=%lu bytes=%lu no_network_operations=1\n",
         program_mode ? "program" : "helpers", passed_tests, expected, observed_packets, observed_bytes);
out:
 kfree(dev);
 for (i = 0; i < 2; i++) if (programs[i]) bpf_prog_put(programs[i]);
 bpf_prog_put(provider);
 return error;
}
static void __exit lya_clat_checksum_exit(void)
{
 pr_info(PREFIX "UNLOADED passed_tests=%u\n", passed_tests);
}
module_init(lya_clat_checksum_init);
module_exit(lya_clat_checksum_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("One-shot CLAT checksum helpers and actual BPF regression on private SKBs");
