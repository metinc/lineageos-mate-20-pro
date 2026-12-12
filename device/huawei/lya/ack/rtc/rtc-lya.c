// SPDX-License-Identifier: GPL-2.0-only
/* Kirin980 SoC RTC. PMIC time/alarm/NV state remains owned by firmware. */
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeirq.h>
#include <linux/rtc.h>
#include <linux/spinlock.h>

#define LYA_RTC_DR 0x00
#define LYA_RTC_MR 0x04
#define LYA_RTC_LR 0x08
#define LYA_RTC_CR 0x0c
#define LYA_RTC_IMSC 0x10
#define LYA_RTC_RIS 0x14
#define LYA_RTC_MIS 0x18
#define LYA_RTC_ICR 0x1c
#define LYA_RTC_ALARM BIT(0)

struct lya_rtc {
	void __iomem *base;
	struct rtc_device *rtc;
	spinlock_t lock;
	bool faulted;
};

/* Caller excludes the IRQ handler. Preserve all non-alarm mask bits. */
static int lya_rtc_mask(struct lya_rtc *r, bool enabled)
{
	u32 value = readl(r->base + LYA_RTC_IMSC);

	value = enabled ? value | LYA_RTC_ALARM : value & ~LYA_RTC_ALARM;
	writel(value, r->base + LYA_RTC_IMSC);
	return !!(readl(r->base + LYA_RTC_IMSC) & LYA_RTC_ALARM) == enabled ? 0 : -EIO;
}

static int lya_rtc_read_time(struct device *dev, struct rtc_time *tm)
{
	struct lya_rtc *r = dev_get_drvdata(dev);

	rtc_time64_to_tm(readl(r->base + LYA_RTC_DR), tm);
	return 0;
}

static int lya_rtc_set_time(struct device *dev, struct rtc_time *tm)
{
	struct lya_rtc *r = dev_get_drvdata(dev);
	time64_t seconds = rtc_tm_to_time64(tm);

	if (seconds < 0 || seconds > U32_MAX)
		return -ERANGE;
	writel(seconds, r->base + LYA_RTC_LR);
	return 0;
}

static int lya_rtc_read_alarm(struct device *dev, struct rtc_wkalrm *alarm)
{
	struct lya_rtc *r = dev_get_drvdata(dev);
	unsigned long flags;

	spin_lock_irqsave(&r->lock, flags);
	rtc_time64_to_tm(readl(r->base + LYA_RTC_MR), &alarm->time);
	alarm->pending = !!(readl(r->base + LYA_RTC_RIS) & LYA_RTC_ALARM);
	alarm->enabled = !!(readl(r->base + LYA_RTC_IMSC) & LYA_RTC_ALARM);
	spin_unlock_irqrestore(&r->lock, flags);
	return 0;
}

static int lya_rtc_irq_enable(struct device *dev, unsigned int enabled)
{
	struct lya_rtc *r = dev_get_drvdata(dev);
	unsigned long flags;
	int ret;

	spin_lock_irqsave(&r->lock, flags);
	if (r->faulted) {
		spin_unlock_irqrestore(&r->lock, flags);
		return -EIO;
	}
	writel(LYA_RTC_ALARM, r->base + LYA_RTC_ICR);
	ret = lya_rtc_mask(r, !!enabled);
	spin_unlock_irqrestore(&r->lock, flags);
	return ret;
}

static int lya_rtc_set_alarm(struct device *dev, struct rtc_wkalrm *alarm)
{
	struct lya_rtc *r = dev_get_drvdata(dev);
	time64_t seconds = rtc_tm_to_time64(&alarm->time);
	unsigned long flags;
	int ret;

	if (seconds < 0 || seconds > U32_MAX)
		return -ERANGE;
	spin_lock_irqsave(&r->lock, flags);
	if (r->faulted) {
		spin_unlock_irqrestore(&r->lock, flags);
		return -EIO;
	}
	ret = lya_rtc_mask(r, false);
	if (!ret) {
		writel(LYA_RTC_ALARM, r->base + LYA_RTC_ICR);
		writel(seconds, r->base + LYA_RTC_MR);
		ret = readl(r->base + LYA_RTC_MR) == seconds ? 0 : -EIO;
	}
	if (!ret)
		ret = lya_rtc_mask(r, alarm->enabled);
	spin_unlock_irqrestore(&r->lock, flags);
	return ret;
}

