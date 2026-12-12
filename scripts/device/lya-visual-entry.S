/* SPDX-License-Identifier: GPL-2.0
 * Lab-only, pinned LYA EMUI 9.1.0.358 stock-kernel calibration trampoline.
 * MMU/D-cache off, x0=FDT; no stack or calls. Clobbers only x9-x18.
 * Never run from Android: the kernel subsequently frees logo-buffer RAM.
 * lya_resume is supplied by the linker, at the original Image entry target.
 */
.section .text, "ax"
.balign 4
.global lya_marker
lya_marker:
    mrs x18, nzcv
    cbz x0, lya_done
    tst x0, #7
    b.ne lya_done
    ldr w9, [x0]
    movz w10, #0x0dd0
    movk w10, #0xedfe, lsl #16
    cmp w9, w10                  // FDT magic, read as little endian
    b.ne lya_done

    // First page of the established, ECC-free ramoops console reservation.
    // This intentionally replaces the previous console for this control boot.
    mov x10, #0x2f860000
    str wzr, [x10]
    str wzr, [x10, #4]
    str wzr, [x10, #8]
    adr x11, lya_record
    add x12, x10, #12
    mov x13, #(lya_record_end - lya_record)
1:  ldrb w14, [x11], #1
    strb w14, [x12], #1
    subs x13, x13, #1
    b.ne 1b
    mov w11, #(lya_record_end - lya_record)
    str w11, [x10, #4]
    str w11, [x10, #8]
    dsb sy
    movz w11, #0x4244
    movk w11, #0x4347, lsl #16
    str w11, [x10]
    dsb sy

    mov x9, #0xe8650000          // DSS RCH_D0, channel 6 in OEM table
    // Snapshot before guards: a successful stock boot can report why skipped.
.macro snapshot regoff, field
    ldr w11, [x9, #\regoff]
    add x12, x10, #(12 + \field - lya_record)
    mov w13, #28
2:  lsr w14, w11, w13
    and w14, w14, #15
    cmp w14, #10
    add w15, w14, #48
    add w16, w14, #87
    csel w14, w15, w16, lo
    strb w14, [x12], #1
    subs w13, w13, #4
    b.ge 2b
.endm
    snapshot 0x1c, rec_ctrl
    snapshot 0x60, rec_addr
    snapshot 0x64, rec_stride
    snapshot 0x00, rec_x0
    snapshot 0x04, rec_y0
    snapshot 0x08, rec_x1
    snapshot 0x0c, rec_y1
    snapshot 0xd4, rec_chctl
    snapshot 0xd8, rec_secure
    mov w11, #'S'                // default: skip; all checks precede pixels
    strb w11, [x10, #(12 + rec_status - lya_record)]
    dsb sy

    ldr w11, [x9, #0x1c]
    cmp w11, #0x28              // linear ARGB8888, physical, no transform
    b.ne lya_done
    ldr w11, [x9, #0x64]
    cmp w11, #360               // 1440 * 4 / 16 bytes
    b.ne lya_done
    ldr w11, [x9, #0x00]
    cbnz w11, lya_done
    ldr w11, [x9, #0x04]
    cbnz w11, lya_done
    ldr w11, [x9, #0x08]
    cmp w11, #359               // inclusive X endpoint in 16-byte units
    b.ne lya_done
    ldr w11, [x9, #0x0c]
    cmp w11, #3119
    b.ne lya_done
    ldr w11, [x9, #0xd4]
    mov w12, #0xf001           // measured at entry; Huawei linear RDMA value
    cmp w11, w12              // exact match; compression/extra bits rejected
    b.ne lya_done
    ldr w11, [x9, #0xd8]
    cbnz w11, lya_done          // no secure channel
    ldr w12, [x9, #0x60]
    tst x12, #15
    b.ne lya_done
    mov x13, #0x36500000
    cmp x12, x13
    b.lo lya_done
    movz x13, #0x3800
    movk x13, #0x112, lsl #16   // full 1440*3120*4 frame
    add x13, x12, x13           // use 64-bit addition, never wrap 32 bits
    mov x14, #0x3a400000
    cmp x13, x14
    b.hi lya_done

    // Bright green rectangle: x=160..1279, y=256..383. No mode changes.
    movz x13, #0x8280
    movk x13, #0x16, lsl #16   // (256 * 1440 + 160) * 4
    add x12, x12, x13
    mov w13, #128
    movz w14, #0xff00
    movk w14, #0xff00, lsl #16 // 0xff00ff00
3:  mov x15, x12
    mov w16, #1120
4:  str w14, [x15], #4
    subs w16, w16, #1
    b.ne 4b
    add x12, x12, #0x1000
    add x12, x12, #0x680       // 5760 bytes per row
    subs w13, w13, #1
    b.ne 3b
    dsb sy
    mov w11, #'D'
    strb w11, [x10, #(12 + rec_status - lya_record)]
    dsb sy

    // OEM single_frame_update: preserve every bit except enabling bit zero.
    movz x9, #0xd000
    movk x9, #0xe867, lsl #16
    ldr w11, [x9, #0x48]
    orr w11, w11, #1
    str w11, [x9, #0x48]
    dsb sy
    ldr w11, [x9, #0x24]
    orr w11, w11, #1
    str w11, [x9, #0x24]
    dsb sy
    mov w11, #'U'
    strb w11, [x10, #(12 + rec_status - lya_record)]
    dsb sy
lya_done:
    msr nzcv, x18
    b lya_resume

lya_record:
    .ascii "LYA_VISUAL_V2 status="
rec_status: .ascii "E\nctrl="
rec_ctrl: .ascii "00000000 addr="
rec_addr: .ascii "00000000 stride="
rec_stride: .ascii "00000000\nx0="
rec_x0: .ascii "00000000 y0="
rec_y0: .ascii "00000000 x1="
rec_x1: .ascii "00000000 y1="
rec_y1: .ascii "00000000\nchctl="
rec_chctl: .ascii "00000000 secure="
rec_secure: .ascii "00000000\n"
lya_record_end:
.balign 4
