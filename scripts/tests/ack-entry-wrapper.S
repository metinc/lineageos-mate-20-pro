.text
.global _start
_start:
    bl test_main
    mov x8, #93
    svc #0
.global check_entry
check_entry:
    sub sp, sp, #128
    stp x19, x20, [sp]
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x28, [sp, #64]
    stp x29, x30, [sp, #80]
    stp x0, x1, [sp, #96]
.irp reg,2,3,19,20,21,22,23,24,25,26,27,28,29
    mov x\reg, #\reg
.endr
    mov w4, w0
    mov x16, x1
    adr x17, returned
    mov x18, #0xa0000000
    msr nzcv, x18
    b lya_entry_draw
returned:
    mrs x9, nzcv
    mov x10, #0xa0000000
    cmp x9, x10
    b.ne failed
    ldp x9, x10, [sp, #96]
    cmp x0, x9
    b.ne failed
    cmp x1, x10
    b.ne failed
    ldr x9, [sp, #88]
    cmp x30, x9
    b.ne failed
.irp reg,2,3,19,20,21,22,23,24,25,26,27,28,29
    cmp x\reg, #\reg
    b.ne failed
.endr
    mov w0, #0
    b restore
failed:
    mov w0, #1
restore:
    ldp x19, x20, [sp]
    ldp x21, x22, [sp, #16]
    ldp x23, x24, [sp, #32]
    ldp x25, x26, [sp, #48]
    ldp x27, x28, [sp, #64]
    ldp x29, x30, [sp, #80]
    add sp, sp, #128
    ret
.section .note.GNU-stack,"",%progbits
.data
.balign 8
.global __pi_lya_diag_idmap_ready
__pi_lya_diag_idmap_ready:
    .quad 0
