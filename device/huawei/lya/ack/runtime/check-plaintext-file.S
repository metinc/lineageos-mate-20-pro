/* SPDX-License-Identifier: Apache-2.0 */
/* Read-only fscrypt policy check. Exit 0 only for ENODATA; path is argv[1]. */
.text
.global _start
_start:
	ldr x0, [sp]
	cmp x0, #2
	b.ne error
	ldr x1, [sp, #16]
	mov x0, #-100                  /* AT_FDCWD */
	mov x2, #0xa0000               /* O_NOFOLLOW | O_CLOEXEC | O_RDONLY */
	mov x3, #0
	mov x8, #56                    /* openat */
	svc #0
	cmp x0, #0
	b.lt error
	mov x19, x0
	sub sp, sp, #32
	stp xzr, xzr, [sp]
	mov x0, x19
	mov w1, #0x6615
	movk w1, #0x400c, lsl #16      /* FS_IOC_GET_ENCRYPTION_POLICY */
	mov x2, sp
	mov x8, #29                    /* ioctl */
	svc #0
	cmn x0, #61                    /* -ENODATA */
	cset x20, ne
	mov x0, x19
	mov x8, #57                    /* close */
	svc #0
	mov x0, x20
	b exit
error:
	mov x0, #2
exit:
	mov x8, #94                    /* exit_group */
	svc #0
	b exit
