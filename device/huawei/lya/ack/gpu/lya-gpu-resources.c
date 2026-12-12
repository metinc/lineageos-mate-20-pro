// SPDX-License-Identifier: GPL-2.0-only
/* Experimental Kirin980 Mali clock and power resources for Panfrost. */
#include <linux/bitfield.h>
#include <linux/clk-provider.h>
#include <linux/cpufreq.h>
#include <linux/device.h>
#include <linux/io.h>
#include <linux/jiffies.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/pm_qos.h>
#include <linux/reboot.h>
#include <linux/regulator/consumer.h>
#include <linux/regulator/driver.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/thermal.h>
#include <linux/soc/hisilicon/lya-usb-voltage.h>
#include <linux/soc/hisilicon/lya-gpu-pctrl.h>
#include <linux/workqueue.h>
#include "lya-cpu-temperature.h"
#include "lya-gpu-vote.h"
#include "lya-gpu-thermal.h"

/* Conservative bring-up limits, not a calibrated Huawei thermal policy. */
#define LYA_GPU_START_LIMIT_MC 75000
#define LYA_GPU_RUNTIME_IDLE_LIMIT_MC (LYA_GPU_START_LIMIT_MC - 2000)
#define LYA_GPU_SHUTDOWN_MC 85000
#define LYA_GPU_FORCE_SHUTDOWN_MS 5000
#define LYA_DDR_STATUS 0x41c
#define LYA_DDR_INDEX GENMASK(11, 8)

struct lya_gpu_resources {
	struct device *dev;
	struct device *sensor;
	struct lya_usb_voltage *owner;
	struct lya_hwlocks *pctrl;
	void __iomem *ddr_status;
	struct clk_hw clock;
	struct mutex lock;
	struct delayed_work thermal_work;
	bool clock_ready;
	bool enabled;
	bool faulted;
	unsigned long cooling_state;
	bool thermal_limited;
	bool headroom_enabled;
	bool headroom_fallback;
	bool headroom_recover;
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	bool stock_cooling;
	bool stock_smoothing;
	bool headroom_feedback;
	struct lya_gpu_headroom_feedback feedback;
#endif
	unsigned long headroom_recover_after;
	unsigned int headroom_recoveries;
	unsigned int max_khz, requested_khz, soft_cap_khz;
	unsigned int rate_khz, result_khz;
	bool cpu_budget_enabled;
	struct notifier_block cpu_budget_notifier;
	struct cpufreq_policy *cpu_budget_policy;
	struct freq_qos_request cpu_budget_request;
};

static unsigned int lya_gpu_guard_poll_ms(const struct lya_gpu_resources *r)
{
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	if (r->stock_cooling)
		return 100;
#endif
	return lya_gpu_thermal_poll_ms(r->headroom_enabled && !r->headroom_fallback,
				       r->requested_khz);
}

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
/* Caller holds r->lock. The CPUFreq notifier queues its own policy update. */
static void lya_gpu_release_cpu_budget(struct lya_gpu_resources *r)
{
	if (!r->cpu_budget_policy)
		return;

	freq_qos_remove_request(&r->cpu_budget_request);
	r->cpu_budget_policy = NULL;
}

static int lya_gpu_cpu_budget_policy_event(struct notifier_block *nb,
					  unsigned long event, void *policy)
{
	struct lya_gpu_resources *r =
		container_of(nb, struct lya_gpu_resources, cpu_budget_notifier);

	if (event == CPUFREQ_REMOVE_POLICY) {
		mutex_lock(&r->lock);
		if (r->cpu_budget_policy == policy)
			lya_gpu_release_cpu_budget(r);
		mutex_unlock(&r->lock);
	}
	return NOTIFY_DONE;
}

static void lya_gpu_unregister_cpu_budget(void *data)
{
	struct lya_gpu_resources *r = data;

	cpufreq_unregister_notifier(&r->cpu_budget_notifier, CPUFREQ_POLICY_NOTIFIER);
}

