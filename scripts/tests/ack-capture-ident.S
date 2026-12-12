/* Test-only CPU-ID reads and real SCTLR writes (GDB writes are ignored). */
.text
.global _start
_start:
    mrs x9, MIDR_EL1
    mrs x10, MPIDR_EL1
1:  b 1b

.balign 16
.global test_write_sctlr
test_write_sctlr:
    msr SCTLR_EL1, x9
    isb
2:  b 2b
