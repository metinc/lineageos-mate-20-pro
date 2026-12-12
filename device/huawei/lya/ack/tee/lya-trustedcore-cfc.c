// SPDX-License-Identifier: GPL-2.0-only
/* CPU0-only trace component for the measured LYA TrustedCore path.
 * No firmware registration or user interface is provided by this component.
 */
#include <linux/clk.h>
#include <linux/cpu.h>
#include <linux/delay.h>
#include <linux/io.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/spinlock.h>
#include <asm/sysreg.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>
#include "lya-trustedcore-cfc.h"
#include "lya-trustedcore-cpu0.h"
#include "lya-trustedcore-bootstrap.h"
#include "lya-trustedcore-cfc-core.h"
#include "lya-trustedcore-cfc-sequence.h"

struct lya_tc_cfc_provider {
	void __iomem *base[LYA_TC_CFC_BLOCKS];
	struct clk_bulk_data clocks[2];
	struct lya_tc_cfc_io io;
	struct lya_tc_cfc_state state;
	spinlock_t lock;
	bool clocks_enabled;
	const struct lya_tc_bootstrap *binding;
#ifdef CONFIG_HUAWEI_LYA_TC_BOOTSTRAP
	struct mutex record_lock;
	struct lya_tc_cfc_sequence_state sequence;
#endif
};

static struct lya_tc_cfc_provider *provider;

extern char __cfc_audit_start[], __cfc_audit_stop[];
extern char __cfc_rules_start[], __cfc_rules_stop[];

#ifdef CONFIG_HUAWEI_LYA_TC_BOOTSTRAP
extern char __cfc_code_end[];
#endif

static LYA_TC_CFC_TEXT_FN u32 cfc_read32(void *context, enum lya_tc_cfc_block block, unsigned int offset)
{
	struct lya_tc_cfc_provider *p = context;

	return readl_relaxed(p->base[block] + offset);
}

static LYA_TC_CFC_TEXT_FN void cfc_write32(void *context, enum lya_tc_cfc_block block,
			unsigned int offset, u32 value)
{
	struct lya_tc_cfc_provider *p = context;

	writel_relaxed(value, p->base[block] + offset);
}

static LYA_TC_CFC_TEXT_FN void cfc_write64(void *context, enum lya_tc_cfc_block block,
			unsigned int offset, u64 value)
{
	struct lya_tc_cfc_provider *p = context;

	writeq_relaxed(value, p->base[block] + offset);
}

static LYA_TC_CFC_TEXT_FN void cfc_sync_data(void *context)
{
	mb();
}

static LYA_TC_CFC_TEXT_FN void cfc_sync_instruction(void *context)
{
	isb();
}

static LYA_TC_CFC_TEXT_FN void cfc_relax(void *context)
{
	udelay(1);
}

LYA_TC_CFC_TEXT_FN int lya_tc_cfc_ready(void)
{
	struct lya_tc_cfc_provider *p = smp_load_acquire(&provider);

	if (!p)
		return -EPROBE_DEFER;
	if (!cpu_online(0))
		return -ENODEV;
	if (!smp_load_acquire(&p->clocks_enabled))
		return -EAGAIN;
	return lya_cfc_clocks_health(p->clocks[1].clk, p->clocks[0].clk);
}

LYA_TC_CFC_TEXT_FN int lya_tc_cfc_startup_ready(void)
{
	struct lya_tc_cfc_provider *p = smp_load_acquire(&provider);
	int ret;

	if (!p)
		return -EPROBE_DEFER;
	if (!cpu_online(0))
		return -ENODEV;
	/* The startup owner serializes this first clock vote after recovery is
	 * armed. Retain the votes if the measured clock state is uncertain.
	 */
	if (!READ_ONCE(p->clocks_enabled)) {
		ret = clk_bulk_prepare_enable(ARRAY_SIZE(p->clocks), p->clocks);
		if (ret)
			return ret;
		smp_store_release(&p->clocks_enabled, true);
	}
	ret = lya_tc_cfc_ready();
	if (ret)
		return ret;
	return READ_ONCE(p->binding) ? -EBUSY : 0;
}

LYA_TC_CFC_TEXT_FN int lya_tc_cfc_bind_bootstrap(const struct lya_tc_bootstrap *b)
{
	struct lya_tc_cfc_provider *p = smp_load_acquire(&provider);
	int ret;

	if (!b || b->phase != LYA_TC_BOOT_READY || !b->cfc_enabled || !b->queue ||
	    ((unsigned long)b->queue & 4095) || !b->queue_phys || (b->queue_phys & 4095))
		return -EINVAL;
	if ((unsigned long)__cfc_audit_stop <= (unsigned long)__cfc_audit_start ||
	    (unsigned long)__cfc_rules_stop - (unsigned long)__cfc_rules_start != LYA_TC_CFC_RULE_BYTES)
		return -ENODATA;
	ret = lya_tc_cfc_ready();
	if (ret)
		return ret;
	/* Boot-lifetime single controller, published after initialization. */
	if (READ_ONCE(p->binding))
		return p->binding == b ? -EALREADY : -EBUSY;
	smp_store_release(&p->binding, b);
	return 0;
}