static void lya_gpu_update_cpu_budget(struct lya_gpu_resources *r)
{
	struct cpufreq_policy *policy;
	bool capped = !!r->cpu_budget_policy;
	int temperature;

	if (!r->cpu_budget_enabled || !r->enabled || r->faulted ||
	    !lya_gpu_cpu_budget_requested(capped, r->requested_khz) ||
	    lya_cpu_temperature_read(r->sensor, 1, &temperature) ||
	    !lya_gpu_cpu_budget(capped, r->requested_khz, temperature)) {
		lya_gpu_release_cpu_budget(r);
		return;
	}

	if (capped)
		return;

	policy = cpufreq_cpu_get(6);
	if (!policy)
		return;
	if (cpumask_weight(policy->related_cpus) != 2 ||
	    !cpumask_test_cpu(6, policy->related_cpus) ||
	    !cpumask_test_cpu(7, policy->related_cpus) ||
	    freq_qos_add_request(&policy->constraints, &r->cpu_budget_request,
				 FREQ_QOS_MAX, LYA_GPU_BIG_CPU_CAP_KHZ) < 0) {
		cpufreq_cpu_put(policy);
		return;
	}
	r->cpu_budget_policy = policy;
	cpufreq_cpu_put(policy);
}

static void lya_gpu_update_headroom(struct lya_gpu_resources *r, int temp)
{
	unsigned long now;

	if (!r->headroom_enabled)
		return;
	if (r->thermal_limited || r->cooling_state) {
		if (!r->headroom_fallback)
			r->soft_cap_khz = 0;
		r->headroom_fallback = true;
		r->headroom_recover_after = 0;
		r->feedback.reviewed_mc = 0;
		return;
	}
	if (!r->headroom_recover || !r->headroom_fallback)
		return;
	/* Let the normal guards release before timing a cooler interval. */
	now = jiffies;
	if (!r->enabled || temp > LYA_GPU_HEADROOM_RECOVERY_MC) {
		r->headroom_recover_after = 0;
	} else if (!r->headroom_recover_after) {
		r->headroom_recover_after = now + msecs_to_jiffies(LYA_GPU_HEADROOM_RECOVERY_MS);
	} else if (time_after_eq(now, r->headroom_recover_after)) {
		r->headroom_recover_after = 0;
		r->headroom_fallback = false;
		r->headroom_recoveries++;
	}
}
#endif

static int lya_gpu_check_temperature(struct lya_gpu_resources *r, int limit)
{
	int temp, ret = lya_gpu_temperature_read(r->sensor, &temp);

	if (ret)
		return ret;
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	if (r->stock_cooling) {
		r->thermal_limited = lya_gpu_thermal_limit(r->thermal_limited, temp,
							  LYA_GPU_STOCK_TRIP_MC);
		if (r->stock_smoothing)
			r->soft_cap_khz = lya_gpu_stock_smooth_cap(r->soft_cap_khz, temp);
		else
			r->soft_cap_khz = lya_gpu_stock_soft_cap(temp);
	} else {
		r->thermal_limited = lya_gpu_thermal_limit(r->thermal_limited, temp,
							  LYA_GPU_DEFAULT_TRIP_MC);
		lya_gpu_update_headroom(r, temp);
		if (r->max_khz > LYA_GPU_NEAR_TRIP_KHZ) {
			if (!r->headroom_enabled || r->headroom_fallback)
				r->soft_cap_khz = lya_gpu_soft_cap(r->soft_cap_khz, temp);
			else if (r->headroom_feedback)
				r->soft_cap_khz = lya_gpu_headroom_feedback_cap(&r->feedback,
					r->soft_cap_khz, r->requested_khz, temp, jiffies,
					msecs_to_jiffies(LYA_GPU_HEADROOM_REVIEW_MS));
			else
				r->soft_cap_khz = lya_gpu_headroom_cap(r->soft_cap_khz, temp);
		}
	}
#endif
	return temp >= limit ? -EOVERFLOW : 0;
}

/* Caller owns r->lock. Read back every vote, including repeated guard polls.
 * An aggregate firmware vote above our cap is a failed cap, not success.
 */
