/* SPDX-License-Identifier: GPL-2.0-only
 * UID0/argc1, O_RDONLY /dev/nve0, fixed NV_READ records 316/317/392 only.
 * Output: three 128-byte records: s32 ioctl status + 124-byte user struct.
 * No caller-selected path, item, operation or payload. Never NV_WRITE.
 */
.text
.global _start
_start:
 ldr x0, [sp]
 cmp x0, #1
 b.ne rejected
 mov x8, #174
 svc #0
 cbnz x0, rejected
 mov x0, #-100
 adr x1, path
 mov x2, #0x80000
 mov x3, #0
 mov x8, #56
 svc #0
 tbnz x0, #63, failure
 mov x19, x0
 adr x20, requests
 mov x21, #3
next:
 mov x0, x19
 mov w1, #0x4d19
 movk w1, #0xc07c, lsl #16
 add x2, x20, #4
 mov x8, #29
 svc #0
 str w0, [x20]
 mov x0, #1
 mov x1, x20
 mov x2, #128
 mov x8, #64
 svc #0
 cmp x0, #128
 b.ne output_failure
 add x20, x20, #128
 subs x21, x21, #1
 b.ne next
 mov x0, x19
 mov x8, #57
 svc #0
 mov x0, #0
 b exit
failure:
 neg x0, x0
 b exit
output_failure:
 mov x0, #74
 b exit
rejected:
 mov x0, #125
exit:
 mov x8, #93
 svc #0
 brk #0
.section .rodata
path: .asciz "/dev/nve0"
.data
.balign 8
requests:
 .word 0, 1, 316
 .ascii "HICOUL\0\0"
 .word 104
 .zero 104
 .word 0, 1, 317
 .ascii "BATCALI\0"
 .word 104
 .zero 104
 .word 0, 1, 392
 .ascii "HWCOUL\0\0"
 .word 104
 .zero 104
.section .note.GNU-stack,"",%progbits
