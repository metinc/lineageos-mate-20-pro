/* SPDX-License-Identifier: GPL-2.0-only */
/* Only for pinned 4K, 39/48-bit LYA diagnostic images below 0x10000000.
 * For these three fixed ranges an empty four-level tree needs at most five
 * new tables (three for logo, two for the shared DSS 2 MiB window). A
 * three-level 39-bit tree needs at most four new tables. Eight
 * pages are reserved, checked BEFORE allocation. Existing kernel mappings
 * are disjoint, use the same root and can only reduce that allocation count.
 */
#define LYA_DIAG_IDMAP_MAGIC 0x4c59414dUL
static bool __init lya_add_diag_idmap(pgd_t *root, phys_addr_t *next,
                                     phys_addr_t end)
{
    static const u64 ranges[][2] __initconst = {
        {0x36500000, 0x3a400000}, /* firmware-reserved logo RAM */
        {0xe8650000, 0xe8651000}, /* display RDMA registers */
        {0xe867d000, 0xe867e000}, /* display refresh registers */
    };
    unsigned int i;

    if (*next > end || end - *next < 8 * PAGE_SIZE)
        return false;
    for (i = 0; i < 3; ++i)
        map_range(next, ranges[i][0], ranges[i][1], ranges[i][0],
                  __pgprot(PROT_DEVICE_nGnRnE), IDMAP_ROOT_LEVEL,
                  (pte_t *)root, false, 0);
    return true;
}
