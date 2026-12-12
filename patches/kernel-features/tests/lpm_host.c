#include "lpm_host_shim.h"
#include "lpm_under_test.c"

struct key { u32 prefixlen; u8 data[256]; };
static unsigned checks;
#define CHECK(x) do { checks++; assert(x); } while (0)
static struct key key4(unsigned bits, u8 a, u8 b, u8 c, u8 d)
{
    struct key k = { .prefixlen = bits, .data = {a, b, c, d} };
    return k;
}
static union bpf_attr attributes(unsigned bytes, unsigned capacity)
{
    union bpf_attr a = {.map_type = 11, .key_size = 4 + bytes,
        .value_size = 4, .max_entries = capacity, .map_flags = BPF_F_NO_PREALLOC};
    return a;
}
static struct bpf_map *create(unsigned bytes, unsigned capacity)
{
    union bpf_attr a = attributes(bytes, capacity);
    struct bpf_map *m = trie_alloc(&a);
    CHECK(!IS_ERR(m)); return m;
}
static void destroy(struct bpf_map *m)
{
    unsigned before = grace_periods;
    trie_free(m);
    CHECK(grace_periods == before + 1);
    drain_rcu(); CHECK(live_allocations == 0 && live_bytes == 0 && !lock_depth);
}
static int put(struct bpf_map *m, struct key k, u32 value, u64 flags)
{ return trie_update_elem(m, &k, &value, flags); }
static void lookup(struct bpf_map *m, struct key k, int expected)
{
    void *p = trie_lookup_elem(m, &k);
    if (expected < 0) { CHECK(p == NULL); return; }
    u32 value = 0; CHECK(p != NULL); memcpy(&value, p, sizeof(value));
    CHECK(value == (u32)expected);
}
static void validation(void)
{
    union bpf_attr a = attributes(4, 10), b;
    administrator = false; CHECK(PTR_ERR(trie_alloc(&a)) == -EPERM); administrator = true;
    b = a; b.max_entries = 0; CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.key_size = 4; CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.key_size = 261; CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.value_size = 0; CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.value_size = UINT32_MAX; CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.map_flags = 0; CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.map_flags |= 0x80000000U; CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.map_flags |= BPF_F_RDONLY | BPF_F_WRONLY;
    CHECK(PTR_ERR(trie_alloc(&b)) == -EINVAL);
    b = a; b.max_entries = UINT32_MAX; CHECK(PTR_ERR(trie_alloc(&b)) == -E2BIG);
    memlock_error = -EPERM; CHECK(PTR_ERR(trie_alloc(&a)) == -EPERM); memlock_error = 0;
    fail_after = 0; CHECK(PTR_ERR(trie_alloc(&a)) == -ENOMEM); fail_after = -1;
    CHECK(live_allocations == 0);
    for (unsigned flag = BPF_F_RDONLY; flag <= BPF_F_WRONLY; flag <<= 1) {
        b = a; b.map_flags |= flag; struct bpf_map *m = trie_alloc(&b);
        CHECK(!IS_ERR(m)); destroy(m);
    }
}
static void prefixes_and_iteration(void)
{
    struct bpf_map *m = create(4, 8);
    struct key parent = key4(16,192,168,0,0), a = key4(24,192,168,0,0);
    struct key b = key4(24,192,168,1,0), c = key4(24,192,168,128,0), next;
    CHECK(trie_get_next_key(m, NULL, &next) == -ENOENT);
    CHECK(put(m,parent,1,BPF_ANY) == 0); CHECK(put(m,a,2,BPF_ANY) == 0);
    CHECK(put(m,b,3,BPF_ANY) == 0); CHECK(put(m,c,4,BPF_ANY) == 0);
    lookup(m,key4(32,192,168,0,3),2); lookup(m,key4(32,192,168,1,3),3);
    lookup(m,key4(32,192,168,128,3),4); lookup(m,key4(32,192,168,30,3),1);
    lookup(m,key4(32,10,1,2,3),-1); lookup(m,key4(33,192,168,0,3),-1);
    CHECK(put(m,key4(33,0,0,0,0),1,BPF_ANY) == -EINVAL);
    struct key invalid = key4(UINT32_MAX,0,0,0,0);
    CHECK(trie_delete_elem(m,&invalid) == -EINVAL);
    struct key order[] = {a,b,c,parent};
    CHECK(trie_get_next_key(m,NULL,&next) == 0);
    for (unsigned i = 0; i < 4; i++) {
        CHECK(next.prefixlen == order[i].prefixlen && !memcmp(next.data,order[i].data,4));
        struct key current = next;
        CHECK(trie_get_next_key(m,&current,&next) == (i == 3 ? -ENOENT : 0));
    }
    CHECK(trie_get_next_key(m,&invalid,&next) == 0);
    CHECK(next.prefixlen == a.prefixlen && !memcmp(next.data,a.data,4));
    struct key missing = key4(23,192,168,0,0);
    CHECK(trie_get_next_key(m,&missing,&next) == 0);
    CHECK(next.prefixlen == a.prefixlen && !memcmp(next.data,a.data,4));
    CHECK(trie_delete_elem(m,&parent) == 0);
    lookup(m,key4(32,192,168,30,3),-1); lookup(m,key4(32,192,168,1,3),3);
    CHECK(trie_delete_elem(m,&parent) == -ENOENT);
    CHECK(put(m,parent,5,BPF_EXIST) == -ENOENT);
    CHECK(put(m,parent,5,BPF_NOEXIST) == 0);
    lookup(m,key4(32,192,168,30,3),5);
    for (unsigned i = 0; i < 4; i++) CHECK(trie_delete_elem(m,&order[i]) == 0);
    CHECK(trie_get_next_key(m,NULL,&next) == -ENOENT);
    destroy(m);
}
static void capacity_and_failures(void)
{
    struct bpf_map *m = create(4, 2);
    struct key a = key4(32,10,0,0,1), b = key4(32,192,0,0,1);
    struct key c = key4(32,172,0,0,1), next;
    fail_after = 0; CHECK(put(m,a,1,BPF_ANY) == -ENOMEM); fail_after = -1;
    CHECK(put(m,a,1,BPF_ANY) == 0);
    unsigned before = live_allocations;
    fail_after = 1; CHECK(put(m,b,2,BPF_ANY) == -ENOMEM); fail_after = -1;
    CHECK(live_allocations == before);
    CHECK(container_of(m,struct lpm_trie,map)->n_entries == 1);
    lookup(m,a,1); lookup(m,b,-1);
    CHECK(put(m,b,2,BPF_ANY) == 0);
    void *old = trie_lookup_elem(m,&a);
    CHECK(put(m,a,7,BPF_EXIST) == 0); /* full-map replacement regression */
    u32 old_value; memcpy(&old_value,old,4); CHECK(old_value == 1); /* deferred free */
    lookup(m,a,7);
    CHECK(put(m,a,8,BPF_ANY) == 0); lookup(m,a,8);
    CHECK(put(m,a,9,BPF_NOEXIST) == -EEXIST);
    CHECK(put(m,c,3,BPF_ANY) == -ENOSPC);
    CHECK(put(m,c,3,BPF_EXIST) == -ENOENT);
    CHECK(put(m,c,3,UINT64_MAX) == -EINVAL);
    fail_after = 0; CHECK(trie_get_next_key(m,&a,&next) == -ENOMEM); fail_after = -1;
    CHECK(container_of(m,struct lpm_trie,map)->n_entries == 2);
    destroy(m);
}
static u32 rng = 0x9849b0f;
static u32 random32(void) { rng ^= rng<<13; rng ^= rng>>17; rng ^= rng<<5; return rng; }
static bool prefix_match(const struct key *a, const struct key *b, unsigned bits)
{
    for (unsigned bit = 0; bit < bits; bit++)
        if (((a->data[bit/8] ^ b->data[bit/8]) & (0x80U >> (bit%8))) != 0) return false;
    return true;
}
static void randomized(unsigned bytes)
{
    struct bpf_map *m = create(bytes, 32);
    struct { bool used; struct key key; u32 value; } model[32] = {0};
    struct key pool[64] = {0};
    for (unsigned i = 0; i < 64; i++) {
        pool[i].prefixlen = random32() % (bytes*8+1);
        for (unsigned j = 0; j < bytes; j++) pool[i].data[j] = random32();
    }
    for (unsigned step = 0; step < 2000; step++) {
        struct key k = pool[random32()%64]; unsigned count = 0; int found = -1, empty = -1;
        for (int i = 0; i < 32; i++) {
            if (!model[i].used) { empty = i; continue; } count++;
            if (model[i].key.prefixlen == k.prefixlen && prefix_match(&model[i].key,&k,k.prefixlen)) found = i;
        }
        unsigned op = random32()%3;
        if (op == 0) {
            u32 value = random32()%100000; unsigned flags = random32()%3;
            int expected = found >= 0 ? (flags == BPF_NOEXIST ? -EEXIST : 0) :
                (flags == BPF_EXIST ? -ENOENT : (count == 32 ? -ENOSPC : 0));
            CHECK(put(m,k,value,flags) == expected);
            if (!expected) { int slot = found >= 0 ? found : empty;
                model[slot].used = true; model[slot].key = k; model[slot].value = value; }
        } else if (op == 1) {
            CHECK(trie_delete_elem(m,&k) == (found >= 0 ? 0 : -ENOENT));
            if (found >= 0) model[found].used = false;
        } else {
            k.prefixlen = bytes*8; int best = -1, value = -1;
            for (int i = 0; i < 32; i++) if (model[i].used &&
                (int)model[i].key.prefixlen > best && prefix_match(&model[i].key,&k,model[i].key.prefixlen)) {
                best = model[i].key.prefixlen; value = model[i].value;
            }
            lookup(m,k,value);
        }
        if (step%64 == 0) drain_rcu();
    }
    destroy(m);
}
static void maximum_depth(void)
{
    struct bpf_map *m = create(256, 2049); struct key k = {0}, next;
    for (unsigned bit = 0; bit <= 2048; bit++) { k.prefixlen = bit; CHECK(put(m,k,bit,BPF_ANY) == 0); }
    CHECK(trie_get_next_key(m,NULL,&next) == 0 && next.prefixlen == 2048);
    for (int bit = 2048; bit >= 0; bit--) {
        k = next;
        CHECK(trie_get_next_key(m,&k,&next) == (bit ? 0 : -ENOENT));
        if (bit) CHECK(next.prefixlen == (unsigned)(bit-1));
    }
    lookup(m,k,0); destroy(m);
}
static void android_bool_map(void)
{
    /* Both selected Android netd LPM maps use 28-byte keys, 1-byte values. */
    union bpf_attr a = attributes(24,1000); a.value_size = 1;
    struct bpf_map *m = trie_alloc(&a); CHECK(!IS_ERR(m));
    struct key k = {.prefixlen = 192}, next; u8 allowed = 1, blocked = 0;
    k.data[0] = 7; k.data[4] = 0xfd; k.data[23] = 9;
    CHECK(trie_update_elem(m,&k,&allowed,BPF_NOEXIST) == 0);
    u8 *p = trie_lookup_elem(m,&k); CHECK(p && *p == 1);
    CHECK(trie_update_elem(m,&k,&blocked,BPF_EXIST) == 0);
    p = trie_lookup_elem(m,&k); CHECK(p && *p == 0);
    CHECK(trie_get_next_key(m,NULL,&next) == 0);
    CHECK(next.prefixlen == 192 && !memcmp(next.data,k.data,24));
    CHECK(trie_delete_elem(m,&k) == 0); CHECK(trie_lookup_elem(m,&k) == NULL);
    destroy(m);
}
static void retained_value_charge(void)
{
    /* Deleting a branching entry keeps the full value allocation as an IM
     * node. Fill the freed entry slot again, then measure persistent bytes.
     * Drain RCU first: transient retired allocations are outside this bound.
     */
    union bpf_attr a = attributes(4,3); a.value_size = 8192;
    struct bpf_map *m = trie_alloc(&a); CHECK(!IS_ERR(m));
    static u8 value[8192];
    struct key root = key4(0,0,0,0,0), left = key4(1,0,0,0,0);
    struct key right = key4(1,128,0,0,0), extra = key4(2,0,0,0,0);
    CHECK(trie_update_elem(m,&root,value,BPF_NOEXIST) == 0);
    CHECK(trie_update_elem(m,&left,value,BPF_NOEXIST) == 0);
    CHECK(trie_update_elem(m,&right,value,BPF_NOEXIST) == 0);
    CHECK(trie_delete_elem(m,&root) == 0);
    CHECK(trie_update_elem(m,&extra,value,BPF_NOEXIST) == 0);
    drain_rcu();
    CHECK(container_of(m,struct lpm_trie,map)->n_entries == 3);
    CHECK(live_allocations == 5); /* map plus four full-sized nodes */
    CHECK(live_bytes <= (size_t)m->pages * PAGE_SIZE);
    destroy(m);
}
int main(void)
{
    CHECK(BPF_MAP_TYPE_CGROUP_ARRAY == 8 && BPF_MAP_TYPE_LPM_TRIE == 11);
    CHECK(register_trie_map() == 0 && registered == &trie_type);
    CHECK(registered->type == 11 && registered->ops == &trie_map_ops);
    validation(); prefixes_and_iteration(); capacity_and_failures();
    unsigned widths[] = {1,2,3,4,5,8,16,24,256};
    for (unsigned i = 0; i < sizeof(widths)/sizeof(widths[0]); i++) randomized(widths[i]);
    maximum_depth(); android_bool_map(); retained_value_charge();
    printf("%u assertions; 18000 model operations; 2049-node depth; faults and deferred frees passed\n",checks);
}
