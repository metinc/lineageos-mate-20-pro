/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_COMMAND_AUTH_H
#define LYA_TRUSTEDCORE_COMMAND_AUTH_H
#include "lya-trustedcore-session.h"

#define LYA_TC_TOKEN_BYTES 42U
#define LYA_TC_TOKEN_UNSYNCED 0x55U
#define LYA_TC_TOKEN_SYNCED 0xaaU
/* One caller-serialized, kernel-owned view of a pinned command/session.
 * The caller authorizes the file/session/agent, pins the exact UUID/token
 * allocations, and synchronizes caches before constructing this view.
 * The firmware must never supply pointers used to construct it. No physical
 * address is converted to a pointer here. KEYS_READY alone is not authority.
 * Keep session and buffers alive and serialize a session across timestamp,
 * checksum, submission, pending/resume and response processing. Invoke at the
 * ring's timestamp/checksum hooks AFTER event_nr is assigned, not before.
 */
struct lya_tc_auth {
	const struct lya_tc_session *session;
	const __u8 *uuid; /* pinned 17-byte global-prefix + UUID */
	__u8 *token; /* pinned 42-byte token, kernel-private mapping */
	__u64 uuid_phys, token_phys;
	__u32 dev_file_id, context_id;
	unsigned int uuid_bytes, token_bytes;
};
int lya_tc_auth_timestamp(void *, struct lya_tc_command *);
int lya_tc_auth_checksum(void *, struct lya_tc_command *);
/* Verify is only the vendor command-checksum stage. Identity/slot/payload
 * bounds checks must precede it, including all checksum-exempt replies.
 * The original calls it only on ret_val==0; this helper rejects other replies.
 */
int lya_tc_auth_verify(const struct lya_tc_auth *, const struct lya_tc_command *);
/* Apply only to a copied/cache-synchronized response token after verified
 * command ownership. 0xaa means already synchronized (success). Invalid flags
 * fail without mutation; the vendor caller ignored its helper's error return.
 */
int lya_tc_auth_sync(const struct lya_tc_auth *, const struct lya_tc_command *);
#endif