static int lya_gpu_apply_vote(struct lya_gpu_resources *r, unsigned int *actual)
{
	unsigned int target = LYA_GPU_SELECTED_KHZ;
	int ret;

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	target = lya_gpu_thermal_target(r->cooling_state, r->thermal_limited,
				       r->soft_cap_khz, r->requested_khz);
	ret = lya_gpu_vote_set(r->owner, target, actual);
#else
	ret = lya_gpu_vote_min(r->owner, actual);
#endif
	if (ret)
		return ret;
	r->result_khz = *actual;
	if (!*actual || *actual > (target / 16000U) * 16000U)
		return -EBUSY;
	WRITE_ONCE(r->rate_khz, target);
	return 0;
}

static int lya_gpu_clock_prepare(struct clk_hw *hw)
{
	struct lya_gpu_resources *r = container_of(hw, struct lya_gpu_resources, clock);
	unsigned int actual;
	int ret;

	mutex_lock(&r->lock);
	ret = r->faulted ? -EIO : lya_gpu_check_temperature(r, LYA_GPU_START_LIMIT_MC);
	if (!ret)
		ret = lya_gpu_apply_vote(r, &actual);
	/* A competing firmware vote can keep the GPU faster than requested.
	 * Do not allow GPU access until the limited bring-up vote is effective.
	 */
	if (!ret)
		r->clock_ready = true;
	mutex_unlock(&r->lock);
	if (!ret)
		dev_info(r->dev, "GPU selected vote %u kHz, result %u kHz\n", r->rate_khz, actual);
	return ret;
}

static void lya_gpu_clock_unprepare(struct clk_hw *hw)
{
	struct lya_gpu_resources *r = container_of(hw, struct lya_gpu_resources, clock);

	mutex_lock(&r->lock);
	r->clock_ready = false;
	mutex_unlock(&r->lock);
}

static unsigned long lya_gpu_clock_rate(struct clk_hw *hw, unsigned long parent)
{
	struct lya_gpu_resources *r = container_of(hw, struct lya_gpu_resources, clock);

	/*
	 * With devfreq, CCF tracks its request even while cooling caps the vote.
	 * Keep both values so cooling cannot swallow a change in the request.
	 */
	if (r->max_khz)
		return READ_ONCE(r->requested_khz) * 1000UL;
	return READ_ONCE(r->rate_khz) * 1000UL;
}

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
static long lya_gpu_clock_round_rate(struct clk_hw *hw, unsigned long rate,
				    unsigned long *parent_rate)
{
	struct lya_gpu_resources *r = container_of(hw, struct lya_gpu_resources, clock);

	return lya_gpu_round_vote(min(rate / 1000, (unsigned long)r->max_khz)) * 1000UL;
}

static int lya_gpu_clock_set_rate(struct clk_hw *hw, unsigned long rate,
				 unsigned long parent_rate)
{
	struct lya_gpu_resources *r = container_of(hw, struct lya_gpu_resources, clock);
	unsigned int khz = rate / 1000;
	unsigned int actual, previous;
	bool shutdown = false;
	int ret;

	if (rate != khz * 1000UL || khz > r->max_khz || khz != lya_gpu_round_vote(khz))
		return -EINVAL;

	mutex_lock(&r->lock);
	if (r->faulted) {
		ret = -EIO;
		goto unlock;
	}
	previous = r->requested_khz;
	WRITE_ONCE(r->requested_khz, khz);
	ret = lya_gpu_check_temperature(r, r->enabled ? LYA_GPU_SHUTDOWN_MC :
							 LYA_GPU_START_LIMIT_MC);
	if (!ret && r->clock_ready)
		ret = lya_gpu_apply_vote(r, &actual);
	if (ret) {
		WRITE_ONCE(r->requested_khz, previous);
		if (r->enabled) {
			r->faulted = true;
			shutdown = true;
		}
	}
unlock:
	mutex_unlock(&r->lock);
	if (shutdown)
		__hw_protection_trigger("LYA GPU frequency change failed",
					LYA_GPU_FORCE_SHUTDOWN_MS,
					HWPROT_ACT_SHUTDOWN);
	return ret;
}