static LYA_TC_CFC_TEXT_FN int cfc_require_binding(struct lya_tc_cfc_provider *p)
{
	const struct lya_tc_bootstrap *b;

	if (!p)
		return -ENODEV;
	b = smp_load_acquire(&p->binding);
	if (!b || READ_ONCE(b->phase) != LYA_TC_BOOT_READY || !READ_ONCE(b->cfc_enabled))
		return -ENODATA;
	return lya_tc_cfc_ready();
}

static LYA_TC_CFC_TEXT_FN int cfc_guard_lock(struct lya_tc_cfc_provider *p,
					   struct lya_tc_cfc_guard *guard)
{
	if (get_cpu() != 0) {
		put_cpu();
		return -EXDEV;
	}
	spin_lock_irqsave(&p->lock, guard->irq_flags);
	guard->held = true;
	return 0;
}

static LYA_TC_CFC_TEXT_FN void cfc_guard_unlock(struct lya_tc_cfc_provider *p,
					      struct lya_tc_cfc_guard *guard)
{
	guard->held = false;
	spin_unlock_irqrestore(&p->lock, guard->irq_flags);
	put_cpu();
}

LYA_TC_CFC_TEXT_FN int lya_tc_cfc_begin(struct lya_tc_cfc_guard *guard, u64 begin, u64 end)
{
	struct lya_tc_cfc_provider *p = smp_load_acquire(&provider);
	int ret;

	if (!guard || guard->held)
		return -EINVAL;
	/* No synthetic or caller-selected audit interval is registered. */
	if (end <= begin || begin != (u64)(unsigned long)__cfc_audit_start ||
	    end != (u64)(unsigned long)__cfc_audit_stop)
		return -ENODATA;
	ret = cfc_require_binding(p);
	if (ret)
		return ret;
	ret = cfc_guard_lock(p, guard);
	if (ret)
		return ret;
	ret = lya_tc_cfc_start(&p->io, &p->state, begin, end);
	if (ret)
		cfc_guard_unlock(p, guard);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_tc_cfc_begin);

LYA_TC_CFC_TEXT_FN int lya_tc_cfc_end(struct lya_tc_cfc_guard *guard)
{
	struct lya_tc_cfc_provider *p = READ_ONCE(provider);
	int ret;

	if (!guard || !guard->held || !p)
		return -EINVAL;
	ret = lya_tc_cfc_stop(&p->io, &p->state);
	cfc_guard_unlock(p, guard);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_tc_cfc_end);

#ifdef CONFIG_HUAWEI_LYA_TC_BOOTSTRAP
struct cfc_record {
	struct lya_tc_cfc_provider *provider;
	struct lya_tc_cfc_guard guard;
	void (*marker)(u32, u32);
	u32 value;
	pid_t caller;
	u64 saved_context;
};

static LYA_TC_CFC_TEXT_FN u32 cfc_record_read_sequence(void *data)
{
	return smp_load_acquire((const u32 *)__cfc_rules_start);
}

static LYA_TC_CFC_TEXT_FN int cfc_record_lock(void *data)
{
	struct cfc_record *attempt = data;
	int ret = cfc_guard_lock(attempt->provider, &attempt->guard);

	if (ret)
		return ret;
	attempt->saved_context = read_sysreg(contextidr_el1);
	write_sysreg((u64)attempt->caller, contextidr_el1);
	isb();
	return 0;
}

static LYA_TC_CFC_TEXT_FN void cfc_record_unlock(void *data)
{
	struct cfc_record *attempt = data;

	write_sysreg(attempt->saved_context, contextidr_el1);
	isb();
	cfc_guard_unlock(attempt->provider, &attempt->guard);
}

static LYA_TC_CFC_TEXT_FN int cfc_record_start(void *data)
{
	struct cfc_record *attempt = data;
	struct lya_tc_cfc_provider *p = attempt->provider;

	return lya_tc_cfc_start(&p->io, &p->state, (unsigned long)__cfc_audit_start,
			       (unsigned long)__cfc_audit_stop);
}

static LYA_TC_CFC_TEXT_FN int cfc_record_stop(void *data)
{
	struct cfc_record *attempt = data;
	struct lya_tc_cfc_provider *p = attempt->provider;

	return lya_tc_cfc_stop(&p->io, &p->state);
}

static LYA_TC_CFC_TEXT_FN int cfc_record_emit(void *data)
{
	struct cfc_record *attempt = data;

	attempt->marker(attempt->value, attempt->caller);
	return 0;
}

static LYA_TC_CFC_TEXT_FN void cfc_record_relax(void *data)
{
	usleep_range(10, 20);
}

