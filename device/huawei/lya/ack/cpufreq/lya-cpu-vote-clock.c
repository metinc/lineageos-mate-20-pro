// SPDX-License-Identifier: GPL-2.0-only
/* LYA CPU hardware-vote clocks with experimental fail-closed thermal guard. */
#include <linux/clk-provider.h>
#include <linux/err.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/reboot.h>
#include <linux/workqueue.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/slab.h>
#include <linux/soc/hisilicon/lya-usb-voltage.h>
#include "lya-cpu-vote.h"
#include "lya-cpu-vote-guard.h"
#include "lya-cpu-temperature.h"

struct lya_cpu_vote_state {
	struct device *dev;
	struct device *sensor;
	struct lya_usb_voltage *owner;
	struct mutex lock;
	struct delayed_work monitor;
	struct lya_cpu_vote_guard guard;
	unsigned int desired_khz[3];
};

struct lya_cpu_vote_clock {
	struct clk_hw hw;
	struct lya_cpu_vote_state *state;
	unsigned int domain;
};
#define to_lya_vote_clock(hw) container_of(hw, struct lya_cpu_vote_clock, hw)

/* Caller owns state->lock. Both sensors constrain every domain, so uncertainty
 * about which sensor covers the middle/big pair cannot leave a domain uncapped.
 */
static int lya_guard_sample(struct lya_cpu_vote_state *s, bool *shutdown)
{
	int t0 = 0, t1 = 0, e0, e1;
	bool was_limited = s->guard.limited;
	unsigned int i;

	e0 = lya_cpu_temperature_read(s->sensor, 0, &t0);
	e1 = lya_cpu_temperature_read(s->sensor, 1, &t1);
	*shutdown = lya_cpu_vote_guard_update(&s->guard, e0, t0, e1, t1);
	if (!s->guard.limited && !was_limited)
		return 0;
	for (i = 0; i < ARRAY_SIZE(s->desired_khz); i++) {
		unsigned int cap = lya_cpu_vote_cap(&s->guard, i);
		unsigned int target = s->desired_khz[i];
		int ret;

		if (!target)
			return -EINVAL;
		if (target > cap)
			target = cap;
		ret = lya_cpu_vote_set(s->owner, i, target);
		if (ret)
			return ret;
	}
	return 0;
}

static unsigned long lya_guard_delay(const struct lya_cpu_vote_state *s)
{
	return msecs_to_jiffies(s->guard.stock_cooling ? 250 : 1000);
}

static void lya_guard_poll(struct work_struct *work)
{
	struct lya_cpu_vote_state *s = container_of(to_delayed_work(work),
						    struct lya_cpu_vote_state, monitor);
	bool shutdown;
	int ret;

	mutex_lock(&s->lock);
	ret = lya_guard_sample(s, &shutdown);
	mutex_unlock(&s->lock);
	if (shutdown || ret) {
		dev_emerg(s->dev, "CPU thermal guard: shutdown=%d vote error=%d\n",
			  shutdown, ret);
		__hw_protection_trigger("LYA CPU temperature or clock vote", 5000,
					HWPROT_ACT_SHUTDOWN);
	}
	schedule_delayed_work(&s->monitor, lya_guard_delay(s));
}

static void lya_guard_cancel(void *data)
{
	struct lya_cpu_vote_state *s = data;

	cancel_delayed_work_sync(&s->monitor);
}

static unsigned long lya_vote_recalc_rate(struct clk_hw *hw, unsigned long parent)
{
	struct lya_cpu_vote_clock *c = to_lya_vote_clock(hw);
	unsigned int khz;

	if (lya_cpu_vote_read(c->state->owner, c->domain, &khz))
		return 0;
	return (unsigned long)khz * 1000;
}

static long lya_vote_round_rate(struct clk_hw *hw, unsigned long rate,
			       unsigned long *parent)
{
	struct lya_cpu_vote_clock *c = to_lya_vote_clock(hw);
	u32 offset, encoded;

	if (rate % 1000 || rate / 1000 > U32_MAX ||
	    lya_cpu_vote_encode(c->domain, rate / 1000, &offset, &encoded))
		return -EINVAL;
	/* Huawei exposes the selected OPP as policy frequency and truncates its
	 * hardware vote to 16 MHz. Keep that same request at the CCF boundary.
	 */
	return rate;
}

static int lya_vote_set_rate(struct clk_hw *hw, unsigned long rate,
			     unsigned long parent)
{
	struct lya_cpu_vote_clock *c = to_lya_vote_clock(hw);
	struct lya_cpu_vote_state *s = c->state;
	bool shutdown;
	int ret;

	if (rate % 1000 || rate / 1000 > U32_MAX)
		return -EINVAL;
	mutex_lock(&s->lock);
	ret = lya_guard_sample(s, &shutdown);
	if (!ret && !shutdown && rate / 1000 > lya_cpu_vote_cap(&s->guard, c->domain))
		ret = -EBUSY;
	if (!ret && !shutdown) {
		ret = lya_cpu_vote_set(s->owner, c->domain, rate / 1000);
		if (!ret)
			s->desired_khz[c->domain] = rate / 1000;
	}
	mutex_unlock(&s->lock);
	if (shutdown || (ret && ret != -EBUSY && ret != -ERANGE && ret != -EINVAL))
		__hw_protection_trigger("LYA CPU temperature or clock vote", 5000,
					HWPROT_ACT_SHUTDOWN);
	return shutdown ? -EOVERFLOW : ret;
}