static const struct clk_ops lya_gpu_scaling_clock_ops = {
	.prepare = lya_gpu_clock_prepare,
	.unprepare = lya_gpu_clock_unprepare,
	.recalc_rate = lya_gpu_clock_rate,
	.round_rate = lya_gpu_clock_round_rate,
	.set_rate = lya_gpu_clock_set_rate,
};
#endif

static const struct clk_ops lya_gpu_clock_ops = {
	.prepare = lya_gpu_clock_prepare,
	.unprepare = lya_gpu_clock_unprepare,
	.recalc_rate = lya_gpu_clock_rate,
};

static void lya_gpu_thermal_poll(struct work_struct *work)
{
	struct lya_gpu_resources *r = container_of(to_delayed_work(work),
						struct lya_gpu_resources, thermal_work);
	bool shutdown = false;
	unsigned int actual = 0;
	int ret = 0;

	mutex_lock(&r->lock);
	if (r->enabled) {
		ret = lya_gpu_check_temperature(r, LYA_GPU_SHUTDOWN_MC);
		if (!ret)
			ret = lya_gpu_apply_vote(r, &actual);
		if (ret) {
			r->faulted = true;
			shutdown = true;
		} else {
			schedule_delayed_work(&r->thermal_work,
					      msecs_to_jiffies(lya_gpu_guard_poll_ms(r)));
		}
	}
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	lya_gpu_update_cpu_budget(r);
#endif
	mutex_unlock(&r->lock);
	if (shutdown) {
		dev_emerg(r->dev, "GPU temperature/vote guard triggered: %d\n", ret);
		/* A userspace shutdown command may start successfully and then hang.
		 * Arm the kernel's emergency fallback as well; this remains a
		 * bring-up guard, not a validated thermal management policy.
		 */
		__hw_protection_trigger("LYA GPU temperature or clock vote",
					LYA_GPU_FORCE_SHUTDOWN_MS,
					HWPROT_ACT_SHUTDOWN);
	}
}

static int lya_gpu_regulator_enable(struct regulator_dev *reg)
{
	struct lya_gpu_resources *r = rdev_get_drvdata(reg);
	bool power_uncertain = false;
	unsigned int actual;
	int ret;

	mutex_lock(&r->lock);
	ret = r->faulted ? -EIO : lya_gpu_check_temperature(r, LYA_GPU_START_LIMIT_MC);
	if (!ret && !r->clock_ready)
		ret = -EAGAIN;
	/* Firmware can change the aggregate vote after clock prepare. Recheck
	 * immediately before enabling PCTRL or requesting GPU power. */
	if (!ret)
		ret = lya_gpu_apply_vote(r, &actual);
	if (!ret)
		ret = lya_gpu_pctrl_set(r->pctrl, true);
	if (!ret) {
		ret = lya_gpu_power_set(r->owner, true);
		/* A failed firmware transaction may have changed the domain state.
		 * Keep PCTRL active and refuse retries until the next boot.
		 */
		if (ret) {
			r->faulted = true;
			power_uncertain = true;
		}
	}
	if (!ret) {
		r->enabled = true;
		schedule_delayed_work(&r->thermal_work,
				      msecs_to_jiffies(lya_gpu_guard_poll_ms(r)));
	}
	mutex_unlock(&r->lock);
	/* A timeout can leave firmware power state unknown, without a running
	 * thermal monitor. Do not leave that unmonitored state behind.
	 */
	if (power_uncertain)
		__hw_protection_trigger("LYA GPU power-on state unknown",
					LYA_GPU_FORCE_SHUTDOWN_MS,
					HWPROT_ACT_SHUTDOWN);
	return ret;
}

