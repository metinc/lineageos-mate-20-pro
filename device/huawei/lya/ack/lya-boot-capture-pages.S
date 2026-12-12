/* SPDX-License-Identifier: GPL-2.0-only */
/* Read-only, terminal LCD presentation of the shared boot-capture records.
 * Call only in EL1 with MMU and D-cache off, after the rejection/firmware
 * snapshot. No SCTLR write, exception-return, device reset or capture mutation.
 * The existing lya_diag_pair/value and lya_entry_text/font are dependencies;
 * they too must have permanent lifetime when integrating this permanent code.
 *
 * lya_boot_capture_render_page(w0=0..6) returns that index on success, -22 for
 * an invalid index, or -1 for an unsuitable context/display configuration.
 * x18-x30, SP and NZCV are preserved (x30 is the ordinary return address).
 * There is no timer wait. Only the diagnostic viewport is cleared: pixels
 * x96..1247,y96..3087, including the16-pixel gaps between glyph rows.
 * lya_boot_capture_page_ready: completed frame, w0=index, global index valid.
 * lya_boot_capture_pages: terminal carousel, seven pages, three-second dwell.
 */
#include "lya-boot-capture-layout.h"
#include "lya-boot-capture-tables.h"

.equ LYA_CAPTURE_PAGES, 7
.section .text,"ax"
.balign 4

