/* QEMU 'none' reset starts at EL3. Enter a non-secure MMU-off EL1/EL2.
 * Test scaffold only, never included in the phone image.
 */
.text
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
    mov x0, #BOOT_PSTATE
    msr spsr_el3, x0
    mov x0, #0x80000
    msr elr_el3, x0
    mov x0, xzr
    mov x1, xzr
    mov x2, xzr
    mov x3, xzr
    eret
