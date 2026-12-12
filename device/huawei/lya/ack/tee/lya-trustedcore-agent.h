/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_AGENT_H
#define LYA_TRUSTEDCORE_AGENT_H
#include <linux/wait.h>
#include "lya-trustedcore-mailbox.h"

#define LYA_TC_AGENT_MAX 32U
#define LYA_TC_AGENT_FS 0x46536673U
#define LYA_TC_AGENT_MISC 0x4d495343U
#define LYA_TC_AGENT_SOCKET 0x69e85664U
#define LYA_TC_AGENT_RPMB 0x4abe6198U
#define LYA_TC_AGENT_TUI 0x54554944U
enum lya_tc_agent_action { LYA_TC_AGENT_REGISTER, LYA_TC_AGENT_WAIT, LYA_TC_AGENT_RESPOND, LYA_TC_AGENT_UNREGISTER };
enum lya_tc_agent_phase {
	LYA_TC_AGENT_NEW, LYA_TC_AGENT_REGISTERING, LYA_TC_AGENT_IDLE, LYA_TC_AGENT_INCOMING,
	LYA_TC_AGENT_REQUESTED, LYA_TC_AGENT_CLAIMED, LYA_TC_AGENT_RESPONDING,
	LYA_TC_AGENT_RESPONDED, LYA_TC_AGENT_UNREGISTERING, LYA_TC_AGENT_DEAD, LYA_TC_AGENT_POISONED,
};
struct lya_tc_agent_io {
	void *context;
	/* Real credential/file-owner policy, not an authorization stub. Owner is
	 * an opaque pinned kernel identity, never a userspace-supplied credential.
	 */
	int (*authorize)(void *, __u64 owner, __u32 id, enum lya_tc_agent_action);
	int (*verify_request)(void *, __u64 owner, __u32 id, const struct lya_tc_command *);
	int (*sync)(void *, const struct lya_tc_mailbox_handle *, bool to_secure);
	/* Zero only after a verified terminal registration/unregistration success. */
	int (*submit)(void *, const struct lya_tc_command *);
	void (*fault)(void *, int);
};
struct lya_tc_agent {
	struct mutex lock, work_lock;
	wait_queue_head_t request_wq, response_wq;
	enum lya_tc_agent_phase phase;
	__u32 id, bytes;
	__u64 owner, sequence;
	struct lya_tc_mailbox_handle buffer, descriptor;
	struct lya_tc_command request;
	bool waiting;
	unsigned int rpc_users;
};
/* Zero-initialized heap/static boot-lifetime service, too large for stack.
 * No locks may be held by the caller across these calls. In particular do
 * not hold pool.lock or a transport-wide lock needed by agent/IRQ workers.
 * No userspace ioctl/mmap interface or default permission backend is installed.
 */
struct lya_tc_agents {
	struct mutex lock;
	struct lya_tc_mailbox_native *pool;
	struct lya_tc_agent_io io;
	struct lya_tc_agent agents[LYA_TC_AGENT_MAX];
	bool initialized, poisoned;
};
int lya_tc_agents_init(struct lya_tc_agents *, struct lya_tc_mailbox_native *, const struct lya_tc_agent_io *);
int lya_tc_agent_register(struct lya_tc_agents *, __u64 owner, __u32 id,
		const struct lya_tc_mailbox_handle *, unsigned int bytes);
int lya_tc_agent_process(struct lya_tc_agents *, const struct lya_tc_command *, unsigned int timeout_ms);
int lya_tc_agent_wait(struct lya_tc_agents *, __u64 owner, __u32 id, unsigned int timeout_ms, __u64 *ticket);
int lya_tc_agent_respond(struct lya_tc_agents *, __u64 owner, __u32 id, __u64 ticket);
int lya_tc_agent_unregister(struct lya_tc_agents *, __u64 owner, __u32 id);
void lya_tc_agents_poison(struct lya_tc_agents *, int error);
/* The private ticket binds a response to the claimed request. A future legacy
 * ioctl wrapper must retain it in the file context, not expose raw commands or
 * physical addresses. Registered buffers stay pinned; unregister success only
 * returns firmware ownership, not permission to free a still-mapped VMA.
 */
#endif