/* x19=row, x21=NUL-terminated ASCII; existing renderer overwrites all48 cells. */
.Lbc_text:
    stp x29, x30, [sp, #-16]!
    mov w4, w19
    mov x16, x21
    mrs x18, nzcv
    adr x17, .Lbc_text_return
    b lya_entry_text
.Lbc_text_return:
    ldp x29, x30, [sp], #16
    ret

.macro bc_string label
    adrp x21, \label
    add x21, x21, :lo12:\label
.endm

/* Internal helper; exported name identifies the opaque-viewport feature.
 * Returns x0=1 after clearing,0 on a failed display gate. Caller has already
 * checked EL1 and SCTLR.M/C=0. Only x0,x5-x13 and NZCV are scratch; no stack.
 * Match lya_entry_draw's exact DSS format/stride/window/base whitelist before
 * any store. The complete1440x3120,5760-byte-stride buffer must lie in reserved
 * logo RAM. Only1152 pixels per row for2992 rows are then written to black;
 * left/right/top/bottom margins retain their original bytes.
 */
.global lya_boot_capture_clear_viewport
.type lya_boot_capture_clear_viewport, %function
lya_boot_capture_clear_viewport:
    mov x9, #0xe8650000
    ldr w10, [x9, #0x1c]
    cmp w10, #0x28
    b.ne .Lbc_clear_rejected
    ldr w10, [x9, #0x64]
    cmp w10, #360
    b.ne .Lbc_clear_rejected
    ldr w10, [x9]
    cbnz w10, .Lbc_clear_rejected
    ldr w10, [x9, #4]
    cbnz w10, .Lbc_clear_rejected
    ldr w10, [x9, #8]
    cmp w10, #359
    b.ne .Lbc_clear_rejected
    ldr w10, [x9, #12]
    cmp w10, #3119
    b.ne .Lbc_clear_rejected
    ldr w10, [x9, #0xd4]
    mov w11, #0xf001
    cmp w10, w11
    b.ne .Lbc_clear_rejected
    ldr w10, [x9, #0xd8]
    cbnz w10, .Lbc_clear_rejected
    ldr w5, [x9, #0x60]
    tst x5, #15
    b.ne .Lbc_clear_rejected
    mov x10, #0x36500000
    cmp x5, x10
    b.lo .Lbc_clear_rejected
    movz x10, #0x3800
    movk x10, #0x112, lsl #16
    add x10, x5, x10
    mov x11, #0x3a400000
    cmp x10, x11
    b.hi .Lbc_clear_rejected

    mov x6, #96
    mov x7, #5760
    madd x5, x6, x7, x5
    add x5, x5, #384
    mov x10, #0xff000000ff000000
    mov x11, #2992
.Lbc_clear_scanline:
    mov x12, x5
    mov x13, #288 /* Four32-bit pixels per pair-store;1152 pixels total. */
.Lbc_clear_pixels:
    stp x10, x10, [x12], #16
    subs x13, x13, #1
    b.ne .Lbc_clear_pixels
    add x5, x5, x7
    subs x11, x11, #1
    b.ne .Lbc_clear_scanline

    /* Same display update sequence as lya_entry_draw, after bounded writes. */
    dsb sy
    movz x9, #0xd000
    movk x9, #0xe867, lsl #16
    ldr w10, [x9, #0x48]
    orr w10, w10, #1
    str w10, [x9, #0x48]
    dsb sy
    ldr w10, [x9, #0x24]
    orr w10, w10, #1
    str w10, [x9, #0x24]
    dsb sy
    mov x0, #1
    ret
.Lbc_clear_rejected:
    mov x0, #0
    ret
.size lya_boot_capture_clear_viewport, .-lya_boot_capture_clear_viewport

/* x0=slot number -> x0=status(0empty/1valid/2invalid), x1=fixed slot address.
 * A valid header/guards is required before any payload value is displayed.
 */
.Lbc_validate:
    adrp x1, lya_boot_capture_slots
    add x1, x1, :lo12:lya_boot_capture_slots
    add x1, x1, x0, lsl #11
    ldr x9, [x1]
    ldr x10, =LYA_BC_GUARD_BEFORE
    cmp x9, x10
    b.ne .Lbc_invalid
    ldr x9, [x1, #LYA_BC_TAIL_OFFSET]
    ldr x10, =LYA_BC_GUARD_AFTER
    cmp x9, x10
    b.ne .Lbc_invalid
    ldr x9, [x1, #LYA_BC_OFFSET(LYA_BC_I_MAGIC)]
    cbz x9, .Lbc_empty
    movz x10, #(LYA_BC_MAGIC & 0xffff)
    movk x10, #((LYA_BC_MAGIC >> 16) & 0xffff), lsl #16
    cmp x9, x10
    b.ne .Lbc_invalid
    ldr x9, [x1, #LYA_BC_OFFSET(LYA_BC_I_VERSION)]
    cmp x9, #LYA_BC_VERSION
    b.ne .Lbc_invalid
    ldr x9, [x1, #LYA_BC_OFFSET(LYA_BC_I_STAGE)]
    cmp x9, x0
    b.ne .Lbc_invalid
    mov x0, #1
    ret
.Lbc_empty:
    mov x0, #0
    ret
.Lbc_invalid:
    mov x0, #2
    ret

.global lya_boot_capture_render_page
.type lya_boot_capture_render_page, %function
lya_boot_capture_render_page:
    stp x29, x30, [sp, #-112]!
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    mrs x9, nzcv
    stp x18, x9, [sp, #96]
    mov w27, w0
    cmp w27, #LYA_CAPTURE_PAGES
    b.hs .Lbc_bad_index
    mrs x9, CurrentEL
    cmp x9, #4
    b.ne .Lbc_bad_context
    mrs x9, sctlr_el1
    tbnz x9, #0, .Lbc_bad_context
    tbnz x9, #2, .Lbc_bad_context

    /* Also remove old bootloader glyphs from gaps between our text rows. */
    bl lya_boot_capture_clear_viewport
    cbz x0, .Lbc_bad_context
    mov x19, #0
    bc_string .Lbc_titles
    add x21, x21, x27, lsl #6
    bl .Lbc_text
    mov x19, #1
    bc_string .Lbc_legend
    bl .Lbc_text
    cmp x27, #6
    b.eq .Lbc_table_page

    /* Two pages per pair:0/1 entry>postEL,2/3 initialMSR>postEL,
     *4/5 pre-enable>rejected. Slot5 is ACK's POST_INITIAL_SCTLR alias;
     * it is not a second virtual pass in this ACK diagnostic build.
     */
    lsr x9, x27, #1
    mov x0, #0
    mov x10, #5
    cmp x9, #1
    csel x0, x10, x0, eq
    mov x10, #2
    cmp x9, #2
    csel x0, x10, x0, eq
    bl .Lbc_validate
    mov x25, x0
    mov x22, x1
    mov x0, #1
    mov x10, #6
    cmp x27, #4
    csel x0, x10, x0, hs
    bl .Lbc_validate
    mov x26, x0
    mov x23, x1
    mov x20, x25
    mov x24, x26
    mov x19, #2
    bc_string .Lbc_snapshot_status
    bl lya_diag_pair
    mov x19, #3
    cmp x25, #1
    b.ne .Lbc_left_missing
    cmp x26, #1
    b.ne .Lbc_left_only
    bc_string .Lbc_both
    b .Lbc_mode_ready
.Lbc_left_only:
    bc_string .Lbc_only_left
    b .Lbc_mode_ready
.Lbc_left_missing:
    cmp x26, #1
    b.ne .Lbc_no_snapshots
    bc_string .Lbc_only_right
.Lbc_mode_ready:
    bl .Lbc_text
    mov x28, #0
    tbz x27, #0, .Lbc_fields_begin
    mov x28, #26
.Lbc_fields_begin:
    mov x19, #4
.Lbc_field:
    bc_string .Lbc_field_labels
    add x21, x21, x28, lsl #4
    add x9, x22, #LYA_BC_VALUE_BASE
    add x10, x23, #LYA_BC_VALUE_BASE
    cmp x25, #1
    b.ne .Lbc_right_value
    ldr x20, [x9, x28, lsl #3]
    cmp x26, #1
    b.ne .Lbc_single_value
    ldr x24, [x10, x28, lsl #3]
    bl lya_diag_pair
    b .Lbc_next_field
.Lbc_right_value:
    ldr x20, [x10, x28, lsl #3]
.Lbc_single_value:
    bl lya_diag_value
.Lbc_next_field:
    add x19, x19, #1
    add x28, x28, #1
    mov x9, #26
    mov x10, #LYA_BC_VALUES
    tst x27, #1
    csel x9, x10, x9, ne
    cmp x28, x9
    b.lo .Lbc_field
    b .Lbc_footer
.Lbc_no_snapshots:
    bc_string .Lbc_none
    bl .Lbc_text
    b .Lbc_footer

.Lbc_table_page:
    mov x0, #LYA_BC_PRE_ENABLE
    bl .Lbc_validate
    mov x22, x1
    mov x25, x0
    mov x20, x0
    mov x19, #2
    bc_string .Lbc_pre_status
    bl lya_diag_value
    mov x19, #3
    cmp x25, #1
    b.ne .Lbc_no_snapshots
    bc_string .Lbc_table_mode
    bl .Lbc_text
    mov x19, #4
    ldr x20, [x22, #LYA_BCT_SCHEMA]
    ldr x24, [x22, #LYA_BCT_COUNT]
    bc_string .Lbc_schema_count
    bl lya_diag_pair
    mov x19, #5
    ldr x20, [x22, #LYA_BCT_IMAGE_LO]
    ldr x24, [x22, #LYA_BCT_IMAGE_HI]
    bc_string .Lbc_image_span
    bl lya_diag_pair
    mov x19, #6
    ldr x20, [x22, #LYA_BCT_GLOBAL_STATUS]
    bc_string .Lbc_global_status
    bl lya_diag_value
    mov x28, #0
    add x23, x22, #LYA_BCT_MSR_CHAIN
    mov x19, #7
.Lbc_table_chain:
    bc_string .Lbc_chain_titles
    add x21, x21, x28, lsl #6
    bl .Lbc_text
    add x19, x19, #1
    ldp x20, x24, [x23, #LYA_BCT_VA]
    bc_string .Lbc_va_ttbr
    bl lya_diag_pair
    add x19, x19, #1
    ldp x20, x24, [x23, #LYA_BCT_STATUS]
    bc_string .Lbc_status_root
    bl lya_diag_pair
    mov x26, #0
.Lbc_table_level:
    add x19, x19, #1
    add x9, x23, x26, lsl #4
    ldp x20, x24, [x9, #32]
    bc_string .Lbc_level_labels
    add x21, x21, x26, lsl #4
    bl lya_diag_pair
    add x26, x26, #1
    cmp x26, #4
    b.lo .Lbc_table_level
    add x19, x19, #2
    add x23, x23, #LYA_BCT_CHAIN_BYTES
    add x28, x28, #1
    cmp x28, #3
    b.lo .Lbc_table_chain
.Lbc_footer:
    mov x19, #45
    bc_string .Lbc_footer_text
    bl .Lbc_text
    adrp x9, lya_boot_capture_page_index
    add x9, x9, :lo12:lya_boot_capture_page_index
    str x27, [x9]
    dsb sy
    mov w0, w27
.global lya_boot_capture_page_ready
lya_boot_capture_page_ready:
    b .Lbc_page_return
.Lbc_bad_index:
    mov x0, #-22
    b .Lbc_page_return
.Lbc_bad_context:
    mov x0, #-1
.Lbc_page_return:
    ldp x18, x9, [sp, #96]
    msr nzcv, x9
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp x29, x30, [sp], #112
    ret
.size lya_boot_capture_render_page, .-lya_boot_capture_render_page

.global lya_boot_capture_pages
.global lya_boot_capture_carousel
.type lya_boot_capture_pages, %function
.type lya_boot_capture_carousel, %function
lya_boot_capture_carousel:
lya_boot_capture_pages:
    mov x19, #0
.Lbc_carousel:
    mov w0, w19
    bl lya_boot_capture_render_page
    tbnz x0, #63, .Lbc_terminal_halt
    mrs x20, cntfrq_el0
    mov x9, #3
    mul x20, x20, x9
    isb
    mrs x21, cntpct_el0
.global lya_boot_capture_page_wait
lya_boot_capture_page_wait:
    isb
    mrs x9, cntpct_el0
    sub x9, x9, x21
    cmp x9, x20
    b.lo lya_boot_capture_page_wait
    add x19, x19, #1
    cmp x19, #LYA_CAPTURE_PAGES
    csel x19, x19, xzr, lo
    b .Lbc_carousel
.Lbc_terminal_halt:
    wfe
    b .Lbc_terminal_halt
.size lya_boot_capture_pages, .-lya_boot_capture_pages
.size lya_boot_capture_carousel, .-lya_boot_capture_carousel
.ltorg

.section .rodata,"a"
.balign 16
.Lbc_legend: .asciz "LEFT>RIGHT | STATUS: 0 EMPTY 1 VALID 2 INVALID"
.Lbc_snapshot_status: .asciz "SNAP STATUS="
.Lbc_both: .asciz "VALUES: LEFT > RIGHT"
.Lbc_only_left: .asciz "VALUES: LEFT ONLY; RIGHT MISSING OR INVALID"
.Lbc_only_right: .asciz "VALUES: RIGHT ONLY; LEFT MISSING OR INVALID"
.Lbc_none: .asciz "NO COMMITTED SNAPSHOTS FOR THIS PAGE"
.Lbc_pre_status: .asciz "PRE STATUS="
.Lbc_table_mode: .asciz "PRE ENABLE SLOT2: PHYSICAL TABLE SNAPSHOT"
.Lbc_schema_count: .asciz "SCHEMA>COUNT="
.Lbc_image_span: .asciz "IMAGE LO>HI="
.Lbc_global_status: .asciz "GLOBAL STATUS="
.Lbc_va_ttbr: .asciz "VA>TTBR="
.Lbc_status_root: .asciz "STATUS>ROOT="
.Lbc_footer_text: .asciz "RECORDS READ ONLY - LOOPING 3 SECONDS/PAGE"

.macro bc_fixed_text width, text
.Lbc_fixed_start\@:
    .asciz "\text"
    .zero \width - (. - .Lbc_fixed_start\@)
.endm
.balign 16
.Lbc_titles:
    bc_fixed_text 64, "ACK CAPTURE 01/07 ENTRY>POST EL SYSTEM"
    bc_fixed_text 64, "ACK CAPTURE 02/07 ENTRY>POST EL GPR+CODE"
    bc_fixed_text 64, "ACK CAPTURE 03/07 INITIAL MSR>POST EL SYSTEM"
    bc_fixed_text 64, "ACK CAPTURE 04/07 INITIAL MSR>POST EL GPR+CODE"
    bc_fixed_text 64, "ACK CAPTURE 05/07 PRE>REJECTED SYSTEM"
    bc_fixed_text 64, "ACK CAPTURE 06/07 PRE>REJECTED GPR+CODE"
    bc_fixed_text 64, "ACK CAPTURE 07/07 PRE ENABLE TABLE WALKS"
.Lbc_chain_titles:
    bc_fixed_text 64, "CHAIN: MMU INSTRUCTION VIA TTBR0"
    bc_fixed_text 64, "CHAIN: HIGH VIRTUAL ENTRY VIA TTBR1"
    bc_fixed_text 64, "CHAIN: VBAR VIA SELECTED TTBR"
.Lbc_level_labels:
    bc_fixed_text 16, "L0 PA>DESC="
    bc_fixed_text 16, "L1 PA>DESC="
    bc_fixed_text 16, "L2 PA>DESC="
    bc_fixed_text 16, "L3 PA>DESC="
.Lbc_field_labels:
    bc_fixed_text 16, "magic="
    bc_fixed_text 16, "version="
    bc_fixed_text 16, "stage="
    bc_fixed_text 16, "CurrentEL="
    bc_fixed_text 16, "SPSel="
    bc_fixed_text 16, "DAIF="
    bc_fixed_text 16, "MIDR="
    bc_fixed_text 16, "MPIDR="
    bc_fixed_text 16, "SCTLR="
    bc_fixed_text 16, "TCR="
    bc_fixed_text 16, "TTBR0="
    bc_fixed_text 16, "TTBR1="
    bc_fixed_text 16, "MAIR="
    bc_fixed_text 16, "VBAR="
    bc_fixed_text 16, "CPACR="
    bc_fixed_text 16, "MDSCR="
    bc_fixed_text 16, "MMFR0="
    bc_fixed_text 16, "MMFR1="
    bc_fixed_text 16, "RSVD MMFR2="
    bc_fixed_text 16, "RSVD MMFR3="
    bc_fixed_text 16, "SPSR="
    bc_fixed_text 16, "ESR="
    bc_fixed_text 16, "ELR="
    bc_fixed_text 16, "FAR="
    bc_fixed_text 16, "SP="
    bc_fixed_text 16, "NZCV="
    bc_fixed_text 16, "x0="
    bc_fixed_text 16, "x1="
    bc_fixed_text 16, "x2="
    bc_fixed_text 16, "x3="
    bc_fixed_text 16, "x18="
    bc_fixed_text 16, "x19="
    bc_fixed_text 16, "x20="
    bc_fixed_text 16, "x21="
    bc_fixed_text 16, "x22="
    bc_fixed_text 16, "x23="
    bc_fixed_text 16, "x24="
    bc_fixed_text 16, "x25="
    bc_fixed_text 16, "x26="
    bc_fixed_text 16, "x27="
    bc_fixed_text 16, "x28="
    bc_fixed_text 16, "x29="
    bc_fixed_text 16, "x30="
    bc_fixed_text 16, "capture PC="
    bc_fixed_text 16, "MSR address="
    bc_fixed_text 16, "word m8="
    bc_fixed_text 16, "word m4="
    bc_fixed_text 16, "word 0="
    bc_fixed_text 16, "word p4="
    bc_fixed_text 16, "word p8="

.section .data,"aw"
.balign 8
.global lya_boot_capture_page_index
.type lya_boot_capture_page_index, %object
lya_boot_capture_page_index:
    .quad -1
.size lya_boot_capture_page_index, 8
.global lya_boot_capture_page_count
.type lya_boot_capture_page_count, %object
lya_boot_capture_page_count:
    .quad LYA_CAPTURE_PAGES
.size lya_boot_capture_page_count, 8