static LYA_TC_CFC_TEXT_FN long cfc_record_cpu0(void *data)
{
	struct cfc_record *attempt = data;
	struct lya_tc_cfc_provider *p = attempt->provider;
	const struct lya_tc_cfc_sequence_io io = {
		.context = attempt,
		.read_sequence = cfc_record_read_sequence,
		.lock = cfc_record_lock,
		.unlock = cfc_record_unlock,
		.start = cfc_record_start,
		.stop = cfc_record_stop,
		.emit = cfc_record_emit,
		.relax = cfc_record_relax,
	};
	int ret;

	ret = cfc_require_binding(p);
	if (ret)
		return ret;

	mutex_lock(&p->record_lock);
	ret = lya_tc_cfc_sequence_run(&io, &p->sequence, 1000);
	mutex_unlock(&p->record_lock);
	return ret;
}

LYA_TC_CFC_TEXT_FN int lya_tc_cfc_record(void (*marker)(u32, u32), u32 value)
{
	struct cfc_record attempt = {
		.provider = smp_load_acquire(&provider),
		.marker = marker,
		.value = value,
		.caller = task_pid_nr(current),
	};

	if ((unsigned long)marker < (unsigned long)__cfc_audit_stop ||
	    (unsigned long)marker >= (unsigned long)__cfc_code_end)
		return -EINVAL;
	return lya_tc_run_on_cpu0(cfc_record_cpu0, &attempt);
}
#endif

static LYA_TC_CFC_TEXT_FN int lya_tc_cfc_probe(struct platform_device *pdev)
{
	static const char * const names[LYA_TC_CFC_BLOCKS] = {
		"cpu0-etm", "cluster-funnel", "cluster-etf", "top-funnel"
	};
	static const resource_size_t addresses[LYA_TC_CFC_BLOCKS] = {
		0xed840000, 0xed001000, 0xed002000, 0xec031000
	};
	struct device *dev = &pdev->dev;
	struct lya_tc_cfc_provider *p;
	u32 terminal;
	int i, ret;

	/* The boot-lifetime provider traces CPU0. Keep the clock votes after a
	 * poisoned trace operation and leave bind controls disabled.
	 */
	if (READ_ONCE(provider))
		return -EBUSY;
	if (!cpu_online(0))
		return dev_err_probe(dev, -ENODEV, "CPU0 CFC route unavailable\n");
	ret = of_property_read_u32(dev->of_node, "hisilicon,tee-terminal-tmc", &terminal);
	if (ret || terminal != 0xec036000)
		return dev_err_probe(dev, -EINVAL, "measured TEE-owned terminal required\n");
	if (platform_get_resource(pdev, IORESOURCE_MEM, LYA_TC_CFC_BLOCKS))
		return dev_err_probe(dev, -EINVAL, "only four Linux-owned blocks allowed\n");
	p = devm_kzalloc(dev, sizeof(*p), GFP_KERNEL);
	if (!p)
		return -ENOMEM;
	for (i = 0; i < LYA_TC_CFC_BLOCKS; ++i) {
		struct resource *res = platform_get_resource_byname(pdev, IORESOURCE_MEM, names[i]);

		if (!res || res->start != addresses[i] || resource_size(res) != 0x1000)
			return dev_err_probe(dev, -EINVAL, "unexpected CFC register range\n");
		p->base[i] = devm_ioremap_resource(dev, res);
		if (IS_ERR(p->base[i]))
			return PTR_ERR(p->base[i]);
	}
	p->clocks[0].id = "apb";
	p->clocks[1].id = "at";
	ret = devm_clk_bulk_get(dev, ARRAY_SIZE(p->clocks), p->clocks);
	if (ret)
		return dev_err_probe(dev, ret, "CFC clocks unavailable\n");
	spin_lock_init(&p->lock);
#ifdef CONFIG_HUAWEI_LYA_TC_BOOTSTRAP
	mutex_init(&p->record_lock);
#endif
	p->io = (struct lya_tc_cfc_io) {
		.context = p, .read32 = cfc_read32, .write32 = cfc_write32,
		.write64 = cfc_write64, .sync_data = cfc_sync_data,
		.sync_instruction = cfc_sync_instruction, .relax = cfc_relax,
		.poll_limit = 1000,
	};
	smp_store_release(&provider, p);
	dev_info(dev, "CPU0 CFC trace component ready; no TEE registration performed\n");
	return 0;
}

static const struct of_device_id lya_tc_cfc_of_match[] = {
	{ .compatible = "huawei,lya-trustedcore-cfc-cpu0" }, { }
};

static struct platform_driver lya_tc_cfc_driver = {
	.probe = lya_tc_cfc_probe,
	.driver = {
		.name = "lya-trustedcore-cfc-cpu0",
		.of_match_table = lya_tc_cfc_of_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_tc_cfc_driver);
