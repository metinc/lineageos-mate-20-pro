/* SPDX-License-Identifier: Apache-2.0 */
/* Static AArch32 ELF: verify compat execution and Linux write/exit syscalls.
 * Syscall constants are supplied from the pinned arch/arm/tools/syscall.tbl.
 */
.syntax unified
.arch armv7-a
.arm
.section .text, "ax"
.Lmessage:
.ascii "ANDROID_AARCH32_EXEC_OK\n"
.Lend:
.balign 4
.global _start
.type _start, %function
_start:
 mov r0, #1
 adr r1, .Lmessage
 ldr r2, =(.Lend - .Lmessage)
 mov r7, #LYA_ARM_WRITE
 svc #0
 cmp r0, r2
 movne r0, #1
 moveq r0, #0
 mov r7, #LYA_ARM_EXIT
 svc #0
 udf #0
.balign 4
.size _start, . - _start
.section .note.GNU-stack, "", %progbits
