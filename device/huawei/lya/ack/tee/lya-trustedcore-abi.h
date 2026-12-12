/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_ABI_H
#define LYA_TRUSTEDCORE_ABI_H

#include <linux/types.h>

/*
 * Kirin980 TrustedCore wire format, not the upstream OP-TEE protocol.
 * Derived from Huawei's teek_ns_client.h and smc_smp.c with TEE_SMP,
 * SECURITY_AUTH_ENHANCE and TEE_CFC_ABI enabled. The original Makefile
 * enables TEE_SMP; the reference running config enables TEE_CFC_ABI.
 *
 * Authentication and CFC fields are firmware ABI, not optional padding.
 * In particular, started and chksum are deliberately unaligned. Do not
 * replace the packed format with native pointers, bools or bitmap types.
 * No private session material is exposed by these type declarations.
 */
#if __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "LYA TrustedCore wire format requires little endian"
#endif

#define LYA_TC_MAX_COMMANDS 19
#define LYA_TC_QUEUE_ALLOCATION_SIZE 4096

struct lya_tc_command {
	__u32 uuid_phys;
	__u32 uuid_h_phys;
	__u32 cmd_id;
	__u32 dev_file_id;
	__u32 context_id;
	__u32 agent_id;
	__u32 operation_phys;
	__u32 operation_h_phys;
	__u32 login_method;
	__u32 login_data_phy;
	__u32 login_data_h_addr;
	__u32 login_data_len;
	__u32 err_origin;
	__u32 ret_val;
	__u32 event_nr;
	__u32 remap;
	__u32 uid;
	__u32 ca_pid;
	__u32 token_phys;
	__u32 token_h_phys;
	__u32 pid;
	__u32 params_phys;
	__u32 params_h_phys;
	__u32 eventindex;
	__u32 real_pid;
	__u8 started;
	__u32 chksum;
} __attribute__((packed));

/* ARM64 DECLARE_BITMAP(..., 19) occupies one 64-bit word in the vendor ABI. */
struct lya_tc_queue {
	__u64 in_bitmap;
	__u64 doing_bitmap;
	__u64 out_bitmap;
	__u32 smc_lock;
	__u32 last_in;
	struct lya_tc_command in[LYA_TC_MAX_COMMANDS];
	__u32 last_out;
	struct lya_tc_command out[LYA_TC_MAX_COMMANDS];
} __attribute__((packed));

_Static_assert(sizeof(struct lya_tc_command) == 105, "TrustedCore command ABI");
_Static_assert(__builtin_offsetof(struct lya_tc_command, real_pid) == 96,
	       "TrustedCore CFC ABI");
_Static_assert(__builtin_offsetof(struct lya_tc_command, started) == 100,
	       "TrustedCore started ABI");
_Static_assert(__builtin_offsetof(struct lya_tc_command, chksum) == 101,
	       "TrustedCore authenticated checksum ABI");
_Static_assert(__builtin_offsetof(struct lya_tc_queue, in) == 32,
	       "TrustedCore input queue ABI");
_Static_assert(__builtin_offsetof(struct lya_tc_queue, out) == 2031,
	       "TrustedCore output queue ABI");
_Static_assert(sizeof(struct lya_tc_queue) == 4026, "TrustedCore queue ABI");
_Static_assert(sizeof(struct lya_tc_queue) <= LYA_TC_QUEUE_ALLOCATION_SIZE,
	       "TrustedCore queue allocation too small");

#endif
