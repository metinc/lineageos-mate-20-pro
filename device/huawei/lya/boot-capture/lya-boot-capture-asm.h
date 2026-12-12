/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOOT_CAPTURE_ASM_H
#define LYA_BOOT_CAPTURE_ASM_H
#include "lya-boot-capture-layout.h"

/* Caller contract: x9-x11 are dead at each hook. All other GPRs, SP and
 * NZCV are preserved. No stack, BL, control-register write or allocation.
 * After MMU enable this must only execute at the virtual kernel hook:
 * old 4.9 does not identity-map this initialized capture storage.
 */
.macro _lya_bc_get reg, index
    mrs x10, \reg
    str x10, [x9, #LYA_BC_OFFSET(\index)]
.endm

/* x9 is the slot base. The slot is known empty. */
.macro _lya_bc_fill stage, target, site, slot
    mov x10, #LYA_BC_VERSION
    str x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_VERSION)]
    mov x10, #\stage
    str x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_STAGE)]
    _lya_bc_get CurrentEL, LYA_BC_I_CURRENTEL
    _lya_bc_get SPSel, LYA_BC_I_SPSEL
    _lya_bc_get DAIF, LYA_BC_I_DAIF
    _lya_bc_get MIDR_EL1, LYA_BC_I_MIDR
    _lya_bc_get MPIDR_EL1, LYA_BC_I_MPIDR
    _lya_bc_get SCTLR_EL1, LYA_BC_I_SCTLR
    _lya_bc_get TCR_EL1, LYA_BC_I_TCR
    _lya_bc_get TTBR0_EL1, LYA_BC_I_TTBR0
    _lya_bc_get TTBR1_EL1, LYA_BC_I_TTBR1
    _lya_bc_get MAIR_EL1, LYA_BC_I_MAIR
    _lya_bc_get VBAR_EL1, LYA_BC_I_VBAR
    _lya_bc_get CPACR_EL1, LYA_BC_I_CPACR
    _lya_bc_get MDSCR_EL1, LYA_BC_I_MDSCR
    _lya_bc_get ID_AA64MMFR0_EL1, LYA_BC_I_MMFR0
    _lya_bc_get ID_AA64MMFR1_EL1, LYA_BC_I_MMFR1
    /* Reserved for a future explicitly enabled capture. Do not broaden the
     * Huawei control kernel's sysreg access surface to optional MMFR2/3.
     */
    _lya_bc_get SPSR_EL1, LYA_BC_I_SPSR
    _lya_bc_get ESR_EL1, LYA_BC_I_ESR
    _lya_bc_get ELR_EL1, LYA_BC_I_ELR
    _lya_bc_get FAR_EL1, LYA_BC_I_FAR
    mov x10, sp
    str x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_SP)]
    _lya_bc_get NZCV, LYA_BC_I_NZCV
    stp x0, x1, [x9, #LYA_BC_OFFSET(LYA_BC_I_X0)]
    stp x2, x3, [x9, #LYA_BC_OFFSET(LYA_BC_I_X2)]
    stp x18, x19, [x9, #LYA_BC_OFFSET(LYA_BC_I_X18)]
    stp x20, x21, [x9, #LYA_BC_OFFSET(LYA_BC_I_X20)]
    stp x22, x23, [x9, #LYA_BC_OFFSET(LYA_BC_I_X22)]
    stp x24, x25, [x9, #LYA_BC_OFFSET(LYA_BC_I_X24)]
    stp x26, x27, [x9, #LYA_BC_OFFSET(LYA_BC_I_X26)]
    stp x28, x29, [x9, #LYA_BC_OFFSET(LYA_BC_I_X28)]
    str x30, [x9, #LYA_BC_OFFSET(LYA_BC_I_X30)]
    adr x10, \site\()_begin
    str x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_CAPTURE_PC)]
    adrp x10, \target
    add x10, x10, :lo12:\target
    str x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_MSR_ADDRESS)]
    ldr w11, [x10, #-8]
    str x11, [x9, #LYA_BC_OFFSET(LYA_BC_I_WORD_M8)]
    ldr w11, [x10, #-4]
    str x11, [x9, #LYA_BC_OFFSET(LYA_BC_I_WORD_M4)]
    ldr w11, [x10]
    str x11, [x9, #LYA_BC_OFFSET(LYA_BC_I_WORD_0)]
    ldr w11, [x10, #4]
    str x11, [x9, #LYA_BC_OFFSET(LYA_BC_I_WORD_P4)]
    ldr w11, [x10, #8]
    str x11, [x9, #LYA_BC_OFFSET(LYA_BC_I_WORD_P8)]
#ifdef LYA_BC_HAVE_EXTRA_CAPTURE
    /* Optional bounded integration helper must keep x9 and the same GPR/flags
     * contract. Extra payload begins at LYA_BC_EXTRA_OFFSET (408 bytes).
     */
    lya_bc_extra_capture \slot, \stage
#endif
    /* A nonzero magic denotes a fully written record, never an in-progress one. */
    dmb sy
    movz x10, #(LYA_BC_MAGIC & 0xffff)
    movk x10, #((LYA_BC_MAGIC >> 16) & 0xffff), lsl #16
    str x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_MAGIC)]
.endm

/* Commit records written uncached to the PoC, following boot_args' existing
 * write/DMB/invalidate contract. A whole private 2-KiB slot is isolated from
 * other records and data. 16-byte steps cover even the minimum D-cache line;
 * repeated invalidations within a larger line are harmless. Do not discard
 * cached writes if this entry unexpectedly arrived with SCTLR.C set.
 */
.macro _lya_bc_mmuoff_finish
    mrs x10, SCTLR_EL1
    tbnz x10, #2, .Llya_bc_finish_done\@
    dmb sy
    mov x10, #(LYA_BC_SLOT_BYTES / 16)
.Llya_bc_inval\@:
    dc ivac, x9
    add x9, x9, #16
    sub x10, x10, #1
    cbnz x10, .Llya_bc_inval\@
    dsb sy
.Llya_bc_finish_done\@:
.endm

/* The first virtual pass can return to KASLR code that turns M/C off without
 * cleaning this new storage. Commit cached records to PoC while their high VA
 * is still valid, so the later uncached reads cannot see the initial zeros.
 */
.macro _lya_bc_mmuon_finish
    mrs x10, SCTLR_EL1
    tbz x10, #2, .Llya_bc_clean_done\@
    dmb sy
    mov x10, #(LYA_BC_SLOT_BYTES / 16)
.Llya_bc_clean\@:
    dc cvac, x9
    add x9, x9, #16
    sub x10, x10, #1
    cbnz x10, .Llya_bc_clean\@
    dsb sy
.Llya_bc_clean_done\@:
.endm

.macro lya_bc_snapshot slot, stage, target, site, mmuoff=1
    .if (\slot < 0) || (\slot >= LYA_BC_SLOTS)
        .error "LYA boot capture slot out of range"
    .endif
    .global \site\()_begin
\site\()_begin:
    adrp x9, lya_boot_capture_slots + (\slot * LYA_BC_SLOT_BYTES)
    add x9, x9, :lo12:lya_boot_capture_slots + (\slot * LYA_BC_SLOT_BYTES)
    ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_MAGIC)]
    cbnz x10, .Llya_bc_snapshot_done\@
    _lya_bc_fill \stage, \target, \site, \slot
    .if \mmuoff
        _lya_bc_mmuoff_finish
    .endif
.Llya_bc_snapshot_done\@:
    .global \site\()_end
\site\()_end:
.endm

/* The old kernel can visit __primary_switched twice for KASLR. Keep both
 * passes, and never overwrite either if an unexpected third visit occurs.
 */
.macro lya_bc_virtual target, site
    .global \site\()_begin
\site\()_begin:
    adrp x9, lya_boot_capture_slots + (LYA_BC_FIRST_VIRTUAL * LYA_BC_SLOT_BYTES)
    add x9, x9, :lo12:lya_boot_capture_slots + (LYA_BC_FIRST_VIRTUAL * LYA_BC_SLOT_BYTES)
    ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_MAGIC)]
    cbnz x10, .Llya_bc_final_virtual\@
    _lya_bc_fill LYA_BC_FIRST_VIRTUAL, \target, \site, LYA_BC_FIRST_VIRTUAL
    _lya_bc_mmuon_finish
    b .Llya_bc_virtual_done\@
.Llya_bc_final_virtual\@:
    adrp x9, lya_boot_capture_slots + (LYA_BC_FINAL_VIRTUAL * LYA_BC_SLOT_BYTES)
    add x9, x9, :lo12:lya_boot_capture_slots + (LYA_BC_FINAL_VIRTUAL * LYA_BC_SLOT_BYTES)
    ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_MAGIC)]
    cbnz x10, .Llya_bc_virtual_done\@
    _lya_bc_fill LYA_BC_FINAL_VIRTUAL, \target, \site, LYA_BC_FINAL_VIRTUAL
    _lya_bc_mmuon_finish
.Llya_bc_virtual_done\@:
    .global \site\()_end
\site\()_end:
.endm

/* Use permanent .mmuoff.data.write on Huawei4.9 and .data on ACK.
 * Shared CPU-resume hooks require records outside BSS AND freed init memory.
 */
.macro lya_bc_storage section
    .pushsection \section, "aw", %progbits
    .balign LYA_BC_SLOT_BYTES
    .global lya_boot_capture_slots
lya_boot_capture_slots:
    .rept LYA_BC_SLOTS
        .quad LYA_BC_GUARD_BEFORE
        .zero LYA_BC_VALUES * 8
        .zero LYA_BC_SLOT_BYTES - 16 - LYA_BC_VALUES * 8
        .quad LYA_BC_GUARD_AFTER
    .endr
    .global lya_boot_capture_slots_end
lya_boot_capture_slots_end:
    .popsection
.endm
#endif
