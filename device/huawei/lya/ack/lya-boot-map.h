/* SPDX-License-Identifier: GPL-2.0-only */
/* Provisional TTBR1 experiment for pinned 4K, 39/48-bit non-KASLR LYA builds.
 * Six adjacent segments in one 1-GiB window need at most: one root, two
 * shared upper tables, and two boundary PTE tables per segment = 15 pages.
 * The 39-bit tree needs one fewer upper table. Interior 2-MiB ranges use
 * blocks. Reserve/check the same conservative 16 pages before mapping.
 */
#define LYA_BOOT_MAP_PAGES 16
#define LYA_BOOT_MAP_SEGMENTS 6
asmlinkage phys_addr_t __init lya_create_boot_kernel_map(void);
struct lya_boot_segment {
    u64 start, end;
    pgprot_t prot;
};

static phys_addr_t __init lya_build_boot_map(pgd_t *root, phys_addr_t limit,
                                           const struct lya_boot_segment *s)
{
    phys_addr_t base = (phys_addr_t)root, next = base + PAGE_SIZE;
    u64 first = s[0].start, last = s[LYA_BOOT_MAP_SEGMENTS - 1].end;
    u64 va = (KIMAGE_VADDR + (first % MIN_KIMG_ALIGN)) & ~PAGE_OFFSET;
    volatile u64 *words = (volatile u64 *)root;
    unsigned int i;

    if ((base & (PAGE_SIZE - 1)) || base > limit ||
        limit - base < LYA_BOOT_MAP_PAGES * PAGE_SIZE ||
        first != 0x80000 || last <= first || last - first > 0x4000000 ||
        (va >> 30) != ((va + last - first - 1) >> 30))
        return 0;
    for (i = 0; i < LYA_BOOT_MAP_SEGMENTS; ++i) {
        if ((s[i].start | s[i].end) & (PAGE_SIZE - 1) ||
            s[i].start > s[i].end ||
            (i && s[i].start != s[i - 1].end))
            return 0;
    }
    /* MMU is off: volatile stores forbid conversion to DC-ZVA memset. */
    for (i = 0; i < LYA_BOOT_MAP_PAGES * PAGE_SIZE / sizeof(u64); ++i)
        words[i] = 0;
    for (i = 0; i < LYA_BOOT_MAP_SEGMENTS; ++i)
        map_range(&next, va + s[i].start - first, va + s[i].end - first,
                  s[i].start, s[i].prot, 4 - CONFIG_PGTABLE_LEVELS,
                  (pte_t *)root, false, 0);
    return next <= limit ? next : 0;
}