bool lya_gpu_runtime_idle_ready(struct regulator *supply)
{
	struct lya_gpu_resources *r = regulator_get_drvdata(supply);
	bool ready;
	int temperature;

	if (!r)
		return false;
	mutex_lock(&r->lock);
	/* Leave enough headroom for the next guarded power-on. */
	ready = !r->faulted && !lya_gpu_temperature_read(r->sensor, &temperature) &&
		temperature < LYA_GPU_RUNTIME_IDLE_LIMIT_MC;
	mutex_unlock(&r->lock);
	return ready;
}
EXPORT_SYMBOL_GPL(lya_gpu_runtime_idle_ready);

static int lya_gpu_regulator_disable(struct regulator_dev *reg)
{
	struct lya_gpu_resources *r = rdev_get_drvdata(reg);
	int ret;

	mutex_lock(&r->lock);
	ret = lya_gpu_power_set(r->owner, false);
	if (!ret)
		ret = lya_gpu_pctrl_set(r->pctrl, false);
	if (!ret)
		r->enabled = false;
	else
		r->faulted = true;
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	r->headroom_recover_after = 0;
	r->feedback.reviewed_mc = 0;
	lya_gpu_release_cpu_budget(r);
#endif
	mutex_unlock(&r->lock);
	if (ret)
		__hw_protection_trigger("LYA GPU power-off state unknown",
					LYA_GPU_FORCE_SHUTDOWN_MS,
					HWPROT_ACT_SHUTDOWN);
	return ret;
}

static int lya_gpu_regulator_is_enabled(struct regulator_dev *reg)
{
	struct lya_gpu_resources *r = rdev_get_drvdata(reg);

	return READ_ONCE(r->enabled);
}

static const struct regulator_ops lya_gpu_regulator_ops = {
	.enable = lya_gpu_regulator_enable,
	.disable = lya_gpu_regulator_disable,
	.is_enabled = lya_gpu_regulator_is_enabled,
};
static const struct regulator_desc lya_gpu_regulator_desc = {
	.name = "lya-gpu-power",
	.of_match = "lya-gpu-power",
	.ops = &lya_gpu_regulator_ops,
	.type = REGULATOR_VOLTAGE,
	.owner = THIS_MODULE,
};

static void lya_gpu_cancel_monitor(void *data)
{
	struct lya_gpu_resources *r = data;

	cancel_delayed_work_sync(&r->thermal_work);
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	mutex_lock(&r->lock);
	lya_gpu_release_cpu_budget(r);
	mutex_unlock(&r->lock);
#endif
}

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
static int lya_gpu_cooling_max(struct thermal_cooling_device *cdev, unsigned long *state)
{
	*state = 1;
	return 0;
}

static int lya_gpu_cooling_get(struct thermal_cooling_device *cdev, unsigned long *state)
{
	struct lya_gpu_resources *r = cdev->devdata;

	*state = READ_ONCE(r->cooling_state);
	return 0;
}

static int lya_gpu_cooling_set(struct thermal_cooling_device *cdev, unsigned long state)
{
	struct lya_gpu_resources *r = cdev->devdata;
	unsigned int actual;
	int ret = 0;

	if (state > 1)
		return -EINVAL;
	mutex_lock(&r->lock);
	if (r->faulted) {
		ret = -EIO;
	} else {
		r->cooling_state = state;
		if (r->clock_ready || r->enabled) {
			ret = lya_gpu_check_temperature(r, LYA_GPU_SHUTDOWN_MC);
			if (!ret)
				ret = lya_gpu_apply_vote(r, &actual);
			if (ret)
				r->faulted = true;
		}
	}
	mutex_unlock(&r->lock);
	if (ret)
		__hw_protection_trigger("LYA GPU cooling cap failed",
					LYA_GPU_FORCE_SHUTDOWN_MS, HWPROT_ACT_SHUTDOWN);
	return ret;
}

static const struct thermal_cooling_device_ops lya_gpu_cooling_ops = {
	.get_max_state = lya_gpu_cooling_max,
	.get_cur_state = lya_gpu_cooling_get,
	.set_cur_state = lya_gpu_cooling_set,
};
#endif

