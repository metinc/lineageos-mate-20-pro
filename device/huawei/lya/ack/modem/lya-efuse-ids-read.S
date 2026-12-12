/* SPDX-License-Identifier: GPL-2.0-only
 * Fixed stock chip-ID and die-ID requests. No caller-supplied ioctl or data.
 */
.text
.global _start
_start:
 ldr x0, [sp]
 cmp x0, #1
 b.ne failure
 mov x8, #174
 svc #0
 cbnz x0, failure
 mov x0, #-100
 adr x1, path
 mov x2, #0x80000
 mov x3, #0
 mov x8, #56
 svc #0
 tbnz x0, #63, failure
 mov x19, x0

 mov x0, x19
 mov x1, #0x1000
 adr x2, chip
 mov x8, #29
 svc #0
 cbnz x0, failure
 mov x0, x19
 mov x1, #0x2000
 adr x2, die
 mov x8, #29
 svc #0
 cbnz x0, failure

 mov x0, x19
 mov x8, #57
 svc #0
 cbnz x0, failure
 mov x0, #1
 adr x1, chip
 mov x2, #28
 mov x8, #64
 svc #0
 cmp x0, #28
 b.ne failure
 mov x0, #0
 b exit
failure:
 mov x0, #74
exit:
 mov x8, #93
 svc #0
 brk #0

.section .rodata
path: .asciz "/dev/efuse"
.data
.balign 8
chip: .zero 8
die: .zero 20
.section .note.GNU-stack,"",%progbits
