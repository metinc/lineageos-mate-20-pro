/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "lya-trustedcore-abi.h"

#undef static_assert
#define static_assert(expression) _Static_assert(expression, #expression)
#define LYA_TC_TOKEN_BYTES 42

#define TEEC_ERROR_BAD_PARAMETERS ((int)0xffff0006)
#define TEEC_ERROR_COMMUNICATION ((int)0xffff000e)
#define TEEC_ORIGIN_COMMS 2
#define TEEC_PENDING 0xffff2000U
#define GLOBAL_CMD_ID_OPEN_SESSION 2
#define GLOBAL_CMD_ID_GET_SESSION_SECURE_PARAMS 0x16
#define lower_32_bits(x) ((uint32_t)(x))
#define upper_32_bits(x) ((uint32_t)((x) >> 32))
typedef uint64_t phys_addr_t;

struct tc_ns_smc_cmd {
	uint8_t uuid[16];
	bool global_cmd, started;
	uint32_t cmd_id, dev_file_id, context_id, agent_id;
	uint32_t operation_phys, operation_h_phys, login_method;
	uint32_t login_data_phy, login_data_h_addr, login_data_len, err_origin;
	int ret_val;
	uint32_t event_nr, uid, ca_pid, token_phys, token_h_phys, pid;
	uint32_t params_phys, params_h_phys, eventindex;
};

struct mb_cmd_pack {
	uint8_t uuid[17], token[LYA_TC_TOKEN_BYTES];
	uint8_t operation[120], login_data[96], secure_params[112];
};
struct tc_ns_session {
	struct { uint32_t challenge_word, scrambling[3]; } secure_info;
};
struct lya_tc_exchange_buffers {
	const uint8_t *uuid;
	uint8_t *token;
	const uint32_t *scrambling;
	uint64_t uuid_phys, token_phys;
};
enum tc_ns_mailbox_submission {
	TC_NS_MAILBOX_ONCE,
	TC_NS_MAILBOX_START,
	TC_NS_MAILBOX_RESUME,
};
static struct mb_cmd_pack mailbox;
static uint8_t session_params[112];
static int calls, backend_error, secure_result;
static bool quarantined;
static uint8_t expected_prefix;
static uint8_t expected_uuid[16];
static const uint32_t *expected_scrambling;

static phys_addr_t virt_to_phys(const void *ptr)
{
	if (ptr == &mailbox.operation)
		return UINT64_C(0x2abcd0001);
	if (ptr == mailbox.login_data)
		return UINT64_C(0x2abcd0004);
	if (ptr == mailbox.secure_params)
		return UINT64_C(0x3abcd0002);
	if (ptr == session_params)
		return UINT64_C(0x5abcd0002);
	if (ptr == mailbox.token)
		return UINT64_C(0x4abcd0003);
	assert(ptr == mailbox.uuid);
	return UINT64_C(0x1234567890abcdef);
}

static bool mailbox_mempool_quarantined(void)
{
	return quarantined;
}

static void mailbox_mempool_quarantine(void)
{
	quarantined = true;
}

static int lya_tc_exchange_mailbox_command(struct lya_tc_command *wire,
	const struct mb_cmd_pack *pack, const struct lya_tc_exchange_buffers *buffers, bool resume)
{
	assert(pack == &mailbox);
	assert(pack->uuid[0] == expected_prefix);
	assert(memcmp(pack->uuid + 1, expected_uuid, sizeof(expected_uuid)) == 0);
	assert(wire->uuid_phys == 0x90abcdef && wire->uuid_h_phys == 0x12345678);
	assert(buffers->uuid == mailbox.uuid && buffers->uuid_phys == UINT64_C(0x1234567890abcdef));
	assert(buffers->token == mailbox.token && buffers->token_phys == UINT64_C(0x4abcd0003));
	assert(buffers->scrambling == expected_scrambling);
	assert(wire->dev_file_id == 7);
	if (expected_prefix && wire->cmd_id == GLOBAL_CMD_ID_GET_SESSION_SECURE_PARAMS) {
		assert(wire->params_phys == 0xabcd0002 && wire->params_h_phys == 5);
		assert(!wire->operation_phys && !wire->operation_h_phys);
		assert(!wire->login_data_phy && !wire->login_data_h_addr && !wire->login_data_len);
	} else {
		assert(wire->operation_phys == 0xabcd0001 && wire->operation_h_phys == 2);
		assert(wire->login_data_phy == 0xabcd0004 && wire->login_data_h_addr == 2);
		assert(wire->login_data_len == sizeof(mailbox.login_data));
		if (expected_prefix)
			assert(wire->params_phys == 0xabcd0002 && wire->params_h_phys == 3);
		else
			assert(!wire->params_phys && !wire->params_h_phys);
	}
	assert(wire->token_phys == 0xabcd0003 && wire->token_h_phys == 4);
	assert(wire->ca_pid == 37 && wire->real_pid == 37);
	assert(wire->remap == 0 && wire->chksum == 0);
	if (resume)
		assert(wire->event_nr == 12 && wire->context_id == 23);
	calls++;
	wire->cmd_id = 0;
	wire->context_id = 23;
	wire->event_nr = 12;
	wire->eventindex = 999;
	wire->err_origin = 4;
	wire->ret_val = secure_result;
	return backend_error;
}