static ssize_t thermal_state_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_gpu_resources *r = dev_get_drvdata(dev);
	ssize_t size;

	mutex_lock(&r->lock);
	size = sysfs_emit(buf, "enabled=%u faulted=%u cooling_state=%lu sensor_limited=%u target_khz=%u last_result_khz=%u requested_khz=%u\n",
			r->enabled, r->faulted, r->cooling_state, r->thermal_limited,
			r->rate_khz, r->result_khz, r->requested_khz);
	mutex_unlock(&r->lock);
	return size;
}
static DEVICE_ATTR_RO(thermal_state);

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
static ssize_t thermal_headroom_show(struct device *dev, struct device_attribute *attr,
				    char *buf)
{
	struct lya_gpu_resources *r = dev_get_drvdata(dev);
	ssize_t size;

	mutex_lock(&r->lock);
	if (r->headroom_feedback)
		size = sysfs_emit(buf,
			"enabled=1 fallback=%u recover=1 recoveries=%u feedback=1 raises=%u reductions=%u\n",
			r->headroom_fallback, r->headroom_recoveries,
			r->feedback.raises, r->feedback.reductions);
	else if (r->headroom_recover)
		size = sysfs_emit(buf, "enabled=1 fallback=%u recover=1 recoveries=%u\n",
				  r->headroom_fallback, r->headroom_recoveries);
	else
		size = sysfs_emit(buf, "enabled=%u fallback=%u\n",
				  r->headroom_enabled, r->headroom_fallback);
	mutex_unlock(&r->lock);
	return size;
}

static ssize_t thermal_headroom_store(struct device *dev, struct device_attribute *attr,
				     const char *buf, size_t count)
{
	struct lya_gpu_resources *r = dev_get_drvdata(dev);
	bool feedback = sysfs_streq(buf, "feedback");
	bool enabled, recover = feedback || sysfs_streq(buf, "recover");
	int ret;

	if (recover) {
		enabled = true;
	} else {
		ret = kstrtobool(buf, &enabled);
		if (ret)
			return ret;
	}
	if (enabled && (r->stock_cooling || r->max_khz < LYA_GPU_HOT_STEP_KHZ))
		return -EOPNOTSUPP;

	mutex_lock(&r->lock);
	if (enabled != r->headroom_enabled || recover != r->headroom_recover ||
	    feedback != r->headroom_feedback) {
		if (enabled != r->headroom_enabled) {
			r->headroom_fallback = enabled && (r->thermal_limited || r->cooling_state);
			r->soft_cap_khz = 0;
		}
		r->headroom_enabled = enabled;
		r->headroom_recover = recover;
		r->headroom_feedback = feedback;
		r->feedback = (struct lya_gpu_headroom_feedback) {};
		r->headroom_recover_after = 0;
		r->headroom_recoveries = 0;
		if (r->enabled && !r->faulted)
			mod_delayed_work(system_wq, &r->thermal_work, 0);
	}
	mutex_unlock(&r->lock);
	return count;
}
static DEVICE_ATTR_RW(thermal_headroom);
#endif

static struct attribute *lya_gpu_attrs[] = {
	&dev_attr_thermal_state.attr,
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	&dev_attr_thermal_headroom.attr,
#endif
	NULL,
};
static const struct attribute_group lya_gpu_group = { .attrs = lya_gpu_attrs };

#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
static ssize_t cpu_budget_show(struct device *dev, struct device_attribute *attr,
			       char *buf)
{
	struct lya_gpu_resources *r = dev_get_drvdata(dev);
	ssize_t size;

	mutex_lock(&r->lock);
	size = sysfs_emit(buf, "enabled=%u applied_khz=%u\n", r->cpu_budget_enabled,
			  r->cpu_budget_policy ? LYA_GPU_BIG_CPU_CAP_KHZ : 0);
	mutex_unlock(&r->lock);
	return size;
}

