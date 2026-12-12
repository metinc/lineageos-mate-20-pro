// SPDX-License-Identifier: GPL-2.0-only
/* LYA retained-panel interrupt source. No scanout or buffer lifetime changes. */
#include <linux/device.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/ktime.h>
#include <linux/kernel.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/notifier.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/sched.h>
#include <linux/spinlock.h>
#include "lya-dss-irq.h"

#define LYA_DSS_GLOBAL_STATUS 0x224
#define LYA_DSS_GLOBAL_MASK 0x228
#define LYA_DSS_GLOBAL_LDI BIT(16)
#define LYA_DSS_LDI_STATUS 0x248
#define LYA_DSS_LDI_MASK 0x24c

struct lya_dss_irq {
	struct device *dev;
	void __iomem *global;
	void __iomem *ldi;
	void __iomem *trace_rdma;
	int irq;
	u32 saved_global_mask, saved_ldi_mask;
	struct atomic_notifier_head listeners;
	struct mutex gate_lock;
	struct task_struct *gate_owner;
	bool bus_unavailable;
	bool stopping;
	bool observe_underflow, underflow_seen;
};

/* A detected underflow is masked until reboot. Gate rearming must not
 * accidentally re-enable it and cause an interrupt storm. */
static u32 lya_dss_irq_sources(struct lya_dss_irq *d)
{
	return LYA_DSS_IRQ_EVENTS |
		(d->observe_underflow && !READ_ONCE(d->underflow_seen) ?
		 LYA_DSS_IRQ_UNDERFLOW : 0);
}

static irqreturn_t lya_dss_irq_handle(int irq, void *data)
{
	struct lya_dss_irq *d = data;
	struct lya_dss_irq_event event;
	u32 global = readl(d->global + LYA_DSS_GLOBAL_STATUS);
	u32 status;

	if (!(global & LYA_DSS_GLOBAL_LDI))
		return IRQ_NONE;
	status = readl(d->ldi + LYA_DSS_LDI_STATUS) & lya_dss_irq_sources(d);
	if (!status) {
		/* Clear a stale parent latch even if its child was already cleared. */
		writel(LYA_DSS_GLOBAL_LDI, d->global + LYA_DSS_GLOBAL_STATUS);
		return IRQ_HANDLED;
	}
	event.events = status;
	event.timestamp_ns = ktime_get_ns();
	if (status & LYA_DSS_IRQ_UNDERFLOW) {
		WRITE_ONCE(d->underflow_seen, true);
		writel(readl(d->ldi + LYA_DSS_LDI_MASK) | LYA_DSS_IRQ_UNDERFLOW,
		       d->ldi + LYA_DSS_LDI_MASK);
		readl(d->ldi + LYA_DSS_LDI_MASK);
		dev_warn(d->dev, "display underflow observed; source masked until reboot\n");
	}
	/* Opt-in, read-only diagnostic: correlate the actual IRQ bits and
	 * active RDMA address in tracefs. No buffer release is implied.
	 */
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	if (d->trace_rdma && tracing_is_on())
		trace_printk("lya_dss_irq events=%08x rdma=%08x\n", status,
			     readl(d->trace_rdma + 0x60));
#endif
	/* Both status registers are write-one-to-clear on this controller. */
	writel(status, d->ldi + LYA_DSS_LDI_STATUS);
	writel(LYA_DSS_GLOBAL_LDI, d->global + LYA_DSS_GLOBAL_STATUS);
	atomic_notifier_call_chain(&d->listeners, status, &event);
	return IRQ_HANDLED;
}

int lya_dss_irq_register(struct lya_dss_irq *d, struct notifier_block *nb)
{
	return d && nb ? atomic_notifier_chain_register(&d->listeners, nb) : -EINVAL;
}
EXPORT_SYMBOL_GPL(lya_dss_irq_register);

int lya_dss_irq_unregister(struct lya_dss_irq *d, struct notifier_block *nb)
{
	return d && nb ? atomic_notifier_chain_unregister(&d->listeners, nb) : -EINVAL;
}
EXPORT_SYMBOL_GPL(lya_dss_irq_unregister);

/* disable_irq() waits for an already running handler. The mask readbacks
 * order posted writes before clearing status. This does not stop the display
 * engine or prove that a prior scanout has completed; the caller must do so.
 */