#include "installed-wire.inc"

int main(void)
{
	struct tc_ns_session session = { .secure_info.challenge_word = 27 };
	struct tc_ns_smc_cmd cmd = {
		.global_cmd = true, .cmd_id = GLOBAL_CMD_ID_OPEN_SESSION,
		.dev_file_id = 7, .ca_pid = 37,
		.operation_phys = 0xabcd0001, .operation_h_phys = 2,
		.login_data_phy = 0xabcd0004, .login_data_h_addr = 2,
		.login_data_len = sizeof(mailbox.login_data),
		.params_phys = 0xabcd0002, .params_h_phys = 3,
		.token_phys = 0xabcd0003, .token_h_phys = 4,
	};
	for (size_t i = 0; i < sizeof(cmd.uuid); i++)
		cmd.uuid[i] = expected_uuid[i] = (uint8_t)(2 * i + 1);

	assert(tc_ns_submit_mailbox_command(NULL, &mailbox, TC_NS_MAILBOX_ONCE) ==
		TEEC_ERROR_BAD_PARAMETERS);
	assert(tc_ns_submit_mailbox_command(&cmd, NULL, TC_NS_MAILBOX_ONCE) ==
		TEEC_ERROR_BAD_PARAMETERS);
	assert(!calls);
	expected_prefix = 1;
	cmd.operation_h_phys++;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_START) ==
	       TEEC_ERROR_COMMUNICATION);
	cmd.operation_h_phys--;
	cmd.login_data_len++;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_START) ==
	       TEEC_ERROR_COMMUNICATION);
	cmd.login_data_len--;
	cmd.params_h_phys++;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_START) ==
	       TEEC_ERROR_COMMUNICATION);
	cmd.params_h_phys--;
	assert(!calls && !quarantined);
	cmd.ret_val = 0;
	secure_result = TEEC_PENDING;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_START) == (int)TEEC_PENDING);
	assert(cmd.context_id == 23 && cmd.event_nr == 12 && cmd.cmd_id == GLOBAL_CMD_ID_OPEN_SESSION);
	memset(cmd.uuid, 0, sizeof(cmd.uuid));

	secure_result = 0;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_RESUME) == 0);
	assert(cmd.eventindex == 999 && calls == 2);
	assert(memcmp(mailbox.uuid + 1, expected_uuid, sizeof(expected_uuid)) == 0);

	memcpy(cmd.uuid, expected_uuid, sizeof(expected_uuid));
	cmd.global_cmd = expected_prefix = 0;
	cmd.cmd_id = GLOBAL_CMD_ID_GET_SESSION_SECURE_PARAMS;
	cmd.params_phys = cmd.params_h_phys = 0;
	cmd.context_id = 56;
	expected_scrambling = session.secure_info.scrambling;
	backend_error = -EIO;
	assert(tc_ns_submit_client_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_ONCE, &session) ==
		TEEC_ERROR_COMMUNICATION);
	assert(cmd.err_origin == TEEC_ORIGIN_COMMS && cmd.context_id == 56 && calls == 3);
	assert(!quarantined);

	backend_error = -EOWNERDEAD;
	assert(tc_ns_submit_client_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_START, &session) ==
		TEEC_ERROR_COMMUNICATION);
	assert(quarantined && calls == 4);
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_RESUME) ==
		TEEC_ERROR_COMMUNICATION);
	assert(calls == 4);

	quarantined = false;
	expected_scrambling = NULL;
	backend_error = 0;
	secure_result = TEEC_PENDING;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_ONCE) ==
		TEEC_ERROR_COMMUNICATION);
	assert(quarantined && calls == 5);

	quarantined = false;
	secure_result = 0;
	cmd.operation_h_phys++;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_RESUME) ==
	       TEEC_ERROR_COMMUNICATION);
	assert(quarantined && calls == 5);

	quarantined = false;
	cmd.global_cmd = expected_prefix = 1;
	cmd.operation_phys = cmd.operation_h_phys = 0;
	cmd.login_data_phy = cmd.login_data_h_addr = cmd.login_data_len = 0;
	cmd.params_phys = 0xabcd0002;
	cmd.params_h_phys = 5;
	assert(tc_ns_submit_mailbox_command(&cmd, &mailbox, TC_NS_MAILBOX_ONCE) ==
	       TEEC_ERROR_COMMUNICATION);
	assert(tc_ns_submit_session_params_command(&cmd, &mailbox, mailbox.secure_params) ==
	       TEEC_ERROR_COMMUNICATION);
	assert(!tc_ns_submit_session_params_command(&cmd, &mailbox, session_params));
	assert(!quarantined && calls == 6);
	puts("TRUSTEDCORE_INSTALLED_WIRE_VERIFIED");
	return 0;
}
