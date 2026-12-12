/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOOT_CAPTURE_LAYOUT_H
#define LYA_BOOT_CAPTURE_LAYOUT_H

/* Raw arrays avoid compiler/RANDSTRUCT-dependent C structure layout. */
#define LYA_BC_VERSION 1
#define LYA_BC_MAGIC 0x4c594143
#define LYA_BC_GUARD_BEFORE 0x426f6f7443617074
#define LYA_BC_GUARD_AFTER 0x456e644361707475
#define LYA_BC_SLOT_BYTES 2048
#define LYA_BC_SLOT_U64S 256
#define LYA_BC_SLOTS 7
#define LYA_BC_VALUES 50
#define LYA_BC_VALUE_BASE 8
#define LYA_BC_OFFSET(index) (LYA_BC_VALUE_BASE + (index) * 8)
#define LYA_BC_EXTRA_OFFSET LYA_BC_OFFSET(LYA_BC_VALUES)
#define LYA_BC_TAIL_OFFSET (LYA_BC_SLOT_BYTES - 8)

#define LYA_BC_ENTRY 0
#define LYA_BC_POST_EL 1
#define LYA_BC_PRE_ENABLE 2
#define LYA_BC_FIRST_VIRTUAL 3
#define LYA_BC_PRE_KASLR 4
#define LYA_BC_FINAL_VIRTUAL 5
#define LYA_BC_REJECTED 6

#define LYA_BC_I_MAGIC 0
#define LYA_BC_I_VERSION 1
#define LYA_BC_I_STAGE 2
#define LYA_BC_I_CURRENTEL 3
#define LYA_BC_I_SPSEL 4
#define LYA_BC_I_DAIF 5
#define LYA_BC_I_MIDR 6
#define LYA_BC_I_MPIDR 7
#define LYA_BC_I_SCTLR 8
#define LYA_BC_I_TCR 9
#define LYA_BC_I_TTBR0 10
#define LYA_BC_I_TTBR1 11
#define LYA_BC_I_MAIR 12
#define LYA_BC_I_VBAR 13
#define LYA_BC_I_CPACR 14
#define LYA_BC_I_MDSCR 15
#define LYA_BC_I_MMFR0 16
#define LYA_BC_I_MMFR1 17
/* Reserved; version 1 intentionally performs no MMFR2/3 register reads. */
#define LYA_BC_I_MMFR2 18
#define LYA_BC_I_MMFR3 19
#define LYA_BC_I_SPSR 20
#define LYA_BC_I_ESR 21
#define LYA_BC_I_ELR 22
#define LYA_BC_I_FAR 23
#define LYA_BC_I_SP 24
#define LYA_BC_I_NZCV 25
#define LYA_BC_I_X0 26
#define LYA_BC_I_X1 27
#define LYA_BC_I_X2 28
#define LYA_BC_I_X3 29
#define LYA_BC_I_X18 30
#define LYA_BC_I_X19 31
#define LYA_BC_I_X20 32
#define LYA_BC_I_X21 33
#define LYA_BC_I_X22 34
#define LYA_BC_I_X23 35
#define LYA_BC_I_X24 36
#define LYA_BC_I_X25 37
#define LYA_BC_I_X26 38
#define LYA_BC_I_X27 39
#define LYA_BC_I_X28 40
#define LYA_BC_I_X29 41
#define LYA_BC_I_X30 42
#define LYA_BC_I_CAPTURE_PC 43
#define LYA_BC_I_MSR_ADDRESS 44
#define LYA_BC_I_WORD_M8 45
#define LYA_BC_I_WORD_M4 46
#define LYA_BC_I_WORD_0 47
#define LYA_BC_I_WORD_P4 48
#define LYA_BC_I_WORD_P8 49

#ifndef __ASSEMBLY__
#include <linux/types.h>
extern u64 lya_boot_capture_slots[LYA_BC_SLOTS][LYA_BC_SLOT_U64S];
#endif
#endif
