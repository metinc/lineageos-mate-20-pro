/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOOT_CAPTURE_TABLES_H
#define LYA_BOOT_CAPTURE_TABLES_H
#include "lya-boot-capture-layout.h"

/* Optional extension: include BEFORE lya-boot-capture-asm.h. Define
 * LYA_BC_TABLES_ACK for ACK; otherwise use Huawei 4.9's x23 displacement.
 * All offsets are relative to the unchanged 2-KiB slot base. Descriptor
 * pairs are indexed by architectural level, including an unused L0 in
 * 39-bit captures. Decode attributes and output addresses off-device.
 */
#define LYA_BC_HAVE_EXTRA_CAPTURE 1
#define LYA_BCT_VERSION 1
#define LYA_BCT_SCHEMA 408
#define LYA_BCT_IMAGE_LO 416
#define LYA_BCT_IMAGE_HI 424
#define LYA_BCT_COUNT 432
#define LYA_BCT_GLOBAL_STATUS 440
#define LYA_BCT_MSR_CHAIN 448
#define LYA_BCT_HIGH_CHAIN 544
#define LYA_BCT_VBAR_CHAIN 640
#define LYA_BCT_CHAIN_BYTES 96
#define LYA_BCT_PAYLOAD_END 736
#define LYA_BCT_VA 0
#define LYA_BCT_TTBR 8
#define LYA_BCT_STATUS 16
#define LYA_BCT_ROOT_PA 24
#define LYA_BCT_PA(level) (32 + (level) * 16)
#define LYA_BCT_DESC(level) (40 + (level) * 16)

/* Status: low byte = code; bits[11:8] = last/terminal level (15 if none);
 * bits[19:16] = starting level. Global status uses only the low byte.
 * Zero is NOT_RUN. A failed/invalid chain retains every word already read.
 */
#define LYA_BCT_READY 1
#define LYA_BCT_BLOCK 2
#define LYA_BCT_PAGE 3
#define LYA_BCT_INVALID 4
#define LYA_BCT_BAD_TYPE 5
#define LYA_BCT_BAD_ALIGNMENT 6
#define LYA_BCT_OUT_OF_SPAN 7
#define LYA_BCT_UNSUPPORTED_TCR 8
#define LYA_BCT_NONCANONICAL 9
#define LYA_BCT_WALK_DISABLED 10
#define LYA_BCT_UNSUPPORTED_DESC 11
#define LYA_BCT_BAD_CONTEXT 12
#define LYA_BCT_BAD_IMAGE_SPAN 13

/* Kernel head.S already includes asm/memory.h. Standalone assembly fixtures
 * may override this numeric constant without importing kernel headers.
 */
#ifndef LYA_BC_TABLES_LINKED_IMAGE_BASE
#ifdef LYA_BC_TABLES_ACK
#define LYA_BC_TABLES_LINKED_IMAGE_BASE KIMAGE_VADDR
#else
#define LYA_BC_TABLES_LINKED_IMAGE_BASE (KIMAGE_VADDR + TEXT_OFFSET)
#endif
#endif

#ifdef __ASSEMBLY__
/* x9 is immutable; x10/x11 are the only scratch registers. No instruction
 * changes NZCV, SP or a control register, and there is no BL/indirect call.
 */
