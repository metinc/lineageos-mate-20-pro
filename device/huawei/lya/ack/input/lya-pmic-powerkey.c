// SPDX-License-Identifier: GPL-2.0-only
/* HI6421v700 IRQ adoption and power key, using ACK regmap/input/wake APIs. */
#include <linux/atomic.h>
#include <linux/notifier.h>
#include <linux/of_platform.h>
#include <linux/lya-pmic-vbus.h>
#include <linux/input.h>
#include <linux/gpio/consumer.h>
#include <linux/interrupt.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeirq.h>
#include <linux/property.h>
#include <linux/reboot.h>
#include <linux/regmap.h>
#include <linux/spmi.h>

struct lya_pmic_vbus {
	struct device *dev;
	atomic_t epoch, rises, falls;
	struct atomic_notifier_head clients;
	bool enabled;
};

struct lya_powerkey {
	struct device *dev;
	struct lya_pmic_vbus vbus;
	struct input_dev *input;
	struct regmap_irq_chip chip;
	struct regmap_irq irqs[32];
	struct regmap_irq_chip_data *irq_data;
	struct regmap *map;
	struct spmi_device *pmic;
};

enum { LYA_PMIC_OCP_IRQ = 8, LYA_PMIC_OCP_STATUS = 0x2b5, LYA_PMIC_OCP_BANKS = 8 };

/* Four implemented banks, with a hole between the main and extended IRQs. */
static const unsigned int masks[] = {0x2a2, 0x2a3, 0x2ad, 0x2ae};
static const unsigned int status[] = {0x2b3, 0x2b4, 0x2be, 0x2bf};

static bool irq_register(struct device *dev, unsigned int reg)
{
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(masks); i++)
		if (reg == masks[i] || reg == status[i])
			return true;
	return false;
}

static int key_read(void *ctx, unsigned int reg, unsigned int *value)
{
	u8 byte;
	int ret = spmi_ext_register_readl(ctx, reg, &byte, 1);

	if (!ret)
		*value = byte;
	return ret;
}

static int key_write(void *ctx, unsigned int reg, unsigned int value)
{
	u8 byte = value;

	return spmi_ext_register_writel(ctx, reg, &byte, 1);
}

static const struct regmap_config irq_map = {
	.name = "lya-pmic-irqs", .reg_bits = 16, .val_bits = 8,
	.max_register = 0x2bf, .cache_type = REGCACHE_NONE,
	.readable_reg = irq_register, .writeable_reg = irq_register,
	.reg_read = key_read, .reg_write = key_write,
};

static unsigned int irq_reg(struct regmap_irq_chip_data *data,
			    unsigned int base, int index)
{
	return base == 0x2a2 ? masks[index] : status[index];
}

static void init_irqs(struct regmap_irq *irqs, unsigned int count)
{
	unsigned int i, hardware;

	for (i = 0; i < count; i++) {
		hardware = i < 2 ? 7 - i : i < 8 ? i - 2 : i;
		irqs[i].reg_offset = hardware / 8;
		irqs[i].mask = BIT(hardware % 8);
	}
}

static irqreturn_t key_event(int irq, void *data)
{
	struct lya_powerkey *key = data;
	bool down = irq == regmap_irq_get_virq(key->irq_data, 0);

	pm_wakeup_event(key->dev, 4000);
	input_report_key(key->input, KEY_POWER, down);
	input_sync(key->input);
	return IRQ_HANDLED;
}

/* IRQ0 bits 1/2 are the installed HI6421v700 20ms VBUS rise/fall latches.
 * Internal indices 3/4 map to those hardware bits; key indices 0/1 stay intact.
 * Publish an epoch before notification, including both edges of a short pulse.
 */
static irqreturn_t vbus_event(int irq, void *data)
{
	struct lya_powerkey *key = data;
	bool rise = irq == regmap_irq_get_virq(key->irq_data, 3);

	atomic_inc(&key->vbus.epoch);
	atomic_inc(rise ? &key->vbus.rises : &key->vbus.falls);
	pm_wakeup_event(key->dev, 4000);
	atomic_notifier_call_chain(&key->vbus.clients,
				  rise ? LYA_PMIC_VBUS_RISE : LYA_PMIC_VBUS_FALL, &key->vbus);
	return IRQ_HANDLED;
}

