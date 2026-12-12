/* Register preservation check around the exact production trampoline. */
.text
.global _start
_start:
    bl test_main
    mov x8, #93
    svc #0
.global check_marker
check_marker:
    sub sp, sp, #112
    stp x19, x20, [sp]
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x28, [sp, #64]
    stp x29, x30, [sp, #80]
    str x0, [sp, #96]
.irp reg,1,2,3,4,5,6,7,8,19,20,21,22,23,24,25,26,27,28,29
    mov x\reg, #\reg
.endr
    mov x9, #0xa0000000
    msr nzcv, x9
    bl lya_marker
returned:
    mrs x9, nzcv
    mov x10, #0xa0000000
    cmp x9, x10
    b.ne failed
    adr x9, returned
    cmp x30, x9
    b.ne failed
    ldr x9, [sp, #96]
    cmp x0, x9
    b.ne failed
.irp reg,1,2,3,4,5,6,7,8,19,20,21,22,23,24,25,26,27,28,29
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
    add sp, sp, #112
    ret
.global lya_resume
lya_resume:
    ret
.section .note.GNU-stack,"",%progbits
