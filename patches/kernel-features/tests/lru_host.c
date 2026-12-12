#include "lru_host_shim.h"
#include "lru_list_under_test.h"
#include "lru_list_under_test.c"
#include "lru_map_under_test.c"

static atomic_uint checks;
#define CHECK(x) do { atomic_fetch_add(&checks,1); assert(x); } while(0)
static union bpf_attr attributes(u32 capacity,u32 key,u32 value)
{
    union bpf_attr a={.map_type=BPF_MAP_TYPE_LRU_HASH,.max_entries=capacity,
        .key_size=key,.value_size=value}; return a;
}
static struct bpf_map *create(u32 capacity,u32 key,u32 value)
{
    union bpf_attr a=attributes(capacity,key,value);
    struct bpf_map *m=htab_lru_map_alloc(&a); CHECK(!IS_ERR(m));m->ops=&htab_lru_ops;
    struct bpf_htab *h=container_of(m,struct bpf_htab,map);
    for(u32 i=0;i<h->n_buckets;i++)h->buckets[i].lock.bucket=true;
    CHECK(live_bytes<=(size_t)m->pages*PAGE_SIZE);return m;
}
static void destroy(struct bpf_map *m)
{
    unsigned before=grace_periods;
    htab_lru_map_free(m);CHECK(grace_periods==before+1);
    CHECK(!live_bytes&&!live_allocations&&!lock_depth);
}
static void validate_pool(struct bpf_map *m)
{
    struct bpf_htab *h=container_of(m,struct bpf_htab,map);
    unsigned char *seen=calloc(m->max_entries,1);CHECK(seen);
    unsigned count=0;
    for(u32 i=0;i<h->n_buckets;i++) {
        struct hlist_nulls_node *n;struct htab_elem *e;
        hlist_nulls_for_each_entry_rcu(e,n,&h->buckets[i].head,hash_node) {
            size_t off=(char *)e-(char *)h->elems;
            CHECK(off%h->elem_size==0&&off/h->elem_size<m->max_entries);
            CHECK(!seen[off/h->elem_size]++);CHECK((e->hash&(h->n_buckets-1))==i);
            CHECK(*n->pprev==n);CHECK(++count<=m->max_entries);
        }
        CHECK(get_nulls_value(n)==i);
    }
    memset(seen,0,m->max_entries);count=0;
    struct bpf_lru_list *l=&h->lru.common_lru.lru_list;
    for(unsigned i=0;i<NR_BPF_LRU_LIST_T;i++) {
        struct bpf_lru_node *n;unsigned local_count=0;
        list_for_each_entry(n,&l->lists[i],list) {
            struct htab_elem *e=container_of(n,struct htab_elem,lru_node);
            size_t off=(char *)e-(char *)h->elems;
            CHECK(off%h->elem_size==0&&off/h->elem_size<m->max_entries);
            CHECK(!seen[off/h->elem_size]++);CHECK(n->type==i);
            CHECK(++count<=m->max_entries);local_count++;
        }
        if(i<NR_BPF_LRU_LIST_COUNT)CHECK(l->counts[i]==local_count);
    }
    for(unsigned cpu=0;cpu<active_cpus;cpu++) {
        struct bpf_lru_locallist *local=per_cpu_ptr(h->lru.common_lru.local_list,cpu);
        for(unsigned i=0;i<NR_BPF_LRU_LOCAL_LIST_T;i++) {
            struct bpf_lru_node *n;
            list_for_each_entry(n,&local->lists[i],list) {
                struct htab_elem *e=container_of(n,struct htab_elem,lru_node);
                size_t off=(char *)e-(char *)h->elems;
                CHECK(off%h->elem_size==0&&off/h->elem_size<m->max_entries);
                CHECK(!seen[off/h->elem_size]++);CHECK(n->type==i+BPF_LOCAL_LIST_T_OFFSET);
                CHECK(++count<=m->max_entries);
            }
        }
    }
    CHECK(count==m->max_entries);free(seen);
}
static void validation(void)
{
    union bpf_attr a=attributes(100,4,4),b;
    administrator=false;CHECK(PTR_ERR(htab_lru_map_alloc(&a))==-EPERM);administrator=true;
    b=a;b.key_size=0;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-EINVAL);
    b=a;b.key_size=513;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-E2BIG);
    b=a;b.value_size=0;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-EINVAL);
    b=a;b.value_size=UINT32_MAX;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-E2BIG);
    b=a;b.max_entries=0;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-EINVAL);
    b=a;b.max_entries=UINT32_MAX;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-E2BIG);
    b=a;b.max_entries=1U<<31;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-E2BIG);
    b=a;b.map_flags=BPF_F_NO_PREALLOC;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-ENOTSUPP);
    b=a;b.map_flags=2;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-EINVAL); /* NO_COMMON_LRU absent */
    b=a;b.map_flags=BPF_F_RDONLY|BPF_F_WRONLY;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-EINVAL);
    b=a;b.map_flags=0x80000000;CHECK(PTR_ERR(htab_lru_map_alloc(&b))==-EINVAL);
    memlock_error=-EPERM;CHECK(PTR_ERR(htab_lru_map_alloc(&a))==-EPERM);memlock_error=0;
    for(int i=0;i<4;i++) {
        fail_after=i;CHECK(PTR_ERR(htab_lru_map_alloc(&a))==-ENOMEM);
        CHECK(!live_allocations&&!live_bytes);
    }
    fail_after=-1;
    for(unsigned f=BPF_F_RDONLY;f<=BPF_F_WRONLY;f<<=1) {
        b=a;b.map_flags=f;struct bpf_map *m=htab_lru_map_alloc(&b);
        CHECK(!IS_ERR(m));destroy(m);
    }
}
static void eviction_and_lookup(void)
{
    struct bpf_map *m=create(2,4,4);u32 one=1,two=2,three=3,v=1234,next;
    CHECK(htab_map_get_next_key(m,NULL,&next)==-ENOENT);
    CHECK(htab_lru_map_update_elem(m,&one,&v,BPF_NOEXIST)==0);
    CHECK(htab_lru_map_update_elem(m,&one,&v,BPF_NOEXIST)==-EEXIST);
    CHECK(htab_lru_map_update_elem(m,&one,&v,4)==-EINVAL);
    CHECK(htab_lru_map_update_elem(m,&two,&v,BPF_EXIST)==-ENOENT);
    CHECK(htab_lru_map_update_elem(m,&two,&v,BPF_NOEXIST)==0);
    struct htab_elem *e=__htab_map_lookup_elem(m,&one);CHECK(e);
    CHECK(e->lru_node.ref==0);CHECK(*(u32 *)htab_lru_map_lookup_elem_sys(m,&one)==v);
    CHECK(e->lru_node.ref==0);CHECK(*(u32 *)htab_lru_map_lookup_elem(m,&one)==v);
    CHECK(e->lru_node.ref==1);
    CHECK(htab_lru_map_update_elem(m,&three,&v,BPF_NOEXIST)==0);
    CHECK(htab_lru_map_lookup_elem_sys(m,&one));CHECK(!htab_lru_map_lookup_elem_sys(m,&two));
    CHECK(htab_lru_map_lookup_elem_sys(m,&three));
    CHECK(htab_map_get_next_key(m,NULL,&next)==0);u32 first=next;
    CHECK(htab_map_get_next_key(m,&first,&next)==0);CHECK(next!=first);
    first=next;CHECK(htab_map_get_next_key(m,&first,&next)==-ENOENT);
    CHECK(htab_map_get_next_key(m,&two,&next)==0);
    CHECK(htab_lru_map_delete_elem(m,&one)==0);CHECK(htab_lru_map_delete_elem(m,&one)==-ENOENT);
    CHECK(htab_lru_map_delete_elem(m,&three)==0);validate_pool(m);destroy(m);

    /* Stable Linux may evict the target itself before checking BPF_EXIST.
     * Keep this edge case visible; do not silently claim stronger semantics. */
    m=create(1,4,4);CHECK(htab_lru_map_update_elem(m,&one,&v,BPF_ANY)==0);
    CHECK(htab_lru_map_update_elem(m,&one,&v,BPF_EXIST)==-ENOENT);
    CHECK(!htab_lru_map_lookup_elem_sys(m,&one));validate_pool(m);destroy(m);
    puts("Observed pinned upstream capacity-one BPF_EXIST eviction limitation");
}
static void sequential_stress(void)
{
    unsigned capacities[]={1,2,7,100,129,512};
    for(unsigned c=0;c<sizeof(capacities)/sizeof(capacities[0]);c++) {
        /* Android uses 4/4 and 12/8 byte key/value cache layouts. Include odd widths. */
        unsigned widths[][2]={{4,4},{12,8},{3,7},{512,257}};
        for(unsigned w=0;w<4;w++) {
            struct bpf_map *m=create(capacities[c],widths[w][0],widths[w][1]);
            u8 key[512]={0},value[512],got[512];u32 rng=71;
            for(unsigned i=0;i<3000;i++) {
                rng=rng*1664525+1013904223;current_cpu=(rng>>17)%active_cpus;
                u32 k=(rng>>8)%1024;memset(key,0,sizeof(key));memcpy(key,&k,3);
                memset(value,k&255,m->value_size);
                if(i%7==0) {
                    int ret=htab_lru_map_delete_elem(m,key);CHECK(ret==0||ret==-ENOENT);
                } else {
                    CHECK(htab_lru_map_update_elem(m,key,value,BPF_ANY)==0);
                    void *p=htab_lru_map_lookup_elem_sys(m,key);CHECK(p);
                    memcpy(got,p,m->value_size);CHECK(!memcmp(got,value,m->value_size));
                }
                if(i%127==0)validate_pool(m);
            }
            validate_pool(m);destroy(m);
        }
    }
    current_cpu=0;
}
struct worker {struct bpf_map *map;unsigned cpu;};
static void *concurrent_worker(void *arg)
{
    struct worker *w=arg;current_cpu=w->cpu;
    for(unsigned i=0;i<12000;i++) {
        u32 key=(i*33+current_cpu)%1000,value=i;
        int ret;
        if(i%5==0) {
            ret=htab_lru_map_delete_elem(w->map,&key);CHECK(ret==0||ret==-ENOENT);
        } else {
            ret=htab_lru_map_update_elem(w->map,&key,&value,BPF_ANY);
            CHECK(ret==0||ret==-ENOMEM);
        }
    }
    CHECK(!lock_depth&&!bucket_depth);return NULL;
}
static void parallel_writers(void)
{
    struct bpf_map *m=create(100,4,4);pthread_t threads[8];struct worker workers[8];
    for(unsigned i=0;i<active_cpus;i++) {
        workers[i]=(struct worker){m,i};CHECK(!pthread_create(&threads[i],NULL,concurrent_worker,&workers[i]));
    }
    for(unsigned i=0;i<active_cpus;i++)CHECK(!pthread_join(threads[i],NULL));
    validate_pool(m);destroy(m);
}
int main(void)
{
    CHECK(BPF_MAP_TYPE_HASH==1&&BPF_MAP_TYPE_LRU_HASH==9&&BPF_MAP_TYPE_LPM_TRIE==11);
    CHECK(register_lru_hash_map()==0);CHECK(registered->type==9&&registered->ops==&htab_lru_ops);
    for(unsigned cpus=1;cpus<=8;cpus*=8) {
        active_cpus=cpus;current_cpu=0;validation();eviction_and_lookup();sequential_stress();parallel_writers();
        printf("PASS %u CPUs: validation, four allocation failures, ref-bit isolation, eviction, iteration, 72000 mixed operations, %u parallel writes/deletes, pool and lock invariants\n",cpus,cpus*12000);
    }
    printf("%u assertions passed\n",(unsigned)checks);return 0;
}
