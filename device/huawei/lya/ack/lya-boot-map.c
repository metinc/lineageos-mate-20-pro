// SPDX-License-Identifier: GPL-2.0-only
#include <linux/types.h>
#include <asm/memory.h>
#include <asm/pgalloc.h>
#include <asm/pgtable.h>
#include "pi.h"
#include "lya-boot-map.h"

#if PAGE_SHIFT != 12 || (VA_BITS != 39 && VA_BITS != 48) || defined(CONFIG_RANDOMIZE_BASE)
#error "LYA provisional kernel map requires 4K, 39/48-bit VA and no KASLR"
#endif

/* Initialized data survives early_map_kernel's BSS/page-table clearing.
 * Keep reserved_pg_dir and the regular init/swapper tables untouched.
 */
u64 lya_boot_pg_dir[LYA_BOOT_MAP_PAGES * PAGE_SIZE / sizeof(u64)]
    __initdata __aligned(PAGE_SIZE) = { 0 };

asmlinkage phys_addr_t __init lya_create_boot_kernel_map(void)
{
    const struct lya_boot_segment segments[LYA_BOOT_MAP_SEGMENTS] = {
        { (u64)_text, (u64)_stext, PAGE_KERNEL },
        { (u64)_stext, (u64)_etext, PAGE_KERNEL_ROX },
        { (u64)__start_rodata, (u64)__inittext_begin, PAGE_KERNEL },
        { (u64)__inittext_begin, (u64)__inittext_end, PAGE_KERNEL_ROX },
        { (u64)__initdata_begin, (u64)__initdata_end, PAGE_KERNEL },
        { (u64)_data, (u64)_end, PAGE_KERNEL },
    };
    phys_addr_t end = (phys_addr_t)lya_boot_pg_dir + sizeof(lya_boot_pg_dir);

    if (!lya_build_boot_map((pgd_t *)lya_boot_pg_dir, end, segments))
        return 0;
    /* Caller invalidates the whole separate allocation before using it. */
    return end;
}