static const struct clk_ops lya_vote_ops = {
	.recalc_rate = lya_vote_recalc_rate,
	.round_rate = lya_vote_round_rate,
	.set_rate = lya_vote_set_rate,
};

/* Readback is quantized to 16 MHz. Select the nearest supported OPP when
 * seeding the restore target; cpufreq makes the same initial correction.
 */
static unsigned int lya_nearest_opp(unsigned int domain, unsigned int khz)
{
	const u32 *table;
	unsigned int count, i, best = 0;

	switch (domain) {
	case 0: table = lya_vote_freqs_little; count = ARRAY_SIZE(lya_vote_freqs_little); break;
	case 1: table = lya_vote_freqs_middle; count = ARRAY_SIZE(lya_vote_freqs_middle); break;
	default: table = lya_vote_freqs_big; count = ARRAY_SIZE(lya_vote_freqs_big); break;
	}
	for (i = 1; i < count; i++) {
		unsigned int distance = table[i] > khz ? table[i] - khz : khz - table[i];
		unsigned int best_distance = table[best] > khz ? table[best] - khz : khz - table[best];

		if (distance < best_distance)
			best = i;
	}
	return table[best];
}

static int lya_cpu_vote_clock_probe(struct platform_device *pdev)
{
	static const char * const names[] = {
		"lya-cpu-vote-little", "lya-cpu-vote-middle", "lya-cpu-vote-big",
	};
	struct device *dev = &pdev->dev;
	struct clk_hw_onecell_data *clocks;
	struct lya_cpu_vote_state *state;
	unsigned int i;
	bool shutdown;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(dev->of_node, "huawei,experimental-cpu-vote"))
		return -EINVAL;
	state = devm_kzalloc(dev, sizeof(*state), GFP_KERNEL);
	if (!state)
		return -ENOMEM;
	state->dev = dev;
	state->guard.stock_cooling = of_property_read_bool(dev->of_node, "huawei,stock-cpu-cooling");
	state->owner = devm_lya_cpu_vote_get(dev);
	if (IS_ERR(state->owner))
		return dev_err_probe(dev, PTR_ERR(state->owner), "PMCTRL vote owner unavailable\n");
	state->sensor = devm_lya_cpu_temperature_get(dev);
	if (IS_ERR(state->sensor))
		return dev_err_probe(dev, PTR_ERR(state->sensor), "CPU temperature sensor unavailable\n");
	mutex_init(&state->lock);
	for (i = 0; i < ARRAY_SIZE(state->desired_khz); i++) {
		unsigned int khz;

		ret = lya_cpu_vote_read(state->owner, i, &khz);
		if (ret || !khz)
			return dev_err_probe(dev, ret ?: -EIO, "cannot read initial CPU vote\n");
		state->desired_khz[i] = lya_nearest_opp(i, khz);
	}
	INIT_DELAYED_WORK(&state->monitor, lya_guard_poll);
	ret = devm_add_action_or_reset(dev, lya_guard_cancel, state);
	if (ret)
		return ret;
	mutex_lock(&state->lock);
	ret = lya_guard_sample(state, &shutdown);
	mutex_unlock(&state->lock);
	if (ret || shutdown) {
		__hw_protection_trigger("LYA CPU temperature or clock vote", 5000,
					HWPROT_ACT_SHUTDOWN);
		return ret ?: -EOVERFLOW;
	}
	schedule_delayed_work(&state->monitor, lya_guard_delay(state));
	clocks = devm_kzalloc(dev, struct_size(clocks, hws, ARRAY_SIZE(names)), GFP_KERNEL);
	if (!clocks)
		return -ENOMEM;
	clocks->num = ARRAY_SIZE(names);
	for (i = 0; i < ARRAY_SIZE(names); i++) {
		struct lya_cpu_vote_clock *c;
		struct clk_init_data init = { .ops = &lya_vote_ops, .flags = CLK_GET_RATE_NOCACHE };

		c = devm_kzalloc(dev, sizeof(*c), GFP_KERNEL);
		if (!c)
			return -ENOMEM;
		init.name = names[i];
		c->hw.init = &init;
		c->state = state;
		c->domain = i;
		ret = devm_clk_hw_register(dev, &c->hw);
		if (ret)
			return ret;
		clocks->hws[i] = &c->hw;
	}
	return devm_of_clk_add_hw_provider(dev, of_clk_hw_onecell_get, clocks);
}

static const struct of_device_id lya_cpu_vote_clock_match[] = {
	{ .compatible = "huawei,kirin980-lya-cpu-vote-clock" }, { }
};
MODULE_DEVICE_TABLE(of, lya_cpu_vote_clock_match);

static struct platform_driver lya_cpu_vote_clock_driver = {
	.probe = lya_cpu_vote_clock_probe,
	.driver = {
		.name = "lya-cpu-vote-clock",
		.of_match_table = lya_cpu_vote_clock_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_cpu_vote_clock_driver);
MODULE_LICENSE("GPL");
