/* Emulator scaffold only, never included in the phone kernel. */
.section .text.boot, "ax"
.global _start
_start:
    mov x0, #0x501
    msr scr_el3, x0
    mov x0, #0x80000000
    msr hcr_el2, x0
    mrs x0, sctlr_el1
    bic x0, x0, #1
    bic x0, x0, #4
    msr sctlr_el1, x0
    ldr x0, =stack_end
    msr sp_el1, x0
    mov x0, #0x3c5
    msr spsr_el3, x0
    adr x0, el1_entry
    msr elr_el3, x0
    eret
el1_entry:
    mrs x0, CurrentEL
    cmp x0, #4
    b.ne failed
    ldr x18, =scs_start
    ldr x19, =cases
    mov x20, #3
next_case:
    ldp x21, x22, [x19], #16
    mov x0, x21
    mov x1, x22
    bl marker_fixture
    eor x23, x21, x22
    cmp x0, x23
    b.ne failed
    mrs x0, contextidr_el1
    cmp x0, x22
    b.ne failed
    ldr x0, =scs_start
    cmp x18, x0
    b.ne failed
    subs x20, x20, #1
    b.ne next_case
    ldr x1, =pass_text
    mov x0, #4
    hlt #0xf000
    ldr x1, =pass_exit
    b finish
failed:
    ldr x1, =fail_text
    mov x0, #4
    hlt #0xf000
    ldr x1, =fail_exit
finish:
    mov x0, #0x20
    hlt #0xf000
    b finish
.section .rodata
.balign 8
cases:
    .quad 0, 0
    .quad 0x89abcdef, 0x1234
    .quad 0xffffffffffffffff, 0x7fffffff
pass_exit: .quad 0x20026, 0
fail_exit: .quad 0x20026, 1
pass_text: .asciz "CFC_MARKERS_PASS\n"
fail_text: .asciz "CFC_MARKERS_FAIL\n"
.section .bss
.balign 16
scs_start: .space 4096
stack: .space 16384
stack_end:
