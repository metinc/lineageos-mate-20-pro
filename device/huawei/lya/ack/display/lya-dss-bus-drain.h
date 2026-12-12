/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_BUS_DRAIN_H
#define LYA_DSS_BUS_DRAIN_H
#include <linux/errno.h>

/* Kirin 980 PMCTRL DSS NoC bit, shared by the Huawei 4.9/V501 and newer
 * official display power-down paths. The high half is a hardware write mask.
 * The caller must stop new DSS work and exclude every DSS register reader
 * (including its IRQ handler) until the bus has returned to active state.
 */
#define LYA_DSS_IDLE_REQ 0x380U
#define LYA_DSS_IDLE_ACK 0x384U
#define LYA_DSS_IDLE_STATUS 0x388U
#define LYA_DSS_IDLE_BIT 0x2000U
#define LYA_DSS_IDLE_MASK 0x20000000U

struct lya_dss_bus_io {
	void *context;
	unsigned int (*read)(void *context, unsigned int offset);
	void (*write)(void *context, unsigned int offset, unsigned int value);
	void (*delay)(void *context);
};

struct lya_dss_bus_sample {
	unsigned int request, ack, status;
};

struct lya_dss_bus_cycle {
	struct lya_dss_bus_sample idle, active;
};

static inline int lya_dss_bus_wait(const struct lya_dss_bus_io *io,
				 unsigned int expected,
				 struct lya_dss_bus_sample *sample)
{
	unsigned int i;

	for (i = 0; i < 100; i++) {
		sample->request = io->read(io->context, LYA_DSS_IDLE_REQ);
		sample->ack = io->read(io->context, LYA_DSS_IDLE_ACK);
		sample->status = io->read(io->context, LYA_DSS_IDLE_STATUS);
		if ((sample->request & LYA_DSS_IDLE_BIT) == expected &&
		    (sample->ack & LYA_DSS_IDLE_BIT) == expected &&
		    (sample->status & LYA_DSS_IDLE_BIT) == expected)
			return 0;
		io->delay(io->context);
	}
	return -ETIMEDOUT;
}

static inline int lya_dss_bus_drain(const struct lya_dss_bus_io *io,
				  struct lya_dss_bus_cycle *cycle)
{
	unsigned int inherited;
	int enter, leave;

	if (!io || !io->read || !io->write || !io->delay || !cycle)
		return -EINVAL;
	inherited = io->read(io->context, LYA_DSS_IDLE_REQ) |
		io->read(io->context, LYA_DSS_IDLE_ACK) |
		io->read(io->context, LYA_DSS_IDLE_STATUS);
	/* Never clear an inherited request or an incomplete prior transition. */
	if (inherited & LYA_DSS_IDLE_BIT)
		return -EBUSY;
	io->write(io->context, LYA_DSS_IDLE_REQ, LYA_DSS_IDLE_MASK | LYA_DSS_IDLE_BIT);
	enter = lya_dss_bus_wait(io, LYA_DSS_IDLE_BIT, &cycle->idle);
	/* Even a failed entry needs a bounded attempt to withdraw our request.
	 * Any error is fatal to this display boot; it cannot authorize release.
	 */
	io->write(io->context, LYA_DSS_IDLE_REQ, LYA_DSS_IDLE_MASK);
	leave = lya_dss_bus_wait(io, 0, &cycle->active);
	return enter ? enter : leave;
}
#endif
