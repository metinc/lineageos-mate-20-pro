/* Open/close the PF_KEY socket used by Android synchronizeKernelRCU().
 * No key messages are sent. Require UID 0 and no command arguments.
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
 mov x0, #15
 mov x1, #3
 movk x1, #8, lsl #16
 mov x2, #2
 mov x8, #198
 svc #0
 tbnz x0, #63, socket_failed
 mov x8, #57
 svc #0
 cbnz x0, close_failed
 mov x19, #0
 adr x1, success
 mov x2, success_end-success
 b print
socket_failed:
 neg x19, x0
 adr x1, failure
 mov x2, failure_end-failure
 b print
close_failed:
 neg x19, x0
 adr x1, close_failure
 mov x2, close_failure_end-close_failure
print:
 mov x0, #1
 mov x8, #64
 svc #0
 mov x0, x19
 b exit
rejected:
 mov x0, #125
exit:
 mov x8, #93
 svc #0
 brk #0
.section .rodata
success: .ascii "AF_KEY_RCU_SOCKET_CLOSE_OK\n"
success_end:
failure: .ascii "AF_KEY_SOCKET_FAILED\n"
failure_end:
close_failure: .ascii "AF_KEY_CLOSE_FAILED\n"
close_failure_end:
.section .note.GNU-stack,"",%progbits
