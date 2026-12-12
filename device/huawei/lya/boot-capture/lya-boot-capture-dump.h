/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOOT_CAPTURE_DUMP_H
#define LYA_BOOT_CAPTURE_DUMP_H
#include <linux/init.h>
#include <linux/kernel.h>
#include "lya-boot-capture-layout.h"
#include "lya-boot-capture-tables.h"

/* Invoke after the regular early console is ready, only once virtual kernel
 * mappings and the ordinary C stack are valid. There are no MMIO accesses here.
 */
static void __init lya_boot_capture_dump(void)
{
    static const char * const names[LYA_BC_VALUES] = {
        "magic", "version", "stage", "CurrentEL", "SPSel", "DAIF",
        "MIDR", "MPIDR", "SCTLR", "TCR", "TTBR0", "TTBR1", "MAIR",
        "VBAR", "CPACR", "MDSCR", "MMFR0", "MMFR1", "MMFR2_reserved", "MMFR3_reserved",
        "SPSR", "ESR", "ELR", "FAR", "SP", "NZCV", "x0", "x1", "x2", "x3",
        "x18", "x19", "x20", "x21", "x22", "x23", "x24", "x25", "x26",
        "x27", "x28", "x29", "x30", "capture_PC", "MSR_address",
        "word_m8", "word_m4", "word_0", "word_p4", "word_p8"
    };
    unsigned int s, i;

    BUILD_BUG_ON(LYA_BC_EXTRA_OFFSET >= LYA_BC_TAIL_OFFSET);
    BUILD_BUG_ON(LYA_BC_SLOT_U64S * sizeof(u64) != LYA_BC_SLOT_BYTES);
    pr_notice("LYA_BC layout=%u slots=%u stride=%u\n",
              LYA_BC_VERSION, LYA_BC_SLOTS, LYA_BC_SLOT_BYTES);
    for (s = 0; s < LYA_BC_SLOTS; ++s) {
        const u64 *slot = lya_boot_capture_slots[s];
        const u64 *v = slot + LYA_BC_VALUE_BASE / sizeof(u64);

        if (slot[0] != LYA_BC_GUARD_BEFORE ||
            slot[LYA_BC_SLOT_U64S - 1] != LYA_BC_GUARD_AFTER) {
            pr_err("LYA_BC s=%u INVALID_GUARDS\n", s);
            continue;
        }
        if (!v[LYA_BC_I_MAGIC]) {
            pr_notice("LYA_BC s=%u NOT_VISITED\n", s);
            continue;
        }
        if (v[LYA_BC_I_MAGIC] != LYA_BC_MAGIC ||
            v[LYA_BC_I_VERSION] != LYA_BC_VERSION || v[LYA_BC_I_STAGE] != s) {
            pr_err("LYA_BC s=%u INVALID_HEADER\n", s);
            continue;
        }
        pr_notice("LYA_BC s=%u COMMITTED\n", s);
        for (i = LYA_BC_I_CURRENTEL; i + 1 < LYA_BC_VALUES; i += 2)
            pr_notice("LYA_BC s=%u %s=%016llx %s=%016llx\n", s,
                      names[i], (unsigned long long)v[i],
                      names[i + 1], (unsigned long long)v[i + 1]);
        if (i < LYA_BC_VALUES)
            pr_notice("LYA_BC s=%u %s=%016llx\n", s, names[i],
                      (unsigned long long)v[i]);
        if (s == LYA_BC_PRE_ENABLE || s == LYA_BC_PRE_KASLR)
            for (i = LYA_BCT_SCHEMA; i < LYA_BCT_PAYLOAD_END; i += 8)
                pr_notice("LYA_BC s=%u table_%u=%016llx\n", s, i,
                          (unsigned long long)slot[i / sizeof(u64)]);
    }
}
#endif