static ssize_t vbus_state_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_powerkey *key = dev_get_drvdata(dev);

	return sysfs_emit(buf, "enabled=%u epoch=%u rises=%u falls=%u\n", key->vbus.enabled,
		(unsigned int)atomic_read(&key->vbus.epoch),
		(unsigned int)atomic_read(&key->vbus.rises),
		(unsigned int)atomic_read(&key->vbus.falls));
}
static DEVICE_ATTR_RO(vbus_state);

static ssize_t rf_supply_state_show(struct device *dev, struct device_attribute *attr,
				    char *buf)
{
	/* Control and selector register pairs from the installed modem DT. */
	static const struct {
		const char *name;
		unsigned int control, selector;
	} outputs[] = {
		{ "ldo1", 0x17, 0x5b }, { "ldo3", 0x1a, 0x5d },
		{ "ldo14", 0x23, 0x66 }, { "ldo22", 0x29, 0x6c },
		{ "ldo28", 0x2f, 0x72 },
		{ "rf0_xo", 0x3f, 0x189 }, { "rf1_xo", 0x40, 0x18a },
	};
	struct lya_powerkey *key = dev_get_drvdata(dev);
	unsigned int i, control, selector;
	ssize_t count = 0;
	int ret;

	for (i = 0; i < ARRAY_SIZE(outputs); i++) {
		ret = key_read(key->pmic, outputs[i].control, &control);
		if (ret)
			return ret;
		ret = key_read(key->pmic, outputs[i].selector, &selector);
		if (ret)
			return ret;
		count += sysfs_emit_at(buf, count, "%s %02x %02x\n",
				       outputs[i].name, control, selector);
	}
	return count;
}
static DEVICE_ATTR_ADMIN_RO(rf_supply_state);

static struct attribute *lya_pmic_attrs[] = {
	&dev_attr_vbus_state.attr,
	&dev_attr_rf_supply_state.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_pmic);

static void put_pmic(void *data)
{
	put_device(data);
}

static void clear_wake(void *data)
{
	struct device *dev = data;

	dev_pm_clear_wake_irq(dev);
	device_init_wakeup(dev, false);
}

static struct platform_device *lya_pmic_find_provider(struct device *consumer,
						     const char *property)
{
	struct device_node *np;
	struct platform_device *provider;

	np = of_parse_phandle(consumer->of_node, property, 0);
	if (!np)
		return ERR_PTR(-EINVAL);
	if (!of_device_is_compatible(np, "huawei,lya-pmic-powerkey")) {
		of_node_put(np);
		return ERR_PTR(-EINVAL);
	}
	provider = of_find_device_by_node(np);
	of_node_put(np);
	if (!provider)
		return ERR_PTR(-EPROBE_DEFER);
	if (!device_is_bound(&provider->dev) || !platform_get_drvdata(provider)) {
		put_device(&provider->dev);
		return ERR_PTR(-EPROBE_DEFER);
	}
	return provider;
}

struct lya_pmic_vbus *devm_lya_pmic_vbus_get(struct device *consumer)
{
	struct platform_device *provider = lya_pmic_find_provider(consumer, "hisilicon,vbus-events");
	struct lya_powerkey *key;
	int ret;

