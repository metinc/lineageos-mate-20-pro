/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_AUTH_H
#define LYA_TRUSTEDCORE_AUTH_H

#include <linux/crc32.h>
#include <linux/errno.h>
#include "lya-trustedcore-abi.h"

/*
 * Wire primitives from security_auth_enhance.c. The transport must first
 * obtain the correct live session and perform the original timestamp/token
 * checks. These helpers neither look up sessions nor authorize a command.
 * Global/agent command handling belongs to that higher-level protocol.
 */
static inline __u32 lya_tc_command_crc(const struct lya_tc_command *cmd)
{
	/* Huawei uses seed 0 and no initial/final inversion, not zlib defaults. */
	return crc32_le(0, cmd, __builtin_offsetof(struct lya_tc_command, chksum));
}

static inline void lya_tc_scramble_operation(struct lya_tc_command *cmd,
					    __u32 scrambler)
{
	if (!cmd)
		return;
	if (cmd->operation_phys || cmd->operation_h_phys) {
		cmd->operation_phys ^= scrambler;
		cmd->operation_h_phys ^= scrambler;
	}
	cmd->pid ^= scrambler;
	cmd->real_pid ^= scrambler;
}

static inline int lya_tc_prepare_invoke_wire(struct lya_tc_command *cmd,
					   __u32 checksum_scrambler,
					   __u32 operation_scrambler)
{
	if (!cmd)
		return -EINVAL;
	/* Match Huawei's order: checksum the plain command, then scramble it. */
	cmd->chksum = 0;
	cmd->chksum = lya_tc_command_crc(cmd) ^ checksum_scrambler;
	lya_tc_scramble_operation(cmd, operation_scrambler);
	return 0;
}

static inline bool lya_tc_verify_invoke_wire(const struct lya_tc_command *cmd,
					    __u32 checksum_scrambler)
{
	return cmd && ((lya_tc_command_crc(cmd) ^ checksum_scrambler) == cmd->chksum);
}

#endif