static int lya_dss_irq_gate_start(struct lya_dss_irq *d, u32 *pending)
{
	if (!d || in_interrupt())
		return -EINVAL;
	if (!mutex_trylock(&d->gate_lock))
		return -EBUSY;
	if (d->stopping) {
		mutex_unlock(&d->gate_lock);
		return -ENODEV;
	}
	WRITE_ONCE(d->gate_owner, current);
	disable_irq(d->irq);
	writel(~0U, d->global + LYA_DSS_GLOBAL_MASK);
	writel(~0U, d->ldi + LYA_DSS_LDI_MASK);
	readl(d->ldi + LYA_DSS_LDI_MASK);
	readl(d->global + LYA_DSS_GLOBAL_MASK);
	if (pending) *pending = readl(d->ldi + LYA_DSS_LDI_STATUS);
	return lya_dss_irq_gate_clear(d);
}
int lya_dss_irq_gate_begin(struct lya_dss_irq *d)
{
 return lya_dss_irq_gate_start(d, NULL);
}
EXPORT_SYMBOL_GPL(lya_dss_irq_gate_begin);
int lya_dss_irq_gate_observe(struct lya_dss_irq *d, u32 *pending)
{
 if (!pending) return -EINVAL;
 return lya_dss_irq_gate_start(d, pending);
}
EXPORT_SYMBOL_GPL(lya_dss_irq_gate_observe);
int lya_dss_irq_gate_pending(struct lya_dss_irq *d, u32 *pending)
{
 if (!d || !pending || in_interrupt() || READ_ONCE(d->gate_owner) != current)
  return -EPERM;
 *pending = readl(d->ldi + LYA_DSS_LDI_STATUS);
 return 0;
}
EXPORT_SYMBOL_GPL(lya_dss_irq_gate_pending);

int lya_dss_irq_gate_clear(struct lya_dss_irq *d)
{
	if (!d || in_interrupt() || READ_ONCE(d->gate_owner) != current)
		return -EPERM;
	writel(LYA_DSS_IRQ_EVENTS, d->ldi + LYA_DSS_LDI_STATUS);
	writel(LYA_DSS_GLOBAL_LDI, d->global + LYA_DSS_GLOBAL_STATUS);
	readl(d->global + LYA_DSS_GLOBAL_STATUS);
	return 0;
}
EXPORT_SYMBOL_GPL(lya_dss_irq_gate_clear);

int lya_dss_irq_gate_end(struct lya_dss_irq *d)
{
	if (!d || in_interrupt() || READ_ONCE(d->gate_owner) != current)
		return -EPERM;
	writel(~lya_dss_irq_sources(d), d->ldi + LYA_DSS_LDI_MASK);
	writel(~(u32)LYA_DSS_GLOBAL_LDI, d->global + LYA_DSS_GLOBAL_MASK);
	readl(d->global + LYA_DSS_GLOBAL_MASK);
	enable_irq(d->irq);
	WRITE_ONCE(d->gate_owner, NULL);
	mutex_unlock(&d->gate_lock);
	return 0;
}
EXPORT_SYMBOL_GPL(lya_dss_irq_gate_end);

int lya_dss_irq_gate_abort(struct lya_dss_irq *d)
{
	if (!d || in_interrupt() || READ_ONCE(d->gate_owner) != current)
		return -EPERM;
	/* Linux IRQ delivery is already disabled. Leave the hardware masks alone:
	 * even a status read can hang if the NoC failed to return to active state.
	 */
	d->bus_unavailable = true;
	d->stopping = true;
	WRITE_ONCE(d->gate_owner, NULL);
	mutex_unlock(&d->gate_lock);
	return 0;
}
EXPORT_SYMBOL_GPL(lya_dss_irq_gate_abort);

static void lya_dss_irq_put(void *data)
{
	put_device(data);
}

struct lya_dss_irq *devm_lya_dss_irq_get(struct device *consumer)
{
	struct device_node *node;
	struct platform_device *pdev;
	struct lya_dss_irq *d;
	int ret;

