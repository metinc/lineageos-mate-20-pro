/* SPDX-License-Identifier: GPL-2.0-only */
/* Terminal MMU-off diagnosis only. Read the documented Huawei monitor API;
 * never acknowledge events, reset counters or alter firmware protection.
 * Layout: security/hkip_atkinfo/hkip_atkinfo.h in the archived Huawei source.
 */
.section .text,"ax"
.balign 4
.macro fw_label label
    adrp x21, \label
    add x21, x21, :lo12:\label
.endm
.macro fw_status label
    adrp x16, \label
    add x16, x16, :lo12:\label
    mov w4, #46
    mrs x18, nzcv
    adr x17, 991f
    b lya_entry_text
991:
.endm

.global lya_diag_firmware_events
lya_diag_firmware_events:
    stp x29, x30, [sp, #-96]!
    stp x19, x20, [sp, #16]
    stp x21, x22, [sp, #32]
    stp x23, x24, [sp, #48]
    stp x25, x26, [sp, #64]
    stp x27, x28, [sp, #80]
    mrs x9, sctlr_el1
    tbnz x9, #0, .Lfw_return
    tbnz x9, #2, .Lfw_return
    movz x0, #0x000b
    movk x0, #0xc900, lsl #16 /* HHEE_MONITORLOG_INFO */
    mov x1, xzr
    mov x2, xzr
    mov x3, xzr
    mov x4, xzr
    mov x5, xzr
    mov x6, xzr
    mov x7, xzr
.global lya_diag_firmware_hvc
lya_diag_firmware_hvc:
    hvc #0
    dsb sy
    mov x22, x0
    mov x23, x1
    mov x20, x22
    mov x24, x23
    mov x19, #32
    fw_label .Lfw_buffer
    bl lya_diag_pair
    /* Pin the buffer observed on this exact firmware. No arbitrary reads. */
    movz x9, #0x1000
    movk x9, #0x114f, lsl #16
    cmp x22, x9
    b.ne .Lfw_unavailable
    mov x9, #0xf000
    cmp x23, x9
    b.ne .Lfw_unavailable
    ldr x20, [x22]
    mov x19, #33
    fw_label .Lfw_magic
    bl lya_diag_value
    movz x9, #0xfb79
    movk x9, #0xa852, lsl #16
    movk x9, #0x895b, lsl #32
    movk x9, #0x6851, lsl #48
    cmp x20, x9
    b.ne .Lfw_invalid
    ldr x20, [x22, #32]
    ldr x24, [x22, #40]
    mov x19, #43
    fw_label .Lfw_offsets
    bl lya_diag_pair
    ldr x20, [x22, #16]
    ldr x24, [x22, #24]
    mov x19, #44
    fw_label .Lfw_size_cap
    bl lya_diag_pair
    ldr x9, [x22, #16] /* total buffer size */
    cmp x9, x23
    b.ne .Lfw_invalid
    ldr x26, [x22, #24] /* capacity, before any multiply */
    cbz x26, .Lfw_invalid
    cmp x26, #112 /* (0xf000 - footer page) / 512 */
    b.hi .Lfw_invalid
    ldr x10, [x22, #32] /* first event offset */
    cmp x10, #512
    b.lo .Lfw_invalid
    tst x10, #511
    b.ne .Lfw_invalid
    mov x11, #0xe000 /* final page belongs to footer, even before init */
    cmp x10, x11
    b.hi .Lfw_invalid
    add x9, x10, x26, lsl #9
    cmp x9, x11
    b.hi .Lfw_invalid
    add x27, x22, x10
    ldr x25, [x22, #8] /* count snapshot, not a consumer cursor */
    mov x20, x25
    mov x19, #34
    fw_label .Lfw_count
    bl lya_diag_value
    cbz x25, .Lfw_empty
    mov x28, #2
    cmp x28, x25
    csel x28, x28, x25, ls
    cmp x28, x26
    csel x28, x28, x26, ls
    mov x19, #35
.Lfw_event:
    sub x25, x25, #1
    udiv x9, x25, x26
    msub x9, x9, x26, x25
    add x29, x27, x9, lsl #9
    ldrh w20, [x29] /* type */
    ldr x24, [x29, #8] /* ELR_EL2 */
    fw_label .Lfw_type_pc
    bl lya_diag_pair
    add x19, x19, #1
    ldr w20, [x29, #32] /* ESR_EL2 */
    ldr x24, [x29, #16] /* FAR_EL2 */
    fw_label .Lfw_esr_va
    bl lya_diag_pair
    add x19, x19, #1
    mov x20, #0
    bl .Lfw_description
    add x19, x19, #1
    mov x20, #48
    bl .Lfw_description
    add x19, x19, #1
    subs x28, x28, #1
    b.ne .Lfw_event
    fw_status .Lfw_done_text
    b .Lfw_return
.Lfw_empty:
    fw_status .Lfw_empty_text
    b .Lfw_return
.Lfw_invalid:
    fw_status .Lfw_invalid_text
    b .Lfw_return
.Lfw_unavailable:
    fw_status .Lfw_unavailable_text
.Lfw_return:
    ldp x19, x20, [sp, #16]
    ldp x21, x22, [sp, #32]
    ldp x23, x24, [sp, #48]
    ldp x25, x26, [sp, #64]
    ldp x27, x28, [sp, #80]
    ldp x29, x30, [sp], #96
    ret

/* Print at most 48 ASCII characters from description[x20]. Scan the prefix
 * for NUL so a short first line cannot expose trailing bytes as a second one.
 * Only offsets 0 and 48 are called; at most 96 of the 256 bytes are read.
 */
.Lfw_description:
    stp x29, x30, [sp, #-80]!
    add x15, x29, #256
    mov x10, #0
    mov x6, #0
    add x16, sp, #16
1:  cmp x10, x20
    b.hs 2f
    ldrb w5, [x15], #1
    cbz w5, 4f
    add x10, x10, #1
    b 1b
2:  ldrb w5, [x15], #1
    cbz w5, 4f
    sub w9, w5, #32
    cmp w9, #94
    mov w11, #46 /* non-ASCII/control bytes become '.' */
    csel w5, w5, w11, ls
    strb w5, [x16, x6]
    add x6, x6, #1
    cmp x6, #48
    b.lo 2b
4:  strb wzr, [x16, x6]
    mov w4, w19
    mrs x18, nzcv
    adr x17, 5f
    b lya_entry_text
5:  ldp x29, x30, [sp], #80
    ret

.section .rodata,"a"
.Lfw_buffer: .asciz "FW BUF>SIZE="
.Lfw_magic: .asciz "FW MAGIC="
.Lfw_count: .asciz "FW EVENT COUNT="
.Lfw_offsets: .asciz "FW OFF>FOOT="
.Lfw_size_cap: .asciz "FW SIZE>CAP="
.Lfw_type_pc: .asciz "EV TYPE>PC="
.Lfw_esr_va: .asciz "EV ESR>VA="
.Lfw_done_text: .asciz "FIRMWARE SNAPSHOT READ - HALTED"
.Lfw_empty_text: .asciz "FIRMWARE EVENT BUFFER EMPTY"
.Lfw_invalid_text: .asciz "FIRMWARE EVENT HEADER INVALID"
.Lfw_unavailable_text: .asciz "FIRMWARE EVENT BUFFER UNAVAILABLE"
