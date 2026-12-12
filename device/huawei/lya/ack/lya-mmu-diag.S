/* SPDX-License-Identifier: GPL-2.0-only */
/* Diagnostic single-CPU identity-map phase only. Never used after init.
 * The fatal handler cannot diagnose EL2/EL3 traps or an inaccessible vector.
 */
.section .text,"ax"
.balign 2048
.global lya_diag_vectors
lya_diag_vectors:
.irp slot,0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15
    mov x27, #\slot
    b lya_diag_exception
    .balign 128
.endr

/* Format x20 as 16 hexadecimal digits after label x21; render row x19.
 * x19..x30 and SP are preserved. All callers run with MMU/D-cache off.
 */
.global lya_diag_value
lya_diag_value:
    mov x15, #0
    b .Lformat_value
.global lya_diag_pair
lya_diag_pair:
    mov x15, #1
.Lformat_value:
    stp x29, x30, [sp, #-96]!
    str x15, [sp, #16]
    add x16, sp, #32
    mov x4, x21
    mov x6, #0
    mov x11, #31
    mov x12, #14
    cmp x15, #0
    csel x11, x11, x12, eq
1:  ldrb w5, [x4], #1
    cbz w5, 2f
    strb w5, [x16, x6]
    add x6, x6, #1
    cmp x6, x11
    b.lo 1b
2:  mov x7, x20
    mov x8, #16
3:  lsr x5, x7, #60
    add w9, w5, #48
    add w10, w5, #87
    cmp w5, #9
    csel w5, w9, w10, ls
    strb w5, [x16, x6]
    add x6, x6, #1
    lsl x7, x7, #4
    subs x8, x8, #1
    b.ne 3b
    ldr x15, [sp, #16]
    cbz x15, 5f
    str xzr, [sp, #16]
    mov w5, #62 /* requested>readback */
    strb w5, [x16, x6]
    add x6, x6, #1
    mov x7, x24
    mov x8, #16
    b 3b
5:  strb wzr, [x16, x6]
    mov w4, w19
    mrs x18, nzcv
    adr x17, 4f
    b lya_entry_text
4:  ldp x29, x30, [sp], #96
    ret

.macro diag_value row, label
    mov x19, #\row
    adrp x21, \label
    add x21, x21, :lo12:\label
    bl lya_diag_value
.endm

/* Called immediately before SCTLR activation with x0 = requested SCTLR.
 * Preserve the live boot registers, LR, SP and NZCV, including x18.
 */
.global lya_diag_mmu_registers
lya_diag_mmu_registers:
    stp x0, x1, [sp, #-144]!
    stp x2, x3, [sp, #16]
    stp x18, x19, [sp, #32]
    stp x20, x21, [sp, #48]
    stp x22, x23, [sp, #64]
    stp x24, x25, [sp, #80]
    stp x26, x27, [sp, #96]
    stp x28, x29, [sp, #112]
    mrs x9, nzcv
    stp x30, x9, [sp, #128]
    mov x20, x0
    diag_value 12, .Lpre_next
    mrs x20, sctlr_el1
    diag_value 13, .Lpre_sctlr
    mrs x20, tcr_el1
    diag_value 14, .Lpre_tcr
    mrs x20, ttbr0_el1
    diag_value 15, .Lpre_ttbr0
    mrs x20, ttbr1_el1
    diag_value 16, .Lpre_ttbr1
    mrs x20, mair_el1
    diag_value 17, .Lpre_mair
    mrs x20, vbar_el1
    diag_value 18, .Lpre_vbar
    mrs x20, id_aa64mmfr0_el1
    diag_value 19, .Lpre_mmfr0
#ifdef CONFIG_HUAWEI_LYA_MMU_PROBE
    ldr x0, [sp]
    bl lya_diag_control_probe /* terminal: never enables MMU */
#endif
    ldp x30, x9, [sp, #128]
    msr nzcv, x9
    ldp x2, x3, [sp, #16]
    ldp x18, x19, [sp, #32]
    ldp x20, x21, [sp, #48]
    ldp x22, x23, [sp, #64]
    ldp x24, x25, [sp, #80]
    ldp x26, x27, [sp, #96]
    ldp x28, x29, [sp, #112]
    ldp x0, x1, [sp], #144
    ret

#ifdef CONFIG_HUAWEI_LYA_MMU_PROBE
.macro probe_tcr row, label, operand=x10
    mov x19, #\row
    adrp x21, \label
    add x21, x21, :lo12:\label
    mov \operand, x20
    msr tcr_el1, \operand
    isb
    mrs x24, tcr_el1
    bl lya_diag_pair
.endm
.macro probe_sctlr row, label, operand=x10
    /* A hard invariant: none of these probes may enable MMU or D-cache. */
    bic x20, x20, #1
    bic x20, x20, #4
    mov x19, #\row
    adrp x21, \label
    add x21, x21, :lo12:\label
    mov \operand, x20
    msr sctlr_el1, \operand
    isb
    mrs x24, sctlr_el1
    bl lya_diag_pair
.endm
.global lya_diag_control_probe
lya_diag_control_probe:
    mrs x23, sctlr_el1
    tbnz x23, #0, lya_diag_probe_halt
    tbnz x23, #2, lya_diag_probe_halt
    mrs x22, tcr_el1
    mov x26, x0
    adrp x25, lya_diag_tcr_requested
    ldr x25, [x25, :lo12:lya_diag_tcr_requested]
    mov w4, #31
    adrp x16, .Lprobe_title
    add x16, x16, :lo12:.Lprobe_title
    mrs x18, nzcv
    adr x17, 1f
    b lya_entry_text
1:  mov x20, x25
    probe_tcr 32, .Ltcr_ack16, x16
    mov x20, x25
    probe_tcr 33, .Ltcr_ack10
    mov x20, x25
    bic x20, x20, #(1 << 38) /* TBI1 */
    bic x20, x20, #(1 << 52) /* TBID1 */
    mov x27, x20
    probe_tcr 34, .Ltcr_nomte
    bic x20, x27, #(1 << 39) /* HA */
    bic x20, x20, #(1 << 40) /* HD */
    mov x27, x20
    probe_tcr 35, .Ltcr_noha
    mov x20, x27
    mov x10, #25
    bfi x20, x10, #0, #6
    bfi x20, x10, #16, #6
    probe_tcr 36, .Ltcr_39
    /* Exact legacy flags; keep the ACK-computed IPS for this CPU. */
    movz x27, #0x3519
    movk x27, #0xb559, lsl #16
    movk x27, #0x30, lsl #32
    ubfx x10, x25, #32, #3
    bfi x27, x10, #32, #3
    mov x20, x27
    probe_tcr 37, .Ltcr_old
    mov x20, x27
    mov x10, #16
    bfi x20, x10, #0, #6
    bfi x20, x10, #16, #6
    probe_tcr 38, .Ltcr_48old
    mov x20, x26
    probe_sctlr 39, .Lsctlr_ack
    mov x20, x26
    probe_sctlr 40, .Lsctlr_ack0, x0
    bic x20, x26, #(1 << 57)
    probe_sctlr 41, .Lsctlr_noep
    bic x20, x26, #(1 << 57)
    bic x20, x20, #(1 << 37)
    probe_sctlr 42, .Lsctlr_noit
    movz x20, #0xd918
    movk x20, #0x34f5, lsl #16
    probe_sctlr 43, .Lsctlr_old
    mov x20, x22
    probe_tcr 44, .Ltcr_restore
    mov x20, x23
    probe_sctlr 45, .Lsctlr_restore
    mov w4, #46
    adrp x16, .Lprobe_done
    add x16, x16, :lo12:.Lprobe_done
    mrs x18, nzcv
    adr x17, lya_diag_probe_halt
    b lya_entry_text
.global lya_diag_probe_halt
lya_diag_probe_halt:
    dsb sy
    wfe
    b lya_diag_probe_halt
#endif

.global lya_diag_exception
lya_diag_exception:
    msr daifset, #15
    /* Capture before changing translation; do not touch any stack yet. */
    mrs x19, esr_el1
    mrs x20, elr_el1
    mrs x21, far_el1
    mrs x22, sctlr_el1
    mrs x23, tcr_el1
    mrs x24, ttbr0_el1
    mrs x25, ttbr1_el1
    mrs x26, mair_el1
    mrs x28, vbar_el1
    /* PC is a physical identity address. This is a terminal diagnostic:
     * abandon cached state, never resume Linux, never access storage.
     * Registers retain the fault; output uses only uncached physical RAM.
     */
    bic x0, x22, #1
    bic x0, x0, #4
    dsb sy
    msr sctlr_el1, x0
    isb
    adrp x0, .Lfault_entered
    add x0, x0, :lo12:.Lfault_entered
    ldr x1, [x0]
    cbnz x1, lya_diag_exception_halt
    mov x1, #1
    str x1, [x0]
    adrp x0, .Lfault_stack_end
    add x0, x0, :lo12:.Lfault_stack_end
    mov sp, x0
    stp x19, x20, [sp, #-80]!
    stp x21, x22, [sp, #16]
    stp x23, x24, [sp, #32]
    stp x25, x26, [sp, #48]
    stp x27, x28, [sp, #64]
    mov w4, #20
    adrp x16, .Lfault_title
    add x16, x16, :lo12:.Lfault_title
    mrs x18, nzcv
    adr x17, 1f
    b lya_entry_text
1:  ldr x20, [sp, #64]
    diag_value 21, .Lfault_vector
    ldr x20, [sp]
    diag_value 22, .Lfault_esr
    ldr x20, [sp, #8]
    diag_value 23, .Lfault_elr
    ldr x20, [sp, #16]
    diag_value 24, .Lfault_far
    ldr x20, [sp, #24]
    diag_value 25, .Lfault_sctlr
    ldr x20, [sp, #32]
    diag_value 26, .Lfault_tcr
    ldr x20, [sp, #40]
    diag_value 27, .Lfault_ttbr0
    ldr x20, [sp, #48]
    diag_value 28, .Lfault_ttbr1
    ldr x20, [sp, #56]
    diag_value 29, .Lfault_mair
    ldr x20, [sp, #72]
    diag_value 30, .Lfault_vbar
    dsb sy
.global lya_diag_exception_halt
lya_diag_exception_halt:
    wfe
    b lya_diag_exception_halt

.section .rodata,"a"
.Lpre_next: .asciz "PRE SCTLR NEXT="
.Lpre_sctlr: .asciz "PRE SCTLR NOW ="
.Lpre_tcr: .asciz "PRE TCR      ="
.Lpre_ttbr0: .asciz "PRE TTBR0    ="
.Lpre_ttbr1: .asciz "PRE TTBR1    ="
.Lpre_mair: .asciz "PRE MAIR     ="
.Lpre_vbar: .asciz "PRE VBAR     ="
.Lpre_mmfr0: .asciz "PRE MMFR0    ="
.Lfault_title: .asciz "ACK EARLY EXCEPTION - HALTED"
.Lfault_vector: .asciz "FAULT VECTOR ="
.Lfault_esr: .asciz "FAULT ESR    ="
.Lfault_elr: .asciz "FAULT ELR    ="
.Lfault_far: .asciz "FAULT FAR    ="
.Lfault_sctlr: .asciz "FAULT SCTLR  ="
.Lfault_tcr: .asciz "FAULT TCR    ="
.Lfault_ttbr0: .asciz "FAULT TTBR0  ="
.Lfault_ttbr1: .asciz "FAULT TTBR1  ="
.Lfault_mair: .asciz "FAULT MAIR   ="
.Lfault_vbar: .asciz "FAULT VBAR   ="
#ifdef CONFIG_HUAWEI_LYA_MMU_PROBE
.Lprobe_title: .asciz "CONTROL PROBE: WRITE>READ; MMU STAYS OFF"
.Lprobe_done: .asciz "CONTROL PROBE DONE - MANUAL RETURN"
.Ltcr_ack16: .asciz "TCR A16 ="
.Ltcr_ack10: .asciz "TCR A10 ="
.Ltcr_nomte: .asciz "TCR -MTE="
.Ltcr_noha: .asciz "TCR -HA ="
.Ltcr_39: .asciz "TCR 39  ="
.Ltcr_old: .asciz "TCR OLD ="
.Ltcr_48old: .asciz "TCR 48O ="
.Lsctlr_ack: .asciz "SCT A10 ="
.Lsctlr_ack0: .asciz "SCT A00 ="
.Lsctlr_noep: .asciz "SCT -EP ="
.Lsctlr_noit: .asciz "SCT -IT ="
.Lsctlr_old: .asciz "SCT OLD ="
.Ltcr_restore: .asciz "TCR BACK="
.Lsctlr_restore: .asciz "SCT BACK="
#endif

.section .data,"aw"
.balign 16
.Lfault_entered: .quad 0
.balign 16
.space 512
.Lfault_stack_end:
.global lya_diag_tcr_requested
lya_diag_tcr_requested: .quad 0
