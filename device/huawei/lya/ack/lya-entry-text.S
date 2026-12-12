/* SPDX-License-Identifier: GPL-2.0-only */
/* Pre-MMU LYA text diagnostic. No stack, calls, globals or allocation.
 * Input: w4=row (0..46), x16=ASCII text, x17=continuation, x18=saved NZCV.
 * Clobbers x4..x16. Preserves x0..x3, x19..x30, SP and NZCV.
 * Only call while MMU and D-cache are off. The gate rejects other states.
 * .text deliberately avoids the architecture's 4 KiB idmap limit.
 */
.section .text,"ax"
.balign 4
.global lya_entry_text
lya_entry_text:
    mrs x5, CurrentEL
    cmp x5, #4
    b.eq 1f
    cmp x5, #8
    b.ne lya_entry_done
    mrs x5, sctlr_el2
    b 2f
1:  mrs x5, sctlr_el1
2:  tst x5, #1
    b.ne lya_entry_done
    tst x5, #4
    b.ne lya_entry_done
    b lya_entry_draw

/* Only called from the still identity-mapped primary path after MMU enable.
 * The PI builder must have installed all three fixed device mappings first.
 */
.global lya_entry_text_mapped
lya_entry_text_mapped:
    mrs x5, CurrentEL
    cmp x5, #4
    b.ne lya_entry_done
    mrs x5, sctlr_el1
    tbz x5, #0, lya_entry_done
    adrp x5, __pi_lya_diag_idmap_ready
    ldr x5, [x5, :lo12:__pi_lya_diag_idmap_ready]
    movz x6, #0x414d
    movk x6, #0x4c59, lsl #16
    cmp x5, x6
    b.ne lya_entry_done

/* Separate entry for user-mode QEMU tests of the exact renderer body.
 * Tests cannot validate the privileged gate or actual display hardware. */
.global lya_entry_draw
lya_entry_draw:
    cmp w4, #46
    b.hi lya_entry_done
    mov x9, #0xe8650000
    ldr w10, [x9, #0x1c]
    cmp w10, #0x28
    b.ne lya_entry_done
    ldr w10, [x9, #0x64]
    cmp w10, #360
    b.ne lya_entry_done
    ldr w10, [x9]
    cbnz w10, lya_entry_done
    ldr w10, [x9, #4]
    cbnz w10, lya_entry_done
    ldr w10, [x9, #8]
    cmp w10, #359
    b.ne lya_entry_done
    ldr w10, [x9, #12]
    cmp w10, #3119
    b.ne lya_entry_done
    ldr w10, [x9, #0xd4]
    mov w11, #0xf001
    cmp w10, w11
    b.ne lya_entry_done
    ldr w10, [x9, #0xd8]
    cbnz w10, lya_entry_done
    ldr w5, [x9, #0x60]
    tst x5, #15
    b.ne lya_entry_done
    mov x10, #0x36500000
    cmp x5, x10
    b.lo lya_entry_done
    movz x10, #0x3800
    movk x10, #0x112, lsl #16
    add x10, x5, x10
    mov x11, #0x3a400000
    cmp x10, x11
    b.hi lya_entry_done

    /* 48 cells, 8x16 font at scale 3, x=96, y=96+row*64. */
    lsl w6, w4, #6
    add w6, w6, #96
    mov w7, #5760
    madd x5, x6, x7, x5
    add x5, x5, #384
    mov w9, #48
next_char:
    ldrb w10, [x16]
    cbz w10, blank_char
    add x16, x16, #1
    sub w10, w10, #32
    cmp w10, #95
    b.ls glyph
    mov w10, #31 /* '?' */
    b glyph
blank_char:
    mov w10, #0
glyph:
    adrp x8, lya_entry_font
    add x8, x8, :lo12:lya_entry_font
    add x8, x8, x10, lsl #4
    mov w11, #0
glyph_row:
    ldrb w10, [x8, x11]
    mov w13, #0
repeat_row:
    mov w15, #3
    madd w6, w11, w15, w13
    mov w15, #5760
    madd x14, x6, x15, x5
    mov w12, #0
pixel:
    mov w15, #7
    sub w15, w15, w12
    lsr w6, w10, w15
    tst w6, #1
    mov w6, #-1
    mov w7, #0xff000000
    csel w6, w6, w7, ne
    str w6, [x14], #4
    str w6, [x14], #4
    str w6, [x14], #4
    add w12, w12, #1
    cmp w12, #8
    b.lo pixel
    add w13, w13, #1
    cmp w13, #3
    b.lo repeat_row
    add w11, w11, #1
    cmp w11, #16
    b.lo glyph_row
    add x5, x5, #96
    subs w9, w9, #1
    b.ne next_char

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
lya_entry_done:
    msr nzcv, x18
    br x17

.section .rodata,"a"
.balign 16
lya_entry_font:
#include "lya-entry-font.inc"