static irqreturn_t lya_rtc_interrupt(int irq, void *data)
{
	struct lya_rtc *r = data;
	unsigned long flags;

	spin_lock_irqsave(&r->lock, flags);
	if (!(readl(r->base + LYA_RTC_MIS) & LYA_RTC_ALARM)) {
		spin_unlock_irqrestore(&r->lock, flags);
		return IRQ_NONE;
	}
	/* One-shot alarm: mask before ack so a level IRQ cannot keep firing. */
	if (lya_rtc_mask(r, false)) {
		r->faulted = true;
		disable_irq_nosync(irq);
		dev_err_ratelimited(r->rtc->dev.parent, "RTC alarm mask failed; IRQ disabled\n");
	}
	writel(LYA_RTC_ALARM, r->base + LYA_RTC_ICR);
	spin_unlock_irqrestore(&r->lock, flags);
	rtc_update_irq(r->rtc, 1, RTC_AF | RTC_IRQF);
	return IRQ_HANDLED;
}

static const struct rtc_class_ops lya_rtc_ops = {
	.read_time = lya_rtc_read_time,
	.set_time = lya_rtc_set_time,
	.read_alarm = lya_rtc_read_alarm,
	.set_alarm = lya_rtc_set_alarm,
	.alarm_irq_enable = lya_rtc_irq_enable,
};

static void lya_rtc_stop(void *data)
{
	struct lya_rtc *r = data;
	unsigned long flags;

	spin_lock_irqsave(&r->lock, flags);
	lya_rtc_mask(r, false);
	writel(LYA_RTC_ALARM, r->base + LYA_RTC_ICR);
	spin_unlock_irqrestore(&r->lock, flags);
}

static int lya_rtc_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct resource *res = platform_get_resource(pdev, IORESOURCE_MEM, 0);
	struct lya_rtc *r;
	int irq, ret;

	if (!of_machine_is_compatible("huawei,lya") || !res ||
	    res->start != 0xfff04000 || resource_size(res) != 0x1000)
		return -EINVAL;
	r = devm_kzalloc(dev, sizeof(*r), GFP_KERNEL);
	if (!r)
		return -ENOMEM;
	r->base = devm_ioremap_resource(dev, res);
	if (IS_ERR(r->base))
		return PTR_ERR(r->base);
	/* Firmware initializes the counter from the PMIC before handoff. Do not
	 * invent a clock or persist an offset in Huawei NV from this driver. */
	if (!(readl(r->base + LYA_RTC_CR) & BIT(0)))
		return dev_err_probe(dev, -EIO, "RTC counter is not running\n");
	irq = platform_get_irq(pdev, 0);
	if (irq < 0)
		return irq;
	spin_lock_init(&r->lock);
	platform_set_drvdata(pdev, r);
	r->rtc = devm_rtc_allocate_device(dev);
	if (IS_ERR(r->rtc))
		return PTR_ERR(r->rtc);
	r->rtc->ops = &lya_rtc_ops;
	r->rtc->range_max = U32_MAX;
	ret = lya_rtc_irq_enable(dev, 0);
	if (ret)
		return ret;
	ret = devm_request_irq(dev, irq, lya_rtc_interrupt, 0, "lya-soc-rtc", r);
	if (ret)
		return ret;
	ret = devm_device_init_wakeup(dev);
	if (ret)
		return ret;
	ret = devm_pm_set_wake_irq(dev, irq);
	if (ret)
		return dev_err_probe(dev, ret, "Cannot register RTC wake IRQ\n");
	ret = devm_rtc_register_device(r->rtc);
	if (ret)
		return ret;
	/* Mask the hardware before RTC unregister and IRQ/devres teardown. */
	return devm_add_action_or_reset(dev, lya_rtc_stop, r);
}

static void lya_rtc_shutdown(struct platform_device *pdev)
{
	lya_rtc_stop(platform_get_drvdata(pdev));
}

static const struct of_device_id lya_rtc_match[] = {
	{ .compatible = "huawei,lya-kirin980-rtc" },
	{ }
};
MODULE_DEVICE_TABLE(of, lya_rtc_match);

static struct platform_driver lya_rtc_driver = {
	.probe = lya_rtc_probe,
	.shutdown = lya_rtc_shutdown,
	.driver = { .name = "lya-soc-rtc", .of_match_table = lya_rtc_match },
};
module_platform_driver(lya_rtc_driver);
MODULE_LICENSE("GPL");