static ssize_t cpu_budget_store(struct device *dev, struct device_attribute *attr,
				const char *buf, size_t count)
{
	struct lya_gpu_resources *r = dev_get_drvdata(dev);
	bool enabled;
	int ret;

	ret = kstrtobool(buf, &enabled);
	if (ret)
		return ret;

	mutex_lock(&r->lock);
	r->cpu_budget_enabled = enabled;
	if (!enabled)
		lya_gpu_release_cpu_budget(r);
	mutex_unlock(&r->lock);
	return count;
}
static DEVICE_ATTR_RW(cpu_budget);
static struct attribute *lya_gpu_cpu_budget_attrs[] = { &dev_attr_cpu_budget.attr, NULL };
static const struct attribute_group lya_gpu_cpu_budget_group = {
	.attrs = lya_gpu_cpu_budget_attrs,
};
#endif

static ssize_t ddr_frequency_hz_show(struct device *dev, struct device_attribute *attr,
				    char *buf)
{
	/* Firmware indices follow the installed LYA DDR operating-point table. */
	static const unsigned int rates[] = {
		415000000, 673000000, 830000000, 1244000000,
		1660000000, 1866000000, 2133000000,
	};
	struct lya_gpu_resources *r = dev_get_drvdata(dev);
	unsigned int index;

	index = FIELD_GET(LYA_DDR_INDEX, readl_relaxed(r->ddr_status));
	if (index >= ARRAY_SIZE(rates))
		return -ERANGE;
	return sysfs_emit(buf, "%u\n", rates[index]);
}
static DEVICE_ATTR_RO(ddr_frequency_hz);
static struct attribute *lya_gpu_ddr_attrs[] = { &dev_attr_ddr_frequency_hz.attr, NULL };
static const struct attribute_group lya_gpu_ddr_group = { .attrs = lya_gpu_ddr_attrs };

static int lya_gpu_ddr_observer(struct device *dev, struct lya_gpu_resources *r)
{
	struct device_node *sysctrl;
	struct resource window;
	bool valid;

	sysctrl = of_parse_phandle(dev->of_node, "huawei,ddr-sysctrl", 0);
	if (!sysctrl)
		return -EINVAL;
	valid = !of_address_to_resource(sysctrl, 0, &window) &&
		!of_property_read_bool(sysctrl, "big-endian");
	of_node_put(sysctrl);
	if (!valid || window.start != 0xfff0a000 || resource_size(&window) != 0x1000)
		return -EINVAL;
	r->ddr_status = devm_ioremap(dev, window.start + LYA_DDR_STATUS, sizeof(u32));
	if (!r->ddr_status)
		return -ENOMEM;
	return devm_device_add_group(dev, &lya_gpu_ddr_group);
}

static int lya_gpu_resources_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct regulator_config config = { };
	struct regulator_dev *regulator;
	struct clk_init_data init = { };
	struct lya_gpu_resources *r;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(dev->of_node, "huawei,experimental-gpu-resources"))
		return -ENODEV;
	r = devm_kzalloc(dev, sizeof(*r), GFP_KERNEL);
	if (!r)
		return -ENOMEM;
	r->dev = dev;
	r->rate_khz = LYA_GPU_SELECTED_KHZ;
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	r->requested_khz = LYA_GPU_208_KHZ;
	r->stock_cooling = of_property_read_bool(dev->of_node, "huawei,stock-gpu-cooling");
	r->stock_smoothing = of_property_read_bool(dev->of_node, "huawei,stock-gpu-smoothing");
	if (of_property_present(dev->of_node, "huawei,max-gpu-opp-khz")) {
		ret = of_property_read_u32(dev->of_node, "huawei,max-gpu-opp-khz",
					   &r->max_khz);
		if (ret || r->max_khz < LYA_GPU_208_KHZ ||
		    r->max_khz != lya_gpu_round_vote(r->max_khz))
			return dev_err_probe(dev, -EINVAL, "Invalid GPU OPP ceiling\n");
		r->requested_khz = LYA_GPU_MIN_KHZ;
		r->rate_khz = LYA_GPU_MIN_KHZ;
	}
