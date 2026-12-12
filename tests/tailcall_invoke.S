/* Freestanding QEMU entry and AAPCS wrapper for the actual emitted fragment. */
.text
.align 2
.global _start
.type _start, %function
_start:
	ldr x0, [sp]
	add x1, sp, #8
	bl tailcall_test_main
	mov x8, #93
	svc #0
.size _start, .-_start

.global tailcall_invoke
.type tailcall_invoke, %function
/* x0=code, x1=array, x2=index, x3=counter, x4=observed_counter */
tailcall_invoke:
	stp x29, x30, [sp, #-32]!
	str x26, [sp, #16]
	str x4, [sp, #24]
	mov x29, sp
	mov x9, x0
	mov x26, x3
	mov x0, #0
	blr x9
	ldr x4, [sp, #24]
	str x26, [x4]
	ldr x26, [sp, #16]
	ldp x29, x30, [sp], #32
	ret
.size tailcall_invoke, .-tailcall_invoke
.section .note.GNU-stack,"",%progbits
