/* SPDX-License-Identifier: Apache-2.0 */
/* Read only the three MCTL guard registers; no MMIO writes. */
.global _start
_start:
    mov x0, #-100
    adr x1, path
    mov x2, #0
    mov x3, #0
    mov x8, #56             /* openat */
    svc #0
    tbnz x0, #63, fail
    mov x4, x0
    mov x0, #0
    mov x1, #4096
    mov x2, #1              /* PROT_READ */
    mov x3, #1              /* MAP_SHARED */
    movz x5, #0x0000
    movk x5, #0xe861, lsl #16
    mov x8, #222            /* mmap */
    svc #0
    tbnz x0, #63, fail
    ldr w1, [x0, #0x804]
    ldr w2, [x0, #0x848]
    ldr w3, [x0, #0x178]
    sub sp, sp, #16
    str w1, [sp]
    str w2, [sp, #4]
    str w3, [sp, #8]
    mov x0, #1
    mov x1, sp
    mov x2, #12
    mov x8, #64             /* write */
    svc #0
    cmp x0, #12
    b.ne fail
    mov x0, #0
    b exit
fail:
    mov x0, #1
exit:
    mov x8, #93
    svc #0
path:
    .asciz "/dev/mem"