#endif
	platform_set_drvdata(pdev, r);
	mutex_init(&r->lock);
	INIT_DELAYED_WORK(&r->thermal_work, lya_gpu_thermal_poll);
	r->owner = devm_lya_gpu_power_get(dev);
	if (IS_ERR(r->owner))
		return dev_err_probe(dev, PTR_ERR(r->owner), "GPU IPC owner unavailable\n");
	r->pctrl = devm_lya_gpu_pctrl_get(dev);
	if (IS_ERR(r->pctrl))
		return dev_err_probe(dev, PTR_ERR(r->pctrl), "GPU PCTRL owner unavailable\n");
	r->sensor = devm_lya_cpu_temperature_get(dev);
	if (IS_ERR(r->sensor))
		return dev_err_probe(dev, PTR_ERR(r->sensor), "GPU sensor unavailable\n");
	ret = lya_gpu_check_temperature(r, LYA_GPU_START_LIMIT_MC);
	if (ret)
		return dev_err_probe(dev, ret, "GPU temperature rejected\n");
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	if (IS_ENABLED(CONFIG_CPU_FREQ) && r->max_khz >= LYA_GPU_WARM_STEP_KHZ) {
		r->cpu_budget_notifier.notifier_call = lya_gpu_cpu_budget_policy_event;
		ret = cpufreq_register_notifier(&r->cpu_budget_notifier,
					       CPUFREQ_POLICY_NOTIFIER);
		if (ret)
			return ret;
		ret = devm_add_action_or_reset(dev, lya_gpu_unregister_cpu_budget, r);
		if (ret)
			return ret;
	}
#endif
	ret = devm_add_action_or_reset(dev, lya_gpu_cancel_monitor, r);
	if (ret)
		return ret;
	init.name = "lya-gpu-vote-clock";
	init.ops = &lya_gpu_clock_ops;
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	if (r->max_khz)
		init.ops = &lya_gpu_scaling_clock_ops;
#endif
	init.flags = CLK_GET_RATE_NOCACHE;
	r->clock.init = &init;
	ret = devm_clk_hw_register(dev, &r->clock);
	if (ret)
		return ret;
	ret = devm_of_clk_add_hw_provider(dev, of_clk_hw_simple_get, &r->clock);
	if (ret)
		return ret;
	config.dev = dev;
	config.driver_data = r;
	config.of_node = dev->of_node;
	regulator = devm_regulator_register(dev, &lya_gpu_regulator_desc, &config);
	if (IS_ERR(regulator))
		return PTR_ERR(regulator);
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	{
		struct thermal_cooling_device *cooling;

		cooling = devm_thermal_of_cooling_device_register(dev, dev->of_node,
					"lya-gpu-frequency", r, &lya_gpu_cooling_ops);
		if (IS_ERR(cooling))
			return dev_err_probe(dev, PTR_ERR(cooling), "GPU cooling registration failed\n");
	}
#endif
	ret = devm_device_add_group(dev, &lya_gpu_group);
	if (ret)
		return ret;
#ifdef CONFIG_HUAWEI_LYA_GPU_THERMAL
	if (IS_ENABLED(CONFIG_CPU_FREQ) && r->max_khz >= LYA_GPU_WARM_STEP_KHZ) {
		ret = devm_device_add_group(dev, &lya_gpu_cpu_budget_group);
		if (ret)
			return ret;
	}
#endif
	if (of_property_present(dev->of_node, "huawei,ddr-sysctrl")) {
		ret = lya_gpu_ddr_observer(dev, r);
		if (ret)
			dev_warn(dev, "DDR clock status unavailable: %d\n", ret);
	}
	return 0;
}

static const struct of_device_id lya_gpu_resources_match[] = {
	{ .compatible = "huawei,kirin980-lya-gpu-resources" }, { }
};
MODULE_DEVICE_TABLE(of, lya_gpu_resources_match);
static struct platform_driver lya_gpu_resources_driver = {
	.probe = lya_gpu_resources_probe,
	.driver = {
		.name = "lya-gpu-resources",
		.of_match_table = lya_gpu_resources_match,
		.suppress_bind_attrs = true,
	},
};
module_platform_driver(lya_gpu_resources_driver);
MODULE_LICENSE("GPL");
