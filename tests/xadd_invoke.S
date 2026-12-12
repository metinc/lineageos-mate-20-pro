/* Userspace QEMU scaffolding, never part of the production kernel. */
.text
.align 2
.global _start
.type _start, %function
_start:
 bl xadd_test_main
 mov x8, #93
 svc #0
.size _start, .-_start
.global xadd_invoke
.type xadd_invoke, %function
/* x0=fragment entry, x1=13-register in/out array, x2=atomic target.
 * Mapped BPF regs R0..R10,AX and tail_call_cnt are independently saved. */
xadd_invoke:
 stp x19,x20,[sp,#-112]!
 stp x21,x22,[sp,#16]
 stp x23,x24,[sp,#32]
 stp x25,x26,[sp,#48]
 stp x27,x28,[sp,#64]
 stp x29,x30,[sp,#80]
 str x1,[sp,#96]
 mov x16,x0
 mov x17,x1
 mov x10,x2
 mov x11,#0xbad
 ldr x7,[x17,#0]
 ldp x0,x1,[x17,#8]
 ldp x2,x3,[x17,#24]
 ldr x4,[x17,#40]
 ldp x19,x20,[x17,#48]
 ldp x21,x22,[x17,#64]
 ldr x25,[x17,#80]
 ldr x9,[x17,#88]
 ldr x26,[x17,#96]
 clrex
 blr x16
 ldr x17,[sp,#96]
 str x7,[x17,#0]
 stp x0,x1,[x17,#8]
 stp x2,x3,[x17,#24]
 str x4,[x17,#40]
 stp x19,x20,[x17,#48]
 stp x21,x22,[x17,#64]
 str x25,[x17,#80]
 str x9,[x17,#88]
 str x26,[x17,#96]
 ldp x19,x20,[sp,#0]
 ldp x21,x22,[sp,#16]
 ldp x23,x24,[sp,#32]
 ldp x25,x26,[sp,#48]
 ldp x27,x28,[sp,#64]
 ldp x29,x30,[sp,#80]
 add sp,sp,#112
 ret
.size xadd_invoke, .-xadd_invoke
.section .note.GNU-stack,"",%progbits
