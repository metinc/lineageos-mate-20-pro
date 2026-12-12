/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PMIC_VBUS_H
#define LYA_PMIC_VBUS_H
#include <linux/types.h>
#include <linux/kconfig.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/interrupt.h>
struct device;
struct notifier_block;
struct lya_pmic_vbus;
typedef void (*lya_pmic_ocp_notify_t)(void *data, u64 events);
#define LYA_PMIC_VBUS_RISE 1
#define LYA_PMIC_VBUS_FALL 2
#if IS_ENABLED(CONFIG_HUAWEI_LYA_PMIC_POWERKEY)
struct lya_pmic_vbus *devm_lya_pmic_vbus_get(struct device *consumer);
unsigned int lya_pmic_vbus_epoch(struct lya_pmic_vbus *events);
/* Explicit stop synchronizes callbacks before canceling client work; devres is idempotent. */
void lya_pmic_vbus_unsubscribe(struct lya_pmic_vbus *events, struct notifier_block *notifier);
/* Atomic callbacks: no sleeping, I2C or SPMI; queue fresh work only. */
int devm_lya_pmic_vbus_subscribe(struct device *consumer, struct lya_pmic_vbus *events,
			       struct notifier_block *notifier);
/* Modem slot IDs are zero-based. Success returns the requested Linux IRQ. */
int devm_lya_pmic_sim_request_irq(struct device *consumer, unsigned int slot,
				irq_handler_t thread, void *data);
/* Events are the eight SID 9 OCP status bytes, low register first. */
int devm_lya_pmic_modem_ocp_request(struct device *consumer, lya_pmic_ocp_notify_t notify,
				   void *data);
#else
static inline struct lya_pmic_vbus *devm_lya_pmic_vbus_get(struct device *dev)
{
	return ERR_PTR(-EOPNOTSUPP);
}
static inline unsigned int lya_pmic_vbus_epoch(struct lya_pmic_vbus *events) { return 0; }
static inline void lya_pmic_vbus_unsubscribe(struct lya_pmic_vbus *events, struct notifier_block *nb) { }
static inline int devm_lya_pmic_vbus_subscribe(struct device *dev, struct lya_pmic_vbus *events,
					     struct notifier_block *nb) { return -EOPNOTSUPP; }
static inline int devm_lya_pmic_sim_request_irq(struct device *dev, unsigned int slot,
					       irq_handler_t thread, void *data)
{
	return -EOPNOTSUPP;
}
static inline int devm_lya_pmic_modem_ocp_request(struct device *consumer,
						lya_pmic_ocp_notify_t notify, void *data)
{
	return -EOPNOTSUPP;
}
#endif
#endif
