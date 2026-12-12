// SPDX-License-Identifier: GPL-2.0-only
#include <linux/cpu.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/interrupt.h>
#include <linux/irq.h>
#include <linux/of.h>
#include <linux/of_irq.h>
#include <linux/platform_device.h>
#include <linux/preempt.h>
#include <linux/string.h>
#include "lya-trustedcore-notify-worker.h"

#define IRQ_TEXT __attribute__((section(".cfc.text")))

static IRQ_TEXT void lya_tc_notify_irq_work(struct kthread_work *work)
{
	struct lya_tc_notify_irq *n = container_of(work, struct lya_tc_notify_irq, work);
	unsigned int cpu;
	int ret;

	cpu = get_cpu();
	ret = cpu == 0 ? 0 : -EXDEV;
	put_cpu();
	if (!ret)
		ret = lya_tc_notify_drain(&n->core, 128);
	else if (!READ_ONCE(n->core.faulted)) {
		lya_tc_notify_poison(n->core.notify);
		lya_tc_wait_poison(n->core.waiters);
		WRITE_ONCE(n->core.faulted, true);
		n->core.io.fault(n->core.io.context, ret);
	}
	if (ret == -EAGAIN && !READ_ONCE(n->core.faulted))
		kthread_queue_work(n->worker, &n->work);
	else if (ret && READ_ONCE(n->armed)) {
		WRITE_ONCE(n->armed, false);
		disable_irq_nosync(n->irq);
	}
}
static IRQ_TEXT irqreturn_t lya_tc_notify_irq_handler(int irq, void *argument)
{
	struct lya_tc_notify_irq *n = argument;

	if (irq != n->irq || !READ_ONCE(n->armed))
		return IRQ_NONE;
	if (!READ_ONCE(n->core.faulted))
		kthread_queue_work(n->worker, &n->work);
	return IRQ_HANDLED;
}
IRQ_TEXT int lya_tc_notify_irq_init(struct lya_tc_notify_irq *n, struct lya_tc_notify *state,
		struct lya_tc_wait_registry *waiters, const struct lya_tc_notify_worker_io *io)
{
	int ret;

	if (!n || !state || state->phase != LYA_TC_NOTIFY_PREPARED)
		return -EINVAL;
	if (n->worker || n->armed || n->core.notify)
		return -EBUSY;
	ret = lya_tc_notify_worker_init(&n->core, state, waiters, io);
	if (ret)
		return ret;
	kthread_init_work(&n->work, lya_tc_notify_irq_work);
	cpus_read_lock();
	if (!cpu_online(0)) {
		ret = -ENODEV;
		n->worker = NULL;
	} else {
		n->worker = kthread_create_worker_on_cpu(0, 0, "lya-tc-notify");
		ret = IS_ERR(n->worker) ? PTR_ERR(n->worker) : 0;
	}
	cpus_read_unlock();
	if (ret) {
		n->worker = NULL;
		memset(&n->core, 0, sizeof(n->core));
	}
	return ret;
}
IRQ_TEXT int lya_tc_notify_irq_arm(struct lya_tc_notify_irq *n, struct platform_device *pdev)
{
	struct of_phandle_args spec;
	struct irq_data *data;
	int irq, ret;

	if (!n || !n->worker || !pdev || !pdev->dev.of_node ||
	    n->core.notify->phase != LYA_TC_NOTIFY_ACTIVE || n->core.faulted)
		return -EINVAL;
	if (n->armed)
		return -EBUSY;
	if (!of_device_is_compatible(pdev->dev.of_node, "trusted_core"))
		return -ENODEV;
	ret = of_irq_parse_one(pdev->dev.of_node, 0, &spec);
	if (ret)
		return ret;
	ret = spec.args_count == 3 && spec.args[0] == 0 && spec.args[1] == 344 && spec.args[2] == 4 &&
		of_device_is_compatible(spec.np, "arm,gic-v3") ? 0 : -EINVAL;
	of_node_put(spec.np);
	if (ret)
		return ret;
	irq = platform_get_irq(pdev, 0);
	if (irq < 0)
		return irq;
	data = irq_get_irq_data(irq);
	if (!data || irqd_to_hwirq(data) != 376 || irq_get_trigger_type(irq) != IRQ_TYPE_LEVEL_HIGH)
		return -EINVAL;
	cpus_read_lock();
	if (!cpu_online(0)) {
		ret = -ENODEV;
		goto out;
	}
	n->irq = irq;
	ret = request_irq(irq, lya_tc_notify_irq_handler, IRQF_NO_AUTOEN, "lya-tc-notify", n);
	if (ret)
		goto out;
	ret = irq_set_affinity(irq, cpumask_of(0));
	if (ret) {
		free_irq(irq, n);
		goto out;
	}
	WRITE_ONCE(n->armed, true);
	enable_irq(irq);
	/* Drain entries already published before the level-high IRQ was armed. */
	kthread_queue_work(n->worker, &n->work);
out:
	cpus_read_unlock();
	return ret;
}