.macro _lya_bct_status base, code, level=15
    ldr x10, [x9, #(\base + LYA_BCT_STATUS)]
    bic x10, x10, #0xffff
    add x10, x10, #((\level * 256) + \code)
    str x10, [x9, #(\base + LYA_BCT_STATUS)]
.endm

/* Input x10 = whole table page. All bounds are measured runtime physical
 * addresses below 2^48. Thus bit 63 of subtraction detects underflow without
 * changing NZCV. Validate the WHOLE page before deriving an indexed address.
 */
.macro _lya_bct_level base, level, done
    and x11, x10, #0xfff
    cbnz x11, .Llya_bct_align\@
    ldr x11, [x9, #LYA_BCT_IMAGE_LO]
    sub x11, x10, x11
    tbnz x11, #63, .Llya_bct_bounds\@
    ldr x11, [x9, #LYA_BCT_IMAGE_HI]
    sub x11, x11, x10
    sub x11, x11, #4096
    tbnz x11, #63, .Llya_bct_bounds\@
    ldr x11, [x9, #(\base + LYA_BCT_VA)]
    lsr x11, x11, #(39 - 9 * \level)
    and x11, x11, #511
    add x10, x10, x11, lsl #3
    ldr x11, [x10]
    /* STR rather than STP: extension offsets can exceed STP's range. */
    str x10, [x9, #(\base + LYA_BCT_PA(\level))]
    str x11, [x9, #(\base + LYA_BCT_DESC(\level))]
    tbz x11, #0, .Llya_bct_invalid\@
    .if \level == 3
        tbz x11, #1, .Llya_bct_type\@
        _lya_bct_status \base, LYA_BCT_PAGE, \level
        b \done
    .else
        .if \level == 0
            tbz x11, #1, .Llya_bct_type\@
        .else
            tbz x11, #1, .Llya_bct_block\@
        .endif
        /* This decoder deliberately excludes 52-bit/LPA2 table addresses
         * and reserved lower table-address bits. Never silently truncate.
         */
        tbnz x11, #48, .Llya_bct_desc\@
        tbnz x11, #49, .Llya_bct_desc\@
        and x10, x11, #0xffc
        cbnz x10, .Llya_bct_desc\@
        and x10, x11, #0x0000fffffffff000
        b .Llya_bct_next\@
    .endif
.Llya_bct_align\@:
    _lya_bct_status \base, LYA_BCT_BAD_ALIGNMENT, \level
    b \done
.Llya_bct_bounds\@:
    _lya_bct_status \base, LYA_BCT_OUT_OF_SPAN, \level
    b \done
.Llya_bct_invalid\@:
    _lya_bct_status \base, LYA_BCT_INVALID, \level
    b \done
.Llya_bct_type\@:
    _lya_bct_status \base, LYA_BCT_BAD_TYPE, \level
    b \done
.Llya_bct_desc\@:
    _lya_bct_status \base, LYA_BCT_UNSUPPORTED_DESC, \level
    b \done
.Llya_bct_block\@:
    _lya_bct_status \base, LYA_BCT_BLOCK, \level
    b \done
.Llya_bct_next\@:
.endm

/* The chain's VA is already saved. Select the canonical half explicitly;
 * VBAR invokes one of the same two paths without ever dereferencing VBAR.
 */
.macro _lya_bct_walk base, high
    .if \high
        ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_TTBR1)]
    .else
        ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_TTBR0)]
    .endif
    str x10, [x9, #(\base + LYA_BCT_TTBR)]
    and x11, x10, #0xffe
    cbnz x11, .Llya_bct_root_align\@
    and x10, x10, #0x0000fffffffff000
    str x10, [x9, #(\base + LYA_BCT_ROOT_PA)]
    ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_TCR)]
    tbnz x10, #59, .Llya_bct_geometry\@ /* DS/LPA2 not supported */
    ubfx x11, x10, #32, #3
    sub x11, x11, #6
    tbz x11, #63, .Llya_bct_geometry\@ /* IPS > 48 bits */
    .if \high
        tbnz x10, #23, .Llya_bct_disabled\@
        ubfx x11, x10, #30, #2
        sub x11, x11, #2
        cbnz x11, .Llya_bct_geometry\@
        ubfx x11, x10, #16, #6
    .else
        tbnz x10, #7, .Llya_bct_disabled\@
        ubfx x11, x10, #14, #2
        cbnz x11, .Llya_bct_geometry\@
        and x11, x10, #63
    .endif
    sub x11, x11, #16
    cbz x11, .Llya_bct_48\@
    sub x11, x11, #9
    cbnz x11, .Llya_bct_geometry\@
    /* 39 bits: architectural level 1 is the root. */
    mov x10, #0x10000
    str x10, [x9, #(\base + LYA_BCT_STATUS)]
    ldr x11, [x9, #(\base + LYA_BCT_VA)]
    .if \high
        asr x11, x11, #39
        add x11, x11, #1
    .else
        lsr x11, x11, #39
    .endif
    cbnz x11, .Llya_bct_canonical\@
    ldr x10, [x9, #(\base + LYA_BCT_ROOT_PA)]
    b .Llya_bct_l1\@
.Llya_bct_48\@:
    ldr x11, [x9, #(\base + LYA_BCT_VA)]
    .if \high
        asr x11, x11, #48
        add x11, x11, #1
    .else
        lsr x11, x11, #48
    .endif
    cbnz x11, .Llya_bct_canonical\@
    ldr x10, [x9, #(\base + LYA_BCT_ROOT_PA)]
    _lya_bct_level \base, 0, .Llya_bct_done\@
.Llya_bct_l1\@:
    _lya_bct_level \base, 1, .Llya_bct_done\@
    _lya_bct_level \base, 2, .Llya_bct_done\@
    _lya_bct_level \base, 3, .Llya_bct_done\@
    b .Llya_bct_done\@
.Llya_bct_root_align\@:
    _lya_bct_status \base, LYA_BCT_BAD_ALIGNMENT
    b .Llya_bct_done\@
.Llya_bct_geometry\@:
    _lya_bct_status \base, LYA_BCT_UNSUPPORTED_TCR
    b .Llya_bct_done\@
.Llya_bct_disabled\@:
    _lya_bct_status \base, LYA_BCT_WALK_DISABLED
    b .Llya_bct_done\@
.Llya_bct_canonical\@:
    _lya_bct_status \base, LYA_BCT_NONCANONICAL
.Llya_bct_done\@:
.endm

.macro lya_bc_extra_capture slot, stage
    /* No extension writes, instruction reads or table reads in other slots. */
    .if (\slot == LYA_BC_PRE_ENABLE) || (\slot == LYA_BC_PRE_KASLR)
        mov x10, #LYA_BCT_VERSION
        str x10, [x9, #LYA_BCT_SCHEMA]
        adrp x10, _text
        add x10, x10, :lo12:_text
        str x10, [x9, #LYA_BCT_IMAGE_LO]
        adrp x11, _end
        add x11, x11, :lo12:_end
        str x11, [x9, #LYA_BCT_IMAGE_HI]
        mov x10, #3
        str x10, [x9, #LYA_BCT_COUNT]
        ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_CURRENTEL)]
        sub x10, x10, #4
        cbnz x10, .Llya_bct_context\@
        ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_SCTLR)]
        tbnz x10, #0, .Llya_bct_context\@
        tbnz x10, #2, .Llya_bct_context\@
        ldr x10, [x9, #LYA_BCT_IMAGE_LO]
        lsr x11, x10, #48
        cbnz x11, .Llya_bct_span\@
        ldr x11, [x9, #LYA_BCT_IMAGE_HI]
        sub x10, x11, x10
        cbz x10, .Llya_bct_span\@
        tbnz x10, #63, .Llya_bct_span\@
        lsr x11, x11, #48
        cbnz x11, .Llya_bct_span\@
        mov x10, #LYA_BCT_READY
        str x10, [x9, #LYA_BCT_GLOBAL_STATUS]

        ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_MSR_ADDRESS)]
        str x10, [x9, #(LYA_BCT_MSR_CHAIN + LYA_BCT_VA)]
        _lya_bct_walk LYA_BCT_MSR_CHAIN, 0

        /* Build the linked VA from a position-independent symbol offset and
         * a numeric image-base constant. An absolute symbol literal would
         * itself be relocated by 4.9's first KASLR pass, double-counting a
         * physical misalignment at the second pre-enable hook.
         */
        adrp x10, __primary_switched
        add x10, x10, :lo12:__primary_switched
        ldr x11, [x9, #LYA_BCT_IMAGE_LO]
        sub x10, x10, x11
        ldr x11, =LYA_BC_TABLES_LINKED_IMAGE_BASE
        add x10, x10, x11
#ifdef LYA_BC_TABLES_ACK
        ldr x11, [x9, #LYA_BCT_IMAGE_LO]
        and x11, x11, #0x1fffff
#else
        ldr x11, [x9, #LYA_BC_OFFSET(LYA_BC_I_X23)]
#endif
        add x10, x10, x11
        str x10, [x9, #(LYA_BCT_HIGH_CHAIN + LYA_BCT_VA)]
        _lya_bct_walk LYA_BCT_HIGH_CHAIN, 1

        ldr x10, [x9, #LYA_BC_OFFSET(LYA_BC_I_VBAR)]
        str x10, [x9, #(LYA_BCT_VBAR_CHAIN + LYA_BCT_VA)]
        tbnz x10, #63, .Llya_bct_vbar_high\@
        _lya_bct_walk LYA_BCT_VBAR_CHAIN, 0
        b .Llya_bct_extra_done\@
.Llya_bct_vbar_high\@:
        _lya_bct_walk LYA_BCT_VBAR_CHAIN, 1
        b .Llya_bct_extra_done\@
.Llya_bct_context\@:
        mov x10, #LYA_BCT_BAD_CONTEXT
        str x10, [x9, #LYA_BCT_GLOBAL_STATUS]
        b .Llya_bct_extra_done\@
.Llya_bct_span\@:
        mov x10, #LYA_BCT_BAD_IMAGE_SPAN
        str x10, [x9, #LYA_BCT_GLOBAL_STATUS]
.Llya_bct_extra_done\@:
    .endif
.endm
#endif /* __ASSEMBLY__ */
#endif /* LYA_BOOT_CAPTURE_TABLES_H */
