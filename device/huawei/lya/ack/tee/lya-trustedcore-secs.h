/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_SECS_H
#define LYA_TRUSTEDCORE_SECS_H

#include <linux/mutex.h>
#include <linux/types.h>
#include <linux/workqueue.h>

#define LYA_TC_SECS_SERVICE 0xc500aa01U
#define LYA_TC_SECS_SUBFUNCTION 0x55bbccf0U
#define LYA_TC_SECS_POWER_UP 0xaa55a5a5U
#define LYA_TC_SECS_POWER_DOWN 0x55aa5a5aU
#define LYA_TC_SECS_CLOCK_ENABLE 0x5a5a55aaU
#define LYA_TC_SECS_CLOCK_DISABLE 0xa5a5aa55U

struct lya_tc_secs_io {
	void *context;
	int (*command)(void *, u32);
	int (*renew)(void *);
};
struct lya_tc_secs {
	struct mutex lock;
	struct lya_tc_secs_io io;
	struct delayed_work renewal;
	int renewal_error;
	unsigned int users;
	/* Held flags record acknowledged steps, never proof of power-off when
	 * poisoned. Unknown firmware outcomes retain the boot-lifetime owner. */
	bool initialized, poisoned, power_held, clock_held;
};

/* Firmware-managed power with secondary-CPU clock renewal during a lease.
 * This does not acquire power or schedule the renewal until the first get.
 */
int lya_tc_secs_native_io(struct lya_tc_secs_io *);
/* Exclusive initialization of a zeroed boot-lifetime owner. Runtime access
 * is internally serialized and must run in sleepable process context, never
 * inside a CFC IRQ/spin guard. State cannot be reset after an uncertain call.
 */
int lya_tc_secs_init(struct lya_tc_secs *, const struct lya_tc_secs_io *);
int lya_tc_secs_get(struct lya_tc_secs *);
int lya_tc_secs_put(struct lya_tc_secs *);

#endif
