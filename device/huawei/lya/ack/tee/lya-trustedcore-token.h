/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_TOKEN_H
#define LYA_TRUSTEDCORE_TOKEN_H
#include <linux/mutex.h>
#include "lya-trustedcore-command-auth.h"
#define LYA_TC_TOKEN_CLIENT_BYTES 24U
enum lya_tc_token_phase { LYA_TC_TOKEN_IDLE, LYA_TC_TOKEN_PREPARED, LYA_TC_TOKEN_PUBLISHED,
	LYA_TC_TOKEN_PENDING, LYA_TC_TOKEN_POISONED };
struct lya_tc_token_io {
	void *context;
	/* Already-authorized/pinned file context; real copies, no userspace pointers
	 * or caller credentials are accepted through this API. May sleep. */
	int (*read_client)(void *, __u8 *, unsigned int);
	int (*write_client)(void *, const __u8 *, unsigned int);
	void (*fault)(void *, int);
};
/* One zero-initialized boot-lifetime session owner. The caller keeps the
 * session, file context, UUID and mailbox pinned and caches synchronized.
 * API locks do not replace the enclosing TA-session command serialization.
 * No callback may reenter this owner; fault runs outside its mutex.
 * No ioctl, credential backend, firmware call or automatic registration.
 */
struct lya_tc_token {
	struct mutex lock;
	struct lya_tc_token_io io;
	struct lya_tc_auth auth;
	struct lya_tc_command request;
	__u8 persistent[LYA_TC_TOKEN_BYTES], rollback[LYA_TC_TOKEN_BYTES], uuid[17];
	enum lya_tc_token_phase phase, origin;
	bool initialized, bound;
};
int lya_tc_token_init(struct lya_tc_token *, const struct lya_tc_token_io *);
/* Caller owns this private command. On abort discard/rebuild it. pid is the
 * actual submitting tgid; kernel_api/login_setup come from the kernel file.
 * Both flag bytes are explicit: never copy beyond the one-byte kernel_api.
 */
int lya_tc_token_prepare(struct lya_tc_token *, const struct lya_tc_auth *,
		struct lya_tc_command *, __u32 pid, __u8 kernel_api, __u8 login_setup);
/* Before the ring can expose the command. There is no abort after this call. */
int lya_tc_token_publish(struct lya_tc_token *);
/* Only after proving the command was never published, including auth failure. */
int lya_tc_token_abort(struct lya_tc_token *);
/* Identity/slot and cache validation of the reply MUST precede this call,
 * even on errors/pending/global commands. No response-derived pointer is used.
 * Keep all buffers firmware-owned across pending until terminal verification.
 */
int lya_tc_token_receive(struct lya_tc_token *, const struct lya_tc_command *);
int lya_tc_token_resume(struct lya_tc_token *);
#endif
