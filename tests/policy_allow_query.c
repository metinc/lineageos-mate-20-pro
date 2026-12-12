/* Read-only allow-vector query using Android's own libsepol policydb.
 * Expands source/target attributes. This is not an AVC decision: constraints,
 * permissive types, xperms and transitions are outside this narrow query.
 */
#include <stdio.h>
#include <stdlib.h>
#include <sepol/policydb/policydb.h>
#include <sepol/policydb/util.h>

int main(int argc, char **argv)
{
    if (argc != 5) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f) return 2;
    policydb_t p;
    struct policy_file pf;
    policy_file_init(&pf);
    pf.type = PF_USE_STDIO;
    pf.fp = f;
    if (policydb_init(&p) || policydb_read(&p, &pf, 0)) return 2;
    fclose(f);
    /* Refuse to misrepresent policies requiring conditional evaluation. */
    if (p.p_bools.nprim || p.te_cond_avtab.nel) return 2;
    type_datum_t *s = hashtab_search(p.p_types.table, argv[2]);
    type_datum_t *t = hashtab_search(p.p_types.table, argv[3]);
    class_datum_t *c = hashtab_search(p.p_classes.table, argv[4]);
    if (!s || !t || !c || s->flavor != TYPE_TYPE || t->flavor != TYPE_TYPE) return 2;
    uint32_t allowed = 0;
    for (uint32_t i = 0; i < p.te_avtab.nslot; ++i) {
        for (avtab_ptr_t n = p.te_avtab.htable[i]; n; n = n->next) {
            if (!(n->key.specified & AVTAB_ALLOWED) || n->key.target_class != c->s.value)
                continue;
            if (ebitmap_get_bit(&p.type_attr_map[s->s.value-1], n->key.source_type-1) &&
                ebitmap_get_bit(&p.type_attr_map[t->s.value-1], n->key.target_type-1))
                allowed |= n->datum.data;
        }
    }
    printf("%s\n", sepol_av_to_string(&p, c->s.value, allowed));
    policydb_destroy(&p);
    return 0;
}
