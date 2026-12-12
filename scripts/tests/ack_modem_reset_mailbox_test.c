// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
#define __iomem
#define BIT(bit) (1U << (bit))
#define LYA_UV_IPC_LOCK 0xa00
#define LYA_UV_IPC_KEY 0x1acce551U
#define LYA_UV_AP 1U
#define LYA_UV_IDLE 0x10U
#define LYA_UV_ACK 0x80U
enum { LYA_MODEM_MAILBOX_LPM3, LYA_MODEM_MAILBOX_HIFI };

static u32 registers[0x1000 / sizeof(u32)];
static u32 *route_base;
static unsigned int writes, triggers, key_writes, release_count, polls;
static unsigned int poll_budget;
static u32 expected_dest, expected_header, expected_request, expected_reply;
static bool acknowledge, unlock_fails, claim_lost;

static u32 readl(const u32 *reg) { return *reg; }
static void udelay(unsigned int delay) { assert(delay == 10); }
static void writel(u32 value, u32 *addr);
static void peer_service(void);

#define readl_poll_timeout(addr, value, condition, delay, timeout) ({ \
	assert((delay) == 100 && (timeout) == poll_budget); \
	peer_service(); \
	(value) = readl(addr); \
	(condition) ? 0 : -ETIMEDOUT; \
})

#include "mailbox-core.inc"

#define CHANNEL_REGISTER(offset) route_base[(offset) / sizeof(u32)]

static void writel(u32 value, u32 *addr)
{
	unsigned long offset;
	writes++;
	if (addr == &registers[LYA_UV_IPC_LOCK / sizeof(u32)]) {
		assert(value == LYA_UV_IPC_KEY);
		key_writes++;
		*addr = unlock_fails ? 1 : 0;
		return;
	}
	offset = (unsigned long)addr - (unsigned long)route_base;
	assert(offset < MBOX_STRIDE);
	if (offset == MBOX_SOURCE) {
		assert(value == LYA_UV_AP);
		if (CHANNEL_REGISTER(MBOX_MODE) == LYA_UV_ACK) {
			for (unsigned int i = 0; i < MBOX_WORDS; i++)
				assert(!CHANNEL_REGISTER(MBOX_DATA + sizeof(u32) * i));
			assert(CHANNEL_REGISTER(MBOX_IRQ_CLEAR) == LYA_UV_AP);
			assert(CHANNEL_REGISTER(MBOX_IRQ_MASK) == UINT32_MAX);
			CHANNEL_REGISTER(MBOX_MODE) = LYA_UV_IDLE;
			*addr = 0;
			release_count++;
			return;
		}
		assert(CHANNEL_REGISTER(MBOX_MODE) == LYA_UV_IDLE);
		if (claim_lost)
			return;
	}
	if (offset == MBOX_SEND) {
		assert(value == LYA_UV_AP);
		assert(CHANNEL_REGISTER(MBOX_SOURCE) == LYA_UV_AP);
		assert(CHANNEL_REGISTER(MBOX_DESTINATION) == expected_dest);
		assert(CHANNEL_REGISTER(MBOX_IRQ_MASK) == ~expected_dest);
		assert(CHANNEL_REGISTER(MBOX_MODE) == 0);
		assert(CHANNEL_REGISTER(MBOX_DATA) == expected_header);
		assert(CHANNEL_REGISTER(MBOX_DATA + 4) == expected_request);
		CHANNEL_REGISTER(MBOX_MODE) = 0x40;
		triggers++;
	}
	*addr = value;
}

static void peer_service(void)
{
	assert(CHANNEL_REGISTER(MBOX_MODE) == 0x40);
	polls++;
	if (!acknowledge)
		return;
	CHANNEL_REGISTER(MBOX_DATA + 4) = expected_reply;
	CHANNEL_REGISTER(MBOX_MODE) = LYA_UV_ACK;
}

static const struct lya_modem_mailbox *select_route(unsigned int route)
{
	unsigned int channel = route == LYA_MODEM_MAILBOX_LPM3 ? 16 : 29;
	route_base = registers + (channel * MBOX_STRIDE / sizeof(u32));
	CHANNEL_REGISTER(MBOX_MODE) = LYA_UV_IDLE;
	expected_dest = route == LYA_MODEM_MAILBOX_LPM3 ? BIT(3) : BIT(4);
	expected_header = route == LYA_MODEM_MAILBOX_LPM3 ? 0x90300 : 0x2000;
	expected_request = route == LYA_MODEM_MAILBOX_LPM3 ? 0x10002 : 0xdde1;
	poll_budget = route == LYA_MODEM_MAILBOX_LPM3 ? 300000 : 5000000;
	expected_reply = 0x1234;
	acknowledge = true;
	return &lya_modem_routes[route];
}

int main(void)
{
	const struct lya_modem_mailbox *route;
	u32 reply, avs[16];

	memset(avs, 0x55, sizeof(avs));
	memcpy(registers + 13 * 16, avs, sizeof(avs));
	for (unsigned int i = 0; i < 2; i++) {
		route = select_route(i);
		reply = 0;
		assert(lya_modem_mailbox_send(registers, route, expected_request, &reply) == 0);
		assert(reply == expected_reply);
	}
	assert(release_count == 2 && triggers == 2 && polls == 2);

	route = select_route(LYA_MODEM_MAILBOX_LPM3);
	writes = 0;
	CHANNEL_REGISTER(MBOX_MODE) = LYA_UV_ACK;
	CHANNEL_REGISTER(MBOX_SOURCE) = BIT(1);
	assert(lya_modem_mailbox_send(registers, route, expected_request, &reply) == -EBUSY);
	assert(!writes);

	CHANNEL_REGISTER(MBOX_MODE) = LYA_UV_IDLE;
	CHANNEL_REGISTER(MBOX_SOURCE) = 0;
	unlock_fails = true;
	key_writes = 0;
	assert(lya_modem_mailbox_send(registers, route, expected_request, &reply) == -EIO);
	assert(writes == 3 && key_writes == 3 && triggers == 2);
	unlock_fails = false;
	claim_lost = true;
	assert(lya_modem_mailbox_send(registers, route, expected_request, &reply) == -EBUSY);
	assert(triggers == 2);
	claim_lost = false;

	acknowledge = false;
	reply = 0x6789;
	assert(lya_modem_mailbox_send(registers, route, expected_request, &reply) == -ETIMEDOUT);
	assert(triggers == 3 && release_count == 2 && reply == 0x6789);
	assert(CHANNEL_REGISTER(MBOX_MODE) == 0x40 && CHANNEL_REGISTER(MBOX_SOURCE) == LYA_UV_AP);
	writes = 0;
	assert(lya_modem_mailbox_send(registers, route, expected_request, &reply) == -EBUSY);
	assert(!writes && reply == 0x6789);

	CHANNEL_REGISTER(MBOX_MODE) = LYA_UV_ACK;
	CHANNEL_REGISTER(MBOX_DATA + 4) = 0xdead;
	acknowledge = true;
	assert(lya_modem_mailbox_send(registers, route, expected_request, &reply) == 0);
	assert(triggers == 4 && release_count == 4 && reply == expected_reply);
	assert(!memcmp(registers + 13 * 16, avs, sizeof(avs)));
	puts("Both manual reset routes, ACK cleanup, foreign ownership, timeout and AVS isolation passed");
	return 0;
}