	if (IS_ERR(provider))
		return ERR_CAST(provider);
	key = platform_get_drvdata(provider);
	if (!key->vbus.enabled) {
		put_device(&provider->dev);
		return ERR_PTR(-EOPNOTSUPP);
	}
	ret = devm_add_action_or_reset(consumer, put_pmic, &provider->dev);
	if (ret)
		return ERR_PTR(ret);
	if (!device_link_add(consumer, &provider->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return ERR_PTR(-ENOMEM);
	return &key->vbus;
}
EXPORT_SYMBOL_GPL(devm_lya_pmic_vbus_get);

static int lya_pmic_request_irq(struct device *consumer, struct lya_powerkey *key,
			       unsigned int index, const char *name,
			       irq_handler_t thread, void *data)
{
	const struct regmap_irq *line = &key->irqs[index];
	unsigned int mask;
	int irq, ret;

	irq = regmap_irq_get_virq(key->irq_data, index);
	if (irq <= 0)
		return irq ?: -ENXIO;
	ret = devm_request_threaded_irq(consumer, irq, NULL, thread, IRQF_ONESHOT,
					name, data);
	if (ret)
		return ret;

	ret = regmap_read(key->map, masks[line->reg_offset], &mask);
	if (ret || (mask & line->mask)) {
		devm_free_irq(consumer, irq, data);
		return ret ? ret : -EIO;
	}
	return irq;
}

static struct platform_device *lya_pmic_get_irq_owner(struct device *consumer)
{
	struct platform_device *provider =
		lya_pmic_find_provider(consumer, "hisilicon,pmic-irqs");
	int ret;

	if (IS_ERR(provider))
		return provider;
	ret = devm_add_action_or_reset(consumer, put_pmic, &provider->dev);
	if (ret)
		return ERR_PTR(ret);
	if (!device_link_add(consumer, &provider->dev, DL_FLAG_AUTOREMOVE_CONSUMER)) {
		devm_release_action(consumer, put_pmic, &provider->dev);
		return ERR_PTR(-ENOMEM);
	}
	return provider;
}

int devm_lya_pmic_sim_request_irq(struct device *consumer, unsigned int slot,
				irq_handler_t thread, void *data)
{
	static const unsigned int indices[] = { 11, 13 };
	static const char * const names[] = { "lya-sim0-hpd", "lya-sim1-hpd" };
	struct platform_device *provider;
	int ret;

	if (slot >= ARRAY_SIZE(indices) || !thread)
		return -EINVAL;

	provider = lya_pmic_get_irq_owner(consumer);
	if (IS_ERR(provider))
		return PTR_ERR(provider);
	ret = lya_pmic_request_irq(consumer, platform_get_drvdata(provider),
				  indices[slot], names[slot], thread, data);
	if (ret < 0)
		devm_release_action(consumer, put_pmic, &provider->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(devm_lya_pmic_sim_request_irq);

struct lya_pmic_ocp {
	struct lya_powerkey *key;
	lya_pmic_ocp_notify_t notify;
	void *data;
};

static int lya_pmic_read_ocp(struct spmi_device *pmic, u64 *events)
{
	unsigned int bank;
	u64 snapshot = 0;
	u8 value;
	int ret;

	for (bank = 0; bank < LYA_PMIC_OCP_BANKS; bank++) {
		ret = spmi_ext_register_readl(pmic, LYA_PMIC_OCP_STATUS + bank, &value, 1);
		if (ret)
			return ret;
		snapshot |= (u64)value << (8 * bank);
	}
	*events = snapshot;
	return 0;
}

static irqreturn_t lya_pmic_ocp_event(int irq, void *data)
{
	struct lya_pmic_ocp *ocp = data;
	struct lya_powerkey *key = ocp->key;
	u64 events;
	int ret;

	ret = lya_pmic_read_ocp(key->pmic, &events);
	if (!ret && !events)
		return IRQ_HANDLED;

	/* Keep the fault latches for diagnosis. ACK leaves rail control to the PMIC
	 * and shuts down on a confirmed fault or an unreadable fault snapshot.
	 */
	disable_irq_nosync(irq);
	if (ret) {
		dev_err(key->dev, "PMIC overcurrent status read failed: %d\n", ret);
	} else {
		dev_err(key->dev, "PMIC overcurrent status: %#llx\n", events);
		ocp->notify(ocp->data, events);
	}
	__hw_protection_trigger("LYA PMIC overcurrent", 5000, HWPROT_ACT_SHUTDOWN);
	return IRQ_HANDLED;
}

int devm_lya_pmic_modem_ocp_request(struct device *consumer, lya_pmic_ocp_notify_t notify,
				   void *data)
{
	struct platform_device *provider;
	struct lya_pmic_ocp *ocp;
	u64 events;
	int ret;

	if (!notify)
		return -EINVAL;
	ocp = devm_kzalloc(consumer, sizeof(*ocp), GFP_KERNEL);
	if (!ocp)
		return -ENOMEM;
	provider = lya_pmic_get_irq_owner(consumer);
	if (IS_ERR(provider))
		return PTR_ERR(provider);

	ocp->key = platform_get_drvdata(provider);
	ocp->notify = notify;
	ocp->data = data;
	ret = lya_pmic_read_ocp(ocp->key->pmic, &events);
	if (ret || events) {
		ret = ret ?: -EBUSY;
		goto put_provider;
	}

	ret = lya_pmic_request_irq(consumer, ocp->key, LYA_PMIC_OCP_IRQ,
				  "lya-modem-ocp", lya_pmic_ocp_event, ocp);
	if (ret > 0)
		return 0;

put_provider:
	devm_release_action(consumer, put_pmic, &provider->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(devm_lya_pmic_modem_ocp_request);

unsigned int lya_pmic_vbus_epoch(struct lya_pmic_vbus *events)
{
	return (unsigned int)atomic_read(&events->epoch);
}
EXPORT_SYMBOL_GPL(lya_pmic_vbus_epoch);

struct lya_vbus_subscription {
	struct lya_pmic_vbus *events;
	struct notifier_block *notifier;
};

void lya_pmic_vbus_unsubscribe(struct lya_pmic_vbus *events, struct notifier_block *notifier)
{
	atomic_notifier_chain_unregister(&events->clients, notifier);
}
EXPORT_SYMBOL_GPL(lya_pmic_vbus_unsubscribe);

static void lya_vbus_unsubscribe(void *data)
{
	struct lya_vbus_subscription *client = data;

	lya_pmic_vbus_unsubscribe(client->events, client->notifier);
}

int devm_lya_pmic_vbus_subscribe(struct device *consumer, struct lya_pmic_vbus *events,
			       struct notifier_block *notifier)
{
	struct lya_vbus_subscription *client;
	int ret;

	if (!events || !notifier || !notifier->notifier_call)
		return -EINVAL;
	client = devm_kzalloc(consumer, sizeof(*client), GFP_KERNEL);
	if (!client)
		return -ENOMEM;
	client->events = events;
	client->notifier = notifier;
	ret = atomic_notifier_chain_register(&events->clients, notifier);
	if (ret)
		return ret;
	return devm_add_action_or_reset(consumer, lya_vbus_unsubscribe, client);
}
EXPORT_SYMBOL_GPL(devm_lya_pmic_vbus_subscribe);

static int lya_powerkey_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *np;
	struct spmi_device *pmic;
	struct lya_powerkey *key;
	struct regmap *map;
	struct gpio_desc *line;
	static const unsigned int indices[] = { 0, 1, 3, 4 };
	static const char * const names[] = { "lya-power-down", "lya-power-up",
		"lya-vbus-connect", "lya-vbus-disconnect" };
	unsigned int i, value;
	int parent, irq, ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	np = of_parse_phandle(dev->of_node, "hisilicon,pmic", 0);
	if (!np)
		return -EINVAL;
	pmic = spmi_find_device_by_of_node(np);
	of_node_put(np);
	if (!pmic)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(dev, put_pmic, &pmic->dev);
	if (ret)
		return ret;
	if (pmic->usid != 9 || !device_property_read_bool(&pmic->ctrl->dev, "hisilicon,allow-writes"))
		return -EPERM;
	if (!device_is_bound(&pmic->dev))
		return -EPROBE_DEFER;
	if (!device_link_add(dev, &pmic->dev, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;
	parent = platform_get_irq(pdev, 0);
	if (parent < 0)
		return parent;
	line = devm_gpiod_get(dev, "irq", GPIOD_IN);
	if (IS_ERR(line))
		return dev_err_probe(dev, PTR_ERR(line), "PMIC IRQ GPIO unavailable\n");
	if (gpiod_to_irq(line) != parent)
		return -EINVAL;
	key = devm_kzalloc(dev, sizeof(*key), GFP_KERNEL);
	if (!key)
		return -ENOMEM;
	key->dev = dev;
	key->vbus.dev = dev;
	key->vbus.enabled = of_property_read_bool(dev->of_node, "huawei,vbus-events");
	ATOMIC_INIT_NOTIFIER_HEAD(&key->vbus.clients);
	key->input = devm_input_allocate_device(dev);
	if (!key->input)
		return -ENOMEM;
	key->input->name = "LYA PMIC Power Key";
	key->input->phys = "lya-pmic/input0";
	key->input->id.bustype = BUS_HOST;
	input_set_capability(key->input, EV_KEY, KEY_POWER);
	ret = input_register_device(key->input);
	if (ret)
		return ret;
	map = devm_regmap_init(dev, NULL, pmic, &irq_map);
	if (IS_ERR(map))
		return PTR_ERR(map);
	key->map = map;
	key->pmic = pmic;
	/* Internal domain indices 0/1 are press/release, in that order.
	 * Huawei explicitly handles this pair before scanning remaining bits.
	 * Describing all implemented bits masks unclaimed sources on adoption,
	 * as Huawei's pmic_irq_prc does; no reset/rail/threshold registers change. */
	init_irqs(key->irqs, ARRAY_SIZE(key->irqs));
	key->chip = (struct regmap_irq_chip) {
		.name = "lya-pmic", .status_base = 0x2b3, .ack_base = 0x2b3,
		.mask_base = 0x2a2, .num_regs = 4, .init_ack_masked = true,
		.irqs = key->irqs, .num_irqs = ARRAY_SIZE(key->irqs),
		.get_irq_reg = irq_reg,
	};
	ret = devm_regmap_add_irq_chip(dev, map, parent, IRQF_ONESHOT,
				     0, &key->chip, &key->irq_data);
	if (ret)
		return dev_err_probe(dev, ret, "PMIC IRQ adoption failed\n");
	for (i = 0; i < (key->vbus.enabled ? 4 : 2); i++) {
		irq = regmap_irq_get_virq(key->irq_data, indices[i]);
		if (irq < 0)
			return irq;
		ret = devm_request_any_context_irq(dev, irq, i < 2 ? key_event : vbus_event, IRQF_ONESHOT,
						 names[i], key);
		if (ret < 0)
			return ret;
	}
	/* IRQ registration updates the mask through regmap-irq. Confirm the
	 * secure service actually accepted it before advertising key wake. */
	for (i = 0; i < ARRAY_SIZE(masks); i++) {
		ret = regmap_read(map, masks[i], &value);
		if (ret || value != (i ? 0xff : key->vbus.enabled ? 0x39 : 0x3f))
			return dev_err_probe(dev, ret ? ret : -EIO,
					     "PMIC key mask readback failed\n");
	}
	ret = device_init_wakeup(dev, true);
	if (ret)
		return ret;
	ret = devm_add_action_or_reset(dev, clear_wake, dev);
	if (ret)
		return ret;
	ret = dev_pm_set_wake_irq(dev, parent);
	if (ret)
		return ret;
	platform_set_drvdata(pdev, key);
	if (IS_ENABLED(CONFIG_PSTORE_CONSOLE)) {
		/* Huawei's Kirin980 reset-reason byte is PMIC_HRST_REG13. */
		ret = key_read(pmic, 0x303, &value);
		if (ret)
			dev_warn(dev, "PMIC reset reason read failed: %d\n", ret);
		else
			dev_notice(dev, "PMIC reset reason register: 0x%02x\n", value);
	}
	dev_info(dev, "PMIC key down/up on GPIO22.1, parent IRQ %d\n", parent);
	return 0;
}

static const struct of_device_id key_match[] = {
	{ .compatible = "huawei,lya-pmic-powerkey" }, {}
};
MODULE_DEVICE_TABLE(of, key_match);
static struct platform_driver key_driver = {
	.probe = lya_powerkey_probe,
	.driver = { .name = "lya-pmic-powerkey", .of_match_table = key_match,
		.dev_groups = lya_pmic_groups,
		.suppress_bind_attrs = true },
};
module_platform_driver(key_driver);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("LYA HI6421v700 power key and native wake IRQ");
