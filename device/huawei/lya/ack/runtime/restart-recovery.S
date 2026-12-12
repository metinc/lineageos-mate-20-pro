/* SPDX-License-Identifier: Apache-2.0 */
/*
 * Fixed-purpose diagnostic helper. Build/static-check only on the development
 * host. Execute solely in the intended ACK device's authenticated root shell.
 * No libc, property server, init protocol, arbitrary reboot argument or MMIO.
 * The kernel requires CAP_SYS_BOOT; its restart handler owns hardware reset.
 */
#include <linux/reboot.h>
#include <asm-generic/unistd.h>

.section .text, "ax"
.balign 4
.global _start
.type _start, %function
_start:
	ldr	x9, [sp]
	cmp	x9, #1
	b.ne	.Lusage

	mov	x0, #1
	adr	x1, .Lnotice
	mov	x2, #(.Lnotice_end - .Lnotice)
	mov	x8, #__NR_write
.global restart_recovery_notice
restart_recovery_notice:
	svc	#0

	mov	x8, #__NR_sync
.global restart_recovery_sync
restart_recovery_sync:
	svc	#0

	movz	w0, #(LINUX_REBOOT_MAGIC1 & 0xffff)
	movk	w0, #((LINUX_REBOOT_MAGIC1 >> 16) & 0xffff), lsl #16
	movz	w1, #(LINUX_REBOOT_MAGIC2 & 0xffff)
	movk	w1, #((LINUX_REBOOT_MAGIC2 >> 16) & 0xffff), lsl #16
	movz	w2, #(LINUX_REBOOT_CMD_RESTART2 & 0xffff)
	movk	w2, #((LINUX_REBOOT_CMD_RESTART2 >> 16) & 0xffff), lsl #16
	adr	x3, restart_recovery_command
	mov	x8, #__NR_reboot
.global restart_recovery_reboot
restart_recovery_reboot:
	svc	#0

	/* Even a zero return is failure: the requested restart did not occur. */
	mov	x0, #2
	adr	x1, .Lfailed
	mov	x2, #(.Lfailed_end - .Lfailed)
	mov	x8, #__NR_write
	svc	#0
	mov	x0, #1
	b	.Lexit

.Lusage:
	mov	x0, #2
	adr	x1, .Lusage_text
	mov	x2, #(.Lusage_end - .Lusage_text)
	mov	x8, #__NR_write
	svc	#0
	mov	x0, #64
.Lexit:
	mov	x8, #__NR_exit
	svc	#0
	brk	#0
.size _start, . - _start

.section .rodata, "a"
.Lnotice:
	.ascii "LYA ACK: sync and request recovery via RESTART2\n"
.Lnotice_end:
.Lfailed:
	.ascii "LYA ACK: reboot syscall returned; recovery restart failed\n"
.Lfailed_end:
.Lusage_text:
	.ascii "Usage: restart-recovery (no arguments; ACK device only)\n"
.Lusage_end:
.global restart_recovery_command
.type restart_recovery_command, %object
restart_recovery_command:
	.asciz "recovery"
.size restart_recovery_command, . - restart_recovery_command

.section .note.GNU-stack, "", %progbits