	node = of_parse_phandle(consumer->of_node, "huawei,dss-irq", 0);
	if (!node)
		return ERR_PTR(-EINVAL);
	if (!of_device_is_compatible(node, "huawei,kirin980-lya-dss-irq")) {
		of_node_put(node);
		return ERR_PTR(-EINVAL);
	}
	pdev = of_find_device_by_node(node);
	of_node_put(node);
	if (!pdev)
		return ERR_PTR(-EPROBE_DEFER);
	d = platform_get_drvdata(pdev);
	if (!d) {
		put_device(&pdev->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	if (!device_link_add(consumer, &pdev->dev, DL_FLAG_AUTOREMOVE_CONSUMER)) {
		put_device(&pdev->dev);
		return ERR_PTR(-ENOMEM);
	}
	ret = devm_add_action_or_reset(consumer, lya_dss_irq_put, &pdev->dev);
	return ret ? ERR_PTR(ret) : d;
}
EXPORT_SYMBOL_GPL(devm_lya_dss_irq_get);

static void lya_dss_irq_restore(void *data)
{
	struct lya_dss_irq *d = data;

	mutex_lock(&d->gate_lock);
	if (d->bus_unavailable) {
		mutex_unlock(&d->gate_lock);
		return;
	}
	d->stopping = true;
	disable_irq(d->irq);
	writel(~0U, d->global + LYA_DSS_GLOBAL_MASK);
	writel(~0U, d->ldi + LYA_DSS_LDI_MASK);
	writel(LYA_DSS_IRQ_EVENTS, d->ldi + LYA_DSS_LDI_STATUS);
	writel(LYA_DSS_GLOBAL_LDI, d->global + LYA_DSS_GLOBAL_STATUS);
	writel(d->saved_ldi_mask, d->ldi + LYA_DSS_LDI_MASK);
	writel(d->saved_global_mask, d->global + LYA_DSS_GLOBAL_MASK);
	mutex_unlock(&d->gate_lock);
}

static void __iomem *lya_dss_irq_map(struct platform_device *pdev, int index,
					 resource_size_t expected)
{
	struct resource *res = platform_get_resource(pdev, IORESOURCE_MEM, index);

	if (!res || res->start != expected || resource_size(res) != 0x1000)
		return ERR_PTR(-EINVAL);
	/* The LDI window is already owned by the retained boot-display driver.
	 * This provider uses only interrupt status and mask registers in it.
	 */
	return devm_ioremap(&pdev->dev, res->start, resource_size(res)) ?: ERR_PTR(-ENOMEM);
}

static int lya_dss_irq_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_dss_irq *d;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(dev->of_node, "huawei,experimental-dss-irq"))
		return -ENODEV;
	d = devm_kzalloc(dev, sizeof(*d), GFP_KERNEL);
	if (!d)
		return -ENOMEM;
	d->dev = dev;
	d->observe_underflow = of_property_read_bool(dev->of_node,
						      "huawei,diagnostic-dss-underflow");
	d->global = lya_dss_irq_map(pdev, 0, 0xe8612000);
	if (IS_ERR(d->global)) return PTR_ERR(d->global);
	d->ldi = lya_dss_irq_map(pdev, 1, 0xe867d000);
	if (IS_ERR(d->ldi)) return PTR_ERR(d->ldi);
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	if (of_property_read_bool(dev->of_node, "huawei,diagnostic-irq-trace")) {
		d->trace_rdma = devm_ioremap(dev, 0xe8650000, 0x1000);
		if (!d->trace_rdma)
			return -ENOMEM;
	}
#endif
	d->irq = platform_get_irq(pdev, 0);
	if (d->irq < 0) return d->irq;
	ATOMIC_INIT_NOTIFIER_HEAD(&d->listeners);
	mutex_init(&d->gate_lock);
	d->saved_global_mask = readl(d->global + LYA_DSS_GLOBAL_MASK);
	d->saved_ldi_mask = readl(d->ldi + LYA_DSS_LDI_MASK);
	/* Keep unrelated sources masked while this diagnostic driver owns PDP. */
	writel(~0U, d->global + LYA_DSS_GLOBAL_MASK);
	writel(~0U, d->ldi + LYA_DSS_LDI_MASK);
	writel(LYA_DSS_IRQ_EVENTS, d->ldi + LYA_DSS_LDI_STATUS);
	writel(LYA_DSS_GLOBAL_LDI, d->global + LYA_DSS_GLOBAL_STATUS);
	ret = devm_request_irq(dev, d->irq, lya_dss_irq_handle, 0, "lya-dss-pdp", d);
	if (ret) {
		writel(d->saved_ldi_mask, d->ldi + LYA_DSS_LDI_MASK);
		writel(d->saved_global_mask, d->global + LYA_DSS_GLOBAL_MASK);
		return ret;
	}
	ret = devm_add_action_or_reset(dev, lya_dss_irq_restore, d);
	if (ret)
		return ret;
	platform_set_drvdata(pdev, d);
	writel(~lya_dss_irq_sources(d), d->ldi + LYA_DSS_LDI_MASK);
	writel(~(u32)LYA_DSS_GLOBAL_LDI, d->global + LYA_DSS_GLOBAL_MASK);
	dev_info(dev, "experimental PDP interrupt source enabled\n");
	return 0;
}

static const struct of_device_id lya_dss_irq_match[] = {
	{ .compatible = "huawei,kirin980-lya-dss-irq" }, { }
};
MODULE_DEVICE_TABLE(of, lya_dss_irq_match);
static struct platform_driver lya_dss_irq_driver = {
	.probe = lya_dss_irq_probe,
	.driver = {
		.name = "lya-dss-irq",
		.of_match_table = lya_dss_irq_match,
		.suppress_bind_attrs = true,
	},
};
module_platform_driver(lya_dss_irq_driver);
MODULE_LICENSE("GPL");
