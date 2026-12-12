/* QEMU's GDB XML omits these immutable IDs. Read them before kernel entry. */
.text
.global _start
_start:
    mrs x9, MIDR_EL1
    mrs x10, MPIDR_EL1
1:  b 1b

/* GDB does not implement writes to these system registers in this QEMU.
 * Test-only RAM fixture; call only with MMU off and x10.M=0.
 */
.balign 4096
    msr SCTLR_EL1, x10
    isb
    msr VBAR_EL1, x9
    isb
2:  b 2b
