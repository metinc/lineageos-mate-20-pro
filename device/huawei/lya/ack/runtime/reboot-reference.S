/* SPDX-License-Identifier: Apache-2.0 */
/* Normal reboot for the native diagnostic environment, which has no reboot
 * applet. Call only after independently verifying the restored partitions. */
.global _start
_start:
    mov x8, #81              /* sync */
    svc #0
    movz x0, #0xdead
    movk x0, #0xfee1, lsl #16
    movz x1, #0x1969
    movk x1, #0x2812, lsl #16
    movz x2, #0x4567
    movk x2, #0x0123, lsl #16 /* LINUX_REBOOT_CMD_RESTART */
    mov x3, #0
    mov x8, #142             /* reboot */
    svc #0
    mov x0, #1
    mov x8, #93              /* exit */
    svc #0
