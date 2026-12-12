/* Only the platform hooks used by the pinned Cadence engine. */
#ifndef LYA_SLIMBUS_DRV_H
#define LYA_SLIMBUS_DRV_H
#include <linux/spinlock.h>
extern bool slimbus_int_need_clear_get(void);
extern spinlock_t *slimbus_drv_get_spinlock(void);
#endif
