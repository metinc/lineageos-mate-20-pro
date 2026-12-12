// SPDX-License-Identifier: GPL-2.0-only
/* LYA battery/USB telemetry and opt-in control through existing hardware owners. */
#include <linux/jiffies.h>
#include <linux/alarmtimer.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/power_supply.h>
#include <linux/pm.h>
#include <linux/lya-pmic-vbus.h>
#include <linux/pm_wakeup.h>
#include <linux/workqueue.h>

#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
#include <linux/lya-nvme.h>
#endif

#include "lya-battery-providers.h"
#include "lya-battery-load.h"
#include "lya-hi6523.h"
#include "lya-battery-model.h"
#include "lya-charge-policy.h"
#include "lya-charge-termination.h"

static bool lya_dcp_input_headroom;
module_param_named(dcp_input_headroom, lya_dcp_input_headroom, bool, 0600);
MODULE_PARM_DESC(dcp_input_headroom, "Allow a guarded 900 mA Hi6523 DCP input trial");

struct lya_battery_power {
	struct device *dev;
	struct lya_coul_observer *coul;
	struct lya_hi6523 *charger;
	struct mutex mutex;
	struct delayed_work poll;
	struct power_supply *battery, *usb;
	struct lya_battery_sample sample;
	struct lya_battery_load_state load_state;
	struct lya_battery_load_result load;
	struct lya_battery_charge_estimate charge;
	struct lya_battery_capacity_result capacity;
	struct lya_hi6523_status charger_state;
	u32 learned_full_uah, cycle_hundredths, design_uah, termination_percent;
	u32 sample_sequence;
	int average_current_out_ua, temperature_decic, status, health, last_error;
	bool valid, have_previous, online, pm_usb_online;
	unsigned long sampled_at;
	struct lya_charge_policy charge_policy;
	struct lya_charge_termination termination;
	bool control_enabled, control_faulted, control_inhibit, suspended, ready;
	bool stopping, pm_transition;
	int control_current_ma, source_allowed_ma;
	bool source_managed;
	bool dcp_input_raised, dcp_input_droop;
	ktime_t dcp_settle_until;
	struct lya_pmic_vbus *vbus_events;
	unsigned int source_epoch;
	enum power_supply_usb_type source_type;
	struct lya_fcp_contract fcp;
	int fcp_input_ma;
	struct wakeup_source *monitor_wake;
	bool monitor_awake;
	struct alarm sleep_alarm;
	struct wakeup_source *alarm_wake;
	ktime_t sleep_deadline, full_recheck_until;
	bool sleep_requested, sleep_retained, sleep_full, alarm_armed;
	unsigned int alarm_wakes, sleep_keeps, full_rechecks;
#ifdef CONFIG_THERMAL_EMULATION
	struct lya_charge_policy diagnostic_policy;
	bool diagnostic_enabled;
	int diagnostic_temperature;
#endif
};

static int lya_battery_stop_fcp(struct lya_battery_power *b);

/* Caller holds b->mutex; the PMIC IRQ owner increments this even when both
 * edges occur between samples. Presence returning high cannot revive a lease.
 */
static bool lya_battery_source_valid(struct lya_battery_power *b)
{
	return !b->source_managed || (b->vbus_events &&
		b->source_epoch == lya_pmic_vbus_epoch(b->vbus_events));
}

static void lya_battery_source_revoke(struct lya_battery_power *b)
{
	b->source_allowed_ma = 0;
	b->source_type = POWER_SUPPLY_USB_TYPE_UNKNOWN;
	b->dcp_input_raised = false;
	b->fcp_input_ma = 0;
	b->dcp_settle_until = 0;
	b->full_recheck_until = 0;
}

static bool lya_battery_valid_done(const struct lya_hi6523_status *charger)
{
	return charger->buck_ok && charger->charge_done && !charger->watchdog_fault &&
		!charger->otg_on && !charger->thermal_limited && !charger->battery_fet_overcurrent &&
		!charger->input_voltage_limited;
}

static bool lya_battery_full_can_sleep(struct lya_battery_power *b)
{
	return b->termination.done && b->status == POWER_SUPPLY_STATUS_FULL &&
		b->control_current_ma && !b->dcp_input_raised &&
		!b->charger_state.input_current_limited && lya_battery_valid_done(&b->charger_state);
}

/* Caller holds b->mutex. Keep the old 470 mA setting only long enough
 * for the USB owner to reclassify the same physical connection.
 */
static bool lya_battery_full_recheck_pending(struct lya_battery_power *b, unsigned int epoch)
{
	return b->full_recheck_until && ktime_before(ktime_get_boottime(), b->full_recheck_until) &&
		epoch == b->source_epoch && lya_battery_source_valid(b) && b->control_current_ma &&
		!b->stopping && !b->suspended && !b->control_faulted && !b->control_inhibit;
}

/* A current-limited 470 mA DCP may have room to supply the system load.
 * Hi6523 limits voltage droop autonomously. The first sampled VINDPM
 * assertion at 900 mA returns to 470 mA for this physical cable epoch.
 * A higher setting is awake-only and never changes battery charge current.
 */
static int lya_battery_dcp_input_limit(struct lya_battery_power *b, int target,
		int voltage_mv, const struct lya_hi6523_status *charger)
{
	bool raised = b->dcp_input_raised && b->control_current_ma == 400;

	if (raised && charger->input_voltage_limited)
		b->dcp_input_droop = true;
	if (READ_ONCE(lya_dcp_input_headroom) && !b->dcp_input_droop &&
	    b->source_managed && b->source_type == POWER_SUPPLY_USB_TYPE_DCP &&
	    b->source_allowed_ma == 500 && !b->pm_transition &&
	    target == 400 && voltage_mv == 4400 && b->control_current_ma == 400 &&
	    charger->buck_ok && !charger->input_voltage_limited &&
	    (raised || charger->input_current_limited))
		return 900;
	return lya_charge_input_limit(b->source_allowed_ma);
}

/* DCP alone may use RTC-backed supervision. SDP/CDP retain their data-source
 * wake lock. Callers hold b->mutex; an alarm never reads a sensor or feeds WDT.
 */
static bool lya_battery_sleep_candidate(struct lya_battery_power *b)
{
	return b->alarm_wake && alarmtimer_get_rtcdev() && b->source_managed &&
		b->control_enabled && b->ready && b->valid && b->online &&
		!b->stopping && !b->control_faulted && !b->control_inhibit &&
		b->source_type == POWER_SUPPLY_USB_TYPE_DCP &&
		b->source_allowed_ma == 500 && lya_battery_source_valid(b) &&
		(!b->control_current_ma ||
		 !ktime_before(ktime_get_boottime(), b->dcp_settle_until)) &&
		/* Keep incomplete taper qualification on uninterrupted polls.
		 * Also preserve the final 20 mV approach to the CV setpoint.
		 * The wider EOC entry window alone must not keep a limited input
		 * awake, because it cannot qualify taper until limits clear.
		 */
		(lya_battery_full_can_sleep(b) ||
		 (!b->termination.tracking && !b->termination.armed &&
		  b->sample.voltage_uv < b->charge_policy.voltage_mv * 1000 - 20000));
}

static bool lya_battery_sleep_ready(struct lya_battery_power *b)
{
	return lya_battery_sleep_candidate(b) && b->alarm_armed &&
		ktime_before(ktime_get_boottime(), b->sleep_deadline);
}

static void lya_battery_alarm(struct alarm *alarm, ktime_t now)
{
	struct lya_battery_power *b = container_of(alarm, struct lya_battery_power, sleep_alarm);

	(void)now;
	if (READ_ONCE(b->stopping))
		return;
	WRITE_ONCE(b->alarm_wakes, READ_ONCE(b->alarm_wakes) + 1);
	/* Hold until a fresh poll has applied control, including PM aborts. */
	__pm_stay_awake(b->alarm_wake);
	if (!READ_ONCE(b->pm_transition) && !READ_ONCE(b->suspended))
		mod_delayed_work(system_power_efficient_wq, &b->poll, 0);
}

static void lya_battery_alarm_update(struct lya_battery_power *b, ktime_t observed)
{
	/* Anchor to the beginning of fresh acquisition, never cached telemetry or
	 * the end of arbitrarily slow I/O. The hardware WDT remains at 20 seconds.
	 */
	if (lya_battery_sleep_candidate(b)) {
		b->sleep_deadline = ktime_add_ms(observed, 8000);
		b->alarm_armed = true;
		alarm_start(&b->sleep_alarm, b->sleep_deadline);
	} else {
		alarm_cancel(&b->sleep_alarm);
		b->alarm_armed = false;
	}
	if (b->alarm_wake)
		__pm_relax(b->alarm_wake);
}

/* Both Huawei USB implementations disallow sleep on SDP/CDP data sources.
 * Data allowance comes from the gadget; managed DCP is capped at 500 mA.
 * Keep fresh NTC/watchdog monitoring running while that allowance is usable,
 * including thermal inhibition so cooling can recover without a screen wake.
 * A withdrawn allowance, explicit inhibit or fault releases this wake source.
 * DCP releases it only with a live RTC deadline and a fresh valid sample.
 * Caller holds b->mutex. This never enables charging or changes USB allowance.
 */
static void lya_battery_update_monitor(struct lya_battery_power *b)
{
	bool awake = b->monitor_wake && b->control_enabled && b->ready &&
		b->valid && b->online && !b->stopping && !b->suspended && !b->pm_transition &&
		!b->control_faulted && !b->control_inhibit && b->source_allowed_ma >= 100 &&
		!lya_battery_sleep_ready(b);

	if (awake == b->monitor_awake)
		return;
	if (awake)
		__pm_stay_awake(b->monitor_wake);
	else
		__pm_relax(b->monitor_wake);
	b->monitor_awake = awake;
}

/* power_supply_changed queues asynchronous work; callbacks/get_property do
 * not run inline. Serialize queueing with prepare's PM transition flag.
 */
static void lya_battery_notify_locked(struct lya_battery_power *b)
{
	if (b->ready && !b->pm_transition && !b->stopping) {
		power_supply_changed(b->battery);
		power_supply_changed(b->usb);
	}
}

static void lya_battery_monitor_unregister(void *data)
{
	struct lya_battery_power *b = data;

	alarm_cancel(&b->sleep_alarm);
	wakeup_source_unregister(b->alarm_wake);
	wakeup_source_unregister(b->monitor_wake);
}

static bool lya_battery_fcp_window(int temperature, int voltage_uv)
{
	return temperature >= 120 && temperature <= 380 &&
	       voltage_uv >= 3200000 && voltage_uv < 4380000;
}

static int lya_battery_fcp_step(struct lya_battery_power *b, int *current_ma)
{
	/* Only raise one Hi6523 input step per fresh five-second poll. */
	if (b->source_allowed_ma >= 1600 && b->fcp_input_ma >= 1200) {
		*current_ma = 3000;
		return 1600;
	}
	if (b->source_allowed_ma >= 1200 && b->fcp_input_ma >= 900) {
		*current_ma = 2000;
		return 1200;
	}
	if (b->fcp_input_ma >= 470) {
		*current_ma = 1000;
		return 900;
	}
	*current_ma = 400;
	return 470;
}

static int lya_battery_refresh(struct lya_battery_power *b)
{
	struct lya_battery_sample sample;
	struct lya_battery_load_state state = b->load_state;
	struct lya_battery_load_result load;
	struct lya_battery_charge_estimate charge;
	struct lya_battery_capacity_result capacity;
	struct lya_hi6523_status charger;
	u8 chip, raw[2];
	u64 seconds, old_seconds;
	s64 average;
	bool reset, online, vbus;
	int temperature, ret, status, health;

	if (!lya_battery_source_valid(b)) {
		ret = lya_battery_stop_fcp(b);
		if (ret)
			return ret;
		lya_battery_source_revoke(b);
	}
	ret = lya_battery_coul_read(b->coul, &sample);
	if (ret)
		return ret;
	ret = lya_battery_charger_read(b->charger, &chip, raw);
	if (ret)
		return ret;
	lya_hi6523_decode(raw[0], raw[1], &charger);
	ret = lya_battery_vbus_read(b->coul, &vbus);
	if (ret)
		return ret;
	ret = lya_battery_temperature_decic(sample.temperature_millic, sample.current_out_ua,
					    &temperature);
	if (ret)
		return ret;
	seconds = (u64)sample.charge_seconds + sample.load_seconds;
	old_seconds = (u64)b->sample.charge_seconds + b->sample.load_seconds;
	reset = !b->have_previous || sample.saved_ocv_uv != b->sample.saved_ocv_uv ||
		sample.saved_temperature_decic != b->sample.saved_temperature_decic;
	if (reset)
		memset(&state, 0, sizeof(state));
	else if (seconds < old_seconds || sample.charge_in_raw < b->sample.charge_in_raw ||
		 sample.charge_out_raw < b->sample.charge_out_raw)
		return -ENODATA;
	average = sample.current_out_ua;
	if (!reset && seconds > old_seconds)
		average = div64_s64(((s64)sample.net_out_uah - b->sample.net_out_uah) * 3600,
				   seconds - old_seconds);
	if (average < -30000000 || average > 30000000)
		return -ERANGE;

	online = vbus && !charger.otg_on;
	/* A sampled physical detach invalidates the previous cable's contract. */
	if (!online) {
		ret = lya_battery_stop_fcp(b);
		if (ret)
			return ret;
		lya_battery_source_revoke(b);
	}
	if (b->control_enabled) {
		int target, voltage_mv, terminate, input_ma;
		bool starting = !b->control_current_ma;
		bool was_raised = b->dcp_input_raised;

		if (!b->control_current_ma || reset)
			memset(&b->termination, 0, sizeof(b->termination));

		if (b->control_current_ma && charger.watchdog_fault)
			b->control_faulted = true;
		target = lya_charge_policy_update(&b->charge_policy, true, online,
			b->control_faulted || b->control_inhibit || charger.battery_fet_overcurrent ||
			charger.thermal_limited, temperature, sample.voltage_uv);
		if (target)
			target = lya_charge_current_limit(b->source_allowed_ma, b->charge_policy.derated);
		voltage_mv = b->charge_policy.voltage_mv;
#ifdef CONFIG_THERMAL_EMULATION
		if (b->diagnostic_enabled)
			lya_charge_policy_restrict(&b->diagnostic_policy,
				b->diagnostic_temperature, sample.voltage_uv,
				b->source_allowed_ma, &target, &voltage_mv);
#endif
		if (b->fcp.active) {
			ret = -ERANGE;
			if (target == 400 && voltage_mv == 4400 && !charger.input_voltage_limited &&
			    lya_battery_source_valid(b) &&
			    lya_battery_fcp_window(temperature, sample.voltage_uv)) {
				input_ma = lya_battery_fcp_step(b, &target);
				ret = lya_battery_charger_fcp_control(b->charger, target, input_ma);
			}
			if (!ret) {
				b->fcp_input_ma = input_ma;
				b->control_current_ma = target;
				ret = lya_battery_charger_read(b->charger, &chip, raw);
				if (ret)
					return ret;
				lya_hi6523_decode(raw[0], raw[1], &charger);
				if (lya_battery_source_valid(b) && !charger.input_voltage_limited &&
				    !charger.thermal_limited && !charger.watchdog_fault &&
				    !charger.battery_fet_overcurrent)
					goto read_capacity;
			}
			ret = lya_battery_stop_fcp(b);
			if (ret)
				return ret;
			target = 0;
		}
		if (!lya_battery_source_valid(b)) {
			lya_battery_source_revoke(b);
			target = 0;
		}
		input_ma = online ? lya_battery_dcp_input_limit(b, target, voltage_mv, &charger) : 0;
		terminate = lya_charge_termination_update(&b->termination,
			target && charger.buck_ok && !charger.input_voltage_limited &&
			((input_ma == 900) == b->dcp_input_raised) &&
			(charger.charge_phase == LYA_HI6523_PHASE_FAST || charger.charge_done),
			sample.voltage_uv, voltage_mv, sample.current_out_ua, average,
			LYA_TERMINATION_CURRENT_UA,
			charger.input_current_limited,
			charger.charge_done, seconds);
apply_charge:
		ret = lya_battery_charger_control(b->charger, target, input_ma, voltage_mv, terminate);
		if (ret) {
			b->dcp_input_raised = false;
			b->control_faulted = true;
			return ret;
		}
		b->dcp_input_raised = input_ma == 900;
		/* An edge during the I2C transaction must not leave the old grant on. */
		if (!lya_battery_source_valid(b)) {
			lya_battery_source_revoke(b);
			ret = lya_battery_charger_control(b->charger, 0, 0, 4200, false);
			if (ret) {
				b->control_faulted = true;
				return ret;
			}
			target = 0;
		}
		b->control_current_ma = target;
		ret = lya_battery_charger_read(b->charger, &chip, raw);
		if (ret)
			return ret;
		lya_hi6523_decode(raw[0], raw[1], &charger);
		if (b->dcp_input_raised && charger.input_voltage_limited) {
			/* Retry once at 470 mA when the input step itself causes droop. */
			b->dcp_input_droop = true;
			input_ma = 470;
			terminate = 0;
			b->termination = (struct lya_charge_termination) { 0 };
			goto apply_charge;
		}
		/* Give a new DCP charge path or input step one regular control poll.
		 * A burst of short WLAN wakes can otherwise repeatedly stop the
		 * charger before the buck starts or the higher input takes effect.
		 */
		if (target && b->source_managed && b->source_type == POWER_SUPPLY_USB_TYPE_DCP &&
		    (starting || (b->dcp_input_raised && !was_raised)))
			b->dcp_settle_until = ktime_add_ms(ktime_get_boottime(), 5000);
	}
read_capacity:
	ret = lya_battery_remaining_charge(&lya_model_ocv, &lya_model_temperature, &lya_model_age,
		sample.saved_temperature_decic, sample.saved_ocv_uv, temperature,
		b->cycle_hundredths, sample.net_out_uah, &charge);
	if (ret)
		return ret;
	/* No online impedance-learning input yet: source default ratio100/deltaRC0.
	 * Keep the measured, temperature/SOC-dependent resistance table active.
	 */
	ret = lya_battery_load_update(&lya_model_load, &state, temperature, average,
		charge.nominal_fcc_uah, 100, b->have_previous ? b->capacity.percent : 0, &load);
	if (ret)
		return ret;
	ret = lya_battery_capacity(&charge, load.unusable_uah, b->learned_full_uah,
				   b->termination_percent, 0, &capacity);
	if (ret)
		return ret;
	health = POWER_SUPPLY_HEALTH_GOOD;
	if (b->control_faulted || charger.battery_fet_overcurrent || (online && charger.watchdog_fault))
		health = POWER_SUPPLY_HEALTH_UNSPEC_FAILURE;
	else if (temperature >= 450)
		health = POWER_SUPPLY_HEALTH_OVERHEAT;
	else if (temperature <= 0)
		health = POWER_SUPPLY_HEALTH_COLD;
	if (!online)
		status = POWER_SUPPLY_STATUS_DISCHARGING;
	else if (health != POWER_SUPPLY_HEALTH_GOOD)
		status = POWER_SUPPLY_STATUS_NOT_CHARGING;
	else if (b->control_enabled && !b->control_current_ma)
		status = POWER_SUPPLY_STATUS_NOT_CHARGING;
	/* An active/terminated phase can coexist with insufficient input power.
	 * Ignore small zero-current noise, but never call a >20mA net drain Full
	 * or Charging merely because the charger state machine remains active.
	 */
	else if (sample.current_out_ua >= 20000)
		status = POWER_SUPPLY_STATUS_NOT_CHARGING;
	/* SOC is an estimate: rounding to 100% does not establish termination. */
	else if (charger.buck_ok && charger.charge_done &&
		 (!b->control_enabled || b->termination.armed))
		status = POWER_SUPPLY_STATUS_FULL;
	else if (charger.buck_ok && charger.charge_phase && !charger.charge_done)
		status = POWER_SUPPLY_STATUS_CHARGING;
	else
		status = POWER_SUPPLY_STATUS_NOT_CHARGING;
	b->sample = sample;
	b->load_state = state;
	b->load = load;
	b->charge = charge;
	b->capacity = capacity;
	b->charger_state = charger;
	b->average_current_out_ua = average;
	b->temperature_decic = temperature;
	b->online = online;
	b->status = status;
	b->health = health;
	b->sampled_at = jiffies;
	b->have_previous = true;
	b->sample_sequence++;
	return 0;
}

static void lya_battery_poll(struct work_struct *work)
{
	struct lya_battery_power *b = container_of(to_delayed_work(work), struct lya_battery_power, poll);
	ktime_t observed;

	mutex_lock(&b->mutex);
	if (!b->ready || b->stopping || b->suspended || b->pm_transition) {
		mutex_unlock(&b->mutex);
		return;
	}
	observed = ktime_get_boottime();
	/* A poll without fresh USB confirmation expires the old grant. */
	if (b->full_recheck_until)
		lya_battery_source_revoke(b);
	b->last_error = lya_battery_refresh(b);
	b->valid = !b->last_error;
	b->pm_usb_online = false;
	if (!b->valid && b->control_enabled) {
		lya_charge_policy_update(&b->charge_policy, false, false, true, 0, 0);
		if (lya_battery_stop_fcp(b))
			b->control_faulted = true;
		if (lya_battery_charger_control(b->charger, 0,
			lya_charge_input_limit(b->source_allowed_ma), 4200, false))
			b->control_faulted = true;
		b->control_current_ma = 0;
	}
	lya_battery_alarm_update(b, observed);
	lya_battery_update_monitor(b);
	if (!b->valid)
		dev_err_ratelimited(b->dev, "battery sample failed: %d; no fallback capacity\n", b->last_error);
	queue_delayed_work(system_power_efficient_wq, &b->poll,
			   msecs_to_jiffies(b->control_enabled ? 5000 : 20000));
	lya_battery_notify_locked(b);
	mutex_unlock(&b->mutex);
}

static int lya_battery_get_property(struct power_supply *supply,
		enum power_supply_property property, union power_supply_propval *value)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);
	int ret = 0;

	mutex_lock(&b->mutex);
	if (supply->desc->type == POWER_SUPPLY_TYPE_USB && property == POWER_SUPPLY_PROP_USB_TYPE) {
		value->intval = lya_battery_source_valid(b) ? b->source_type : POWER_SUPPLY_USB_TYPE_UNKNOWN;
		goto out;
	}
	/* A fresh battery sample is still required after resume. Meanwhile
	 * keep the verified VBUS state for an unchanged managed cable so
	 * Android Health does not see a fictitious unplug and plug-in.
	 */
	if (supply == b->usb && property == POWER_SUPPLY_PROP_ONLINE && b->pm_usb_online) {
		value->intval = lya_battery_source_valid(b);
		goto out;
	}
	if (supply == b->usb && property == POWER_SUPPLY_PROP_VOLTAGE_MAX) {
		value->intval = b->fcp.active && lya_battery_source_valid(b) ? 9000000 : 5000000;
		goto out;
	}
	if (supply->desc->type == POWER_SUPPLY_TYPE_USB &&
	    (property == POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT ||
	     property == POWER_SUPPLY_PROP_CURRENT_MAX)) {
		if (!b->control_enabled)
			ret = -EOPNOTSUPP;
		else if (b->control_faulted)
			ret = -EIO;
		else if (!lya_battery_source_valid(b))
			value->intval = 0;
		else if (b->fcp.active)
			value->intval = b->fcp_input_ma * 1000;
		else if (b->dcp_input_raised && b->control_current_ma == 400)
			value->intval = 900000;
		else
			value->intval = lya_charge_input_limit(b->source_allowed_ma) * 1000;
		goto out;
	}
	if (supply->desc->type == POWER_SUPPLY_TYPE_BATTERY &&
	    property == POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR) {
		value->intval = b->control_inhibit ? POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE :
			POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO;
		goto out;
	}
	if (supply->desc->type == POWER_SUPPLY_TYPE_BATTERY &&
	    property == POWER_SUPPLY_PROP_TECHNOLOGY) {
		value->intval = POWER_SUPPLY_TECHNOLOGY_LIPO;
		goto out;
	}
	if (supply->desc->type == POWER_SUPPLY_TYPE_BATTERY &&
	    property == POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN) {
		value->intval = b->design_uah;
		goto out;
	}
	if (!b->valid || time_after(jiffies, b->sampled_at + 60 * HZ)) {
		ret = b->last_error ?: -EAGAIN;
		goto out;
	}
	if (supply->desc->type == POWER_SUPPLY_TYPE_USB) {
		if (property == POWER_SUPPLY_PROP_ONLINE)
			value->intval = b->online;
		else
			ret = -EINVAL;
		goto out;
	}
	switch (property) {
	case POWER_SUPPLY_PROP_STATUS: value->intval = b->status; break;
	case POWER_SUPPLY_PROP_HEALTH: value->intval = b->health; break;
	case POWER_SUPPLY_PROP_PRESENT: value->intval = 1; break;
	case POWER_SUPPLY_PROP_CAPACITY: value->intval = b->capacity.percent; break;
	case POWER_SUPPLY_PROP_VOLTAGE_NOW: value->intval = b->sample.voltage_uv; break;
	/* Android Health uses positive current INTO the battery, in microamps. */
	case POWER_SUPPLY_PROP_CURRENT_NOW: value->intval = -b->sample.current_out_ua; break;
	case POWER_SUPPLY_PROP_CURRENT_AVG: value->intval = -b->average_current_out_ua; break;
	case POWER_SUPPLY_PROP_TEMP: value->intval = b->temperature_decic; break;
	case POWER_SUPPLY_PROP_CHARGE_FULL: value->intval = b->capacity.full_uah; break;
	case POWER_SUPPLY_PROP_CHARGE_COUNTER:
		value->intval = clamp(b->charge.remaining_uah, 0, b->capacity.full_uah); break;
	case POWER_SUPPLY_PROP_CYCLE_COUNT: value->intval = b->cycle_hundredths / 100; break;
	default: ret = -EINVAL;
	}
out:
	mutex_unlock(&b->mutex);
	return ret;
}

/* Only a classifier carrying the exact observed PMIC epoch may grant a
 * source contract. Generic USB_TYPE writes cannot supply that token.
 */
int lya_battery_source_set(struct power_supply *supply, unsigned int kind, unsigned int epoch)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);
	int ret = 0;
	bool present;

	if (supply != b->usb)
		return -EINVAL;

	if (kind != POWER_SUPPLY_USB_TYPE_UNKNOWN && kind != POWER_SUPPLY_USB_TYPE_SDP &&
	    kind != POWER_SUPPLY_USB_TYPE_CDP && kind != POWER_SUPPLY_USB_TYPE_DCP)
		return -EINVAL;
	mutex_lock(&b->mutex);
	if (!b->source_managed || !b->control_enabled || !b->vbus_events) {
		ret = -EOPNOTSUPP;
		goto out;
	}
	ret = lya_battery_stop_fcp(b);
	if (ret)
		goto out;
	if (kind == POWER_SUPPLY_USB_TYPE_DCP && !b->pm_transition &&
	    lya_battery_full_recheck_pending(b, epoch) &&
	    !lya_battery_vbus_read(b->coul, &present) && present &&
	    lya_battery_full_recheck_pending(b, epoch)) {
		b->full_recheck_until = 0;
		b->full_rechecks++;
		mod_delayed_work(system_power_efficient_wq, &b->poll, 0);
		goto out;
	}
	lya_battery_source_revoke(b);
	b->sleep_requested = false;
	if (b->stopping) {
		ret = -ESHUTDOWN;
		goto out;
	}
	if (!b->suspended) {
		ret = lya_battery_charger_control(b->charger, 0, 0, 4200, false);
		b->control_current_ma = 0;
		if (ret) {
			b->control_faulted = true;
			b->valid = false;
			b->last_error = ret;
			goto out;
		}
	}
	if (kind != POWER_SUPPLY_USB_TYPE_UNKNOWN) {
		if (b->pm_transition) {
			ret = -EAGAIN;
			goto out;
		}
		if (b->suspended || b->control_faulted) {
			ret = -EBUSY;
			goto out;
		}
		if (epoch != lya_pmic_vbus_epoch(b->vbus_events)) {
			ret = -ENOLINK;
			goto out;
		}
		ret = lya_battery_vbus_read(b->coul, &present);
		if (ret || !present || epoch != lya_pmic_vbus_epoch(b->vbus_events)) {
			ret = ret ?: -ENOLINK;
			goto out;
		}
		if (b->source_epoch != epoch) {
			b->dcp_input_droop = false;
			b->pm_usb_online = false;
		}
		b->source_epoch = epoch;
		b->source_type = kind;
		/* Start every verified DCP lease at the conservative input setting. */
		if (kind == POWER_SUPPLY_USB_TYPE_DCP) {
			b->source_allowed_ma = 500;
			/* Source wake ownership hands off to fresh battery control. */
			if (b->alarm_wake)
				__pm_stay_awake(b->alarm_wake);
		}
	}
	if (b->ready && !b->suspended && !b->pm_transition)
		mod_delayed_work(system_power_efficient_wq, &b->poll, 0);
out:
	lya_battery_update_monitor(b);
	lya_battery_notify_locked(b);
	mutex_unlock(&b->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_battery_source_set);

/* Leave the 5 V contract in place until the next probe is eligible. The
 * actual probe checks a new sample after revoking the contract.
 */
bool lya_battery_source_fcp_ready(struct power_supply *supply, unsigned int epoch)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);
	bool eligible;

	if (supply != b->usb)
		return false;
	mutex_lock(&b->mutex);
	eligible = b->source_managed && b->control_enabled && b->vbus_events &&
		epoch == lya_pmic_vbus_epoch(b->vbus_events) && b->ready && b->valid &&
		!b->control_faulted && !b->control_inhibit && !b->suspended &&
		!b->stopping && !b->pm_transition && !b->fcp.active &&
		!b->termination.tracking &&
		!time_after(jiffies, b->sampled_at + 10 * HZ) &&
		lya_battery_fcp_window(b->temperature_decic, b->sample.voltage_uv);
#ifdef CONFIG_THERMAL_EMULATION
	eligible = eligible && !b->diagnostic_enabled;
#endif
	mutex_unlock(&b->mutex);
	return eligible;
}
EXPORT_SYMBOL_GPL(lya_battery_source_fcp_ready);

struct lya_fcp_link {
	struct lya_battery_power *battery;
	unsigned int epoch;
};

static int lya_battery_fcp_link(void *context)
{
	struct lya_fcp_link *link = context;
	struct lya_battery_power *b = link->battery;
	bool present;
	int ret;

	if (link->epoch != lya_pmic_vbus_epoch(b->vbus_events))
		return -ENOLINK;
	ret = lya_battery_vbus_read(b->coul, &present);
	if (ret)
		return ret;
	return present && link->epoch == lya_pmic_vbus_epoch(b->vbus_events) ? 0 : -ENOLINK;
}

/* Called under the battery lock while its I2C supplier is accessible. */
static int lya_battery_stop_fcp(struct lya_battery_power *b)
{
	struct lya_fcp_link link = { b, b->source_epoch };
	int ret;

	if (!b->fcp.active)
		return 0;
	ret = lya_battery_charger_control(b->charger, 0, 0, 4200, false);
	if (!ret)
		ret = lya_battery_charger_fcp_stop(b->charger, lya_battery_fcp_link, &link, &b->fcp);
	b->control_current_ma = 0;
	lya_battery_source_revoke(b);
	if (ret)
		b->control_faulted = true;
	return ret;
}

int lya_battery_source_fcp_probe(struct power_supply *supply, unsigned int epoch, enum lya_fcp_mode mode,
				struct lya_fcp_capabilities *caps, int *restore_error)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);
	struct lya_fcp_link link = { b, epoch };
	struct lya_battery_sample sample;
	int temperature, input_ma, ret = -EBUSY;

	*restore_error = 0;
	if (supply != b->usb)
		return -EINVAL;
	mutex_lock(&b->mutex);
	if (!b->source_managed || !b->control_enabled || !b->vbus_events ||
	    b->source_allowed_ma || b->control_current_ma || b->fcp.active ||
	    b->control_faulted || b->suspended || b->stopping || b->pm_transition)
		goto out;
	if (mode == LYA_FCP_CHARGE) {
#ifdef CONFIG_THERMAL_EMULATION
		if (b->diagnostic_enabled)
			goto out;
#endif
		ret = lya_battery_coul_read(b->coul, &sample);
		ret = ret ?: lya_battery_temperature_decic(sample.temperature_millic,
							   sample.current_out_ua, &temperature);
		if (ret)
			goto out;
		if (!b->ready || b->control_inhibit ||
		    !lya_battery_fcp_window(temperature, sample.voltage_uv)) {
			ret = -EAGAIN;
			goto out;
		}
	}
	ret = lya_battery_charger_fcp_probe(b->charger, lya_battery_fcp_link, &link, mode,
					   caps, &b->fcp, restore_error);
	if (!ret && b->fcp.active) {
		input_ma = min(caps->fcp_max_power_mw / 9, 1600U);
		b->source_allowed_ma = input_ma;
		b->source_epoch = epoch;
		b->source_type = POWER_SUPPLY_USB_TYPE_DCP;
		if (!lya_battery_source_valid(b)) {
			*restore_error = lya_battery_stop_fcp(b);
			ret = -ENOLINK;
		} else {
			if (b->alarm_wake)
				__pm_stay_awake(b->alarm_wake);
			mod_delayed_work(system_power_efficient_wq, &b->poll, 0);
		}
	}
out:
	mutex_unlock(&b->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_battery_source_fcp_probe);

bool lya_battery_source_full_recheck(struct power_supply *supply, unsigned int epoch)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);
	bool pending;

	if (supply != b->usb)
		return false;
	mutex_lock(&b->mutex);
	pending = lya_battery_full_recheck_pending(b, epoch);
	mutex_unlock(&b->mutex);
	return pending;
}
EXPORT_SYMBOL_GPL(lya_battery_source_full_recheck);

/* Only the source owner may request this after fresh DCP bias/epoch checks.
 * prepare records intent; suspend still requires a fresh NTC/control transaction.
 */
int lya_battery_source_sleep(struct power_supply *supply, unsigned int epoch)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);
	int ret = -EOPNOTSUPP;

	if (supply != b->usb)
		return -EINVAL;
	mutex_lock(&b->mutex);
	b->sleep_requested = false;
	if (epoch == b->source_epoch && !b->suspended && lya_battery_sleep_ready(b)) {
		b->sleep_requested = true;
		ret = 0;
	}
	mutex_unlock(&b->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_battery_source_sleep);

static int lya_battery_set_property(struct power_supply *supply,
		enum power_supply_property property, const union power_supply_propval *value)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);
	int ret = 0;

	if (supply->desc->type == POWER_SUPPLY_TYPE_USB &&
	    property == POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT) {
		int presence_error = 0;
		bool present;

		if (value->intval < 0)
			return -EINVAL;
		mutex_lock(&b->mutex);
		if (b->stopping) {
			ret = -ESHUTDOWN;
			goto out;
		}
		if (!b->control_enabled) {
			ret = -EOPNOTSUPP;
			goto out;
		}
		if (b->fcp.active) {
			ret = value->intval ? -EAGAIN : 0;
			goto out;
		}
		/* DWC3 forwards composite reset/config/disconnect/suspend allowance.
		 * Round down to supported settings, never above 500 mA USB2 power.
		 * Disable before changing allowance; increasing it still needs a fresh
		 * NTC sample before charging can restart.
		 */
		if (b->source_managed && value->intval && !lya_battery_source_valid(b)) {
			presence_error = -EAGAIN;
			lya_battery_source_revoke(b);
		} else if (b->source_managed && value->intval &&
		    b->source_type != POWER_SUPPLY_USB_TYPE_SDP &&
		    b->source_type != POWER_SUPPLY_USB_TYPE_CDP) {
			ret = -EAGAIN;
			goto out;
		}
		if (b->source_managed && value->intval && !presence_error) {
			if (b->suspended || b->pm_transition) {
				ret = -EBUSY;
				goto out;
			}
			presence_error = lya_battery_vbus_read(b->coul, &present);
			if (presence_error || !present || !lya_battery_source_valid(b)) {
				presence_error = presence_error ?: -ENOLINK;
				b->source_type = POWER_SUPPLY_USB_TYPE_UNKNOWN;
			}
		}
		b->source_allowed_ma = presence_error ? 0 : min(value->intval / 1000, 500);
		if (!b->suspended) {
			ret = lya_battery_charger_control(b->charger, 0,
				lya_charge_input_limit(b->source_allowed_ma), 4200, false);
			b->control_current_ma = 0;
			if (ret) {
				b->control_faulted = true;
				b->valid = false;
				b->last_error = ret;
			}
			if (b->valid && b->online)
				b->status = POWER_SUPPLY_STATUS_NOT_CHARGING;
			if (b->ready && !b->pm_transition)
				mod_delayed_work(system_power_efficient_wq, &b->poll, 0);
		}
		ret = ret ?: presence_error;
		goto out;
	}
	if (property != POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR ||
	    (value->intval != POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO &&
	     value->intval != POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE))
		return -EINVAL;
	mutex_lock(&b->mutex);
	if (b->stopping) {
		ret = -ESHUTDOWN;
		goto out;
	}
	if (!b->control_enabled) {
		ret = -EOPNOTSUPP;
		goto out;
	}
	b->control_inhibit = value->intval == POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE;
	if (b->control_inhibit && !b->suspended) {
		ret = lya_battery_stop_fcp(b);
		ret = ret ?: lya_battery_charger_control(b->charger, 0,
			lya_charge_input_limit(b->source_allowed_ma), 4200, false);
		b->control_current_ma = 0;
		if (ret) {
			b->control_faulted = true;
			b->valid = false;
			b->last_error = ret;
		}
		if (b->valid && b->online)
			b->status = POWER_SUPPLY_STATUS_NOT_CHARGING;
	}
	/* AUTO only schedules a fresh observation; it never enables from cache. */
	if (!b->suspended && !b->pm_transition && b->ready)
		mod_delayed_work(system_power_efficient_wq, &b->poll, 0);
out:
	lya_battery_update_monitor(b);
	lya_battery_notify_locked(b);
	mutex_unlock(&b->mutex);
	return ret;
}

static int lya_battery_property_writeable(struct power_supply *supply,
		enum power_supply_property property)
{
	struct lya_battery_power *b = power_supply_get_drvdata(supply);

	return b->control_enabled &&
		((supply->desc->type == POWER_SUPPLY_TYPE_BATTERY &&
		  property == POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR) ||
		 (supply->desc->type == POWER_SUPPLY_TYPE_USB &&
		  property == POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT));
}

static const enum power_supply_property lya_battery_properties[] = {
	POWER_SUPPLY_PROP_STATUS, POWER_SUPPLY_PROP_HEALTH, POWER_SUPPLY_PROP_PRESENT,
	POWER_SUPPLY_PROP_TECHNOLOGY, POWER_SUPPLY_PROP_CAPACITY, POWER_SUPPLY_PROP_VOLTAGE_NOW,
	POWER_SUPPLY_PROP_CURRENT_NOW, POWER_SUPPLY_PROP_CURRENT_AVG, POWER_SUPPLY_PROP_TEMP,
	POWER_SUPPLY_PROP_CHARGE_FULL, POWER_SUPPLY_PROP_CHARGE_FULL_DESIGN,
	POWER_SUPPLY_PROP_CHARGE_COUNTER, POWER_SUPPLY_PROP_CYCLE_COUNT,
	POWER_SUPPLY_PROP_CHARGE_BEHAVIOUR,
};
static const enum power_supply_property lya_usb_properties[] = {
	POWER_SUPPLY_PROP_ONLINE, POWER_SUPPLY_PROP_USB_TYPE, POWER_SUPPLY_PROP_INPUT_CURRENT_LIMIT,
	POWER_SUPPLY_PROP_CURRENT_MAX, POWER_SUPPLY_PROP_VOLTAGE_MAX,
};
static const struct power_supply_desc lya_battery_desc = {
	.name = "lya-battery", .type = POWER_SUPPLY_TYPE_BATTERY,
	.properties = lya_battery_properties, .num_properties = ARRAY_SIZE(lya_battery_properties),
	.get_property = lya_battery_get_property,
	.set_property = lya_battery_set_property,
	.property_is_writeable = lya_battery_property_writeable,
	.charge_behaviours = BIT(POWER_SUPPLY_CHARGE_BEHAVIOUR_AUTO) |
		BIT(POWER_SUPPLY_CHARGE_BEHAVIOUR_INHIBIT_CHARGE),
};
static const struct power_supply_desc lya_usb_desc = {
	.name = "lya-usb", .type = POWER_SUPPLY_TYPE_USB,
	.usb_types = BIT(POWER_SUPPLY_USB_TYPE_UNKNOWN) | BIT(POWER_SUPPLY_USB_TYPE_SDP) |
		BIT(POWER_SUPPLY_USB_TYPE_CDP) | BIT(POWER_SUPPLY_USB_TYPE_DCP),
	.properties = lya_usb_properties, .num_properties = ARRAY_SIZE(lya_usb_properties),
	.get_property = lya_battery_get_property,
	.set_property = lya_battery_set_property,
	.property_is_writeable = lya_battery_property_writeable,
};

#if IS_ENABLED(CONFIG_HUAWEI_LYA_FINGERPRINT)
static ssize_t emui_charge_type_show(struct device *dev,
		struct device_attribute *attr, char *buf)
{
	struct lya_battery_power *b = power_supply_get_drvdata(dev_get_drvdata(dev));
	enum power_supply_usb_type source;
	int type;
	ssize_t ret;

	mutex_lock(&b->mutex);
	if (!b->valid || time_after(jiffies, b->sampled_at + 60 * HZ)) {
		ret = b->last_error ?: -EAGAIN;
		goto out;
	}

	/* EMUI's huawei_usb_charger_type, reported to the stock biometric HAL. */
	source = lya_battery_source_valid(b) ? b->source_type : POWER_SUPPLY_USB_TYPE_UNKNOWN;
	if (!b->online)
		type = 5;
	else if (source == POWER_SUPPLY_USB_TYPE_SDP)
		type = 0;
	else if (source == POWER_SUPPLY_USB_TYPE_CDP)
		type = 1;
	else if (source == POWER_SUPPLY_USB_TYPE_DCP)
		type = 3;
	else
		type = 2;
	ret = sysfs_emit(buf, "%d\n", type);
out:
	mutex_unlock(&b->mutex);
	return ret;
}

static DEVICE_ATTR_RO(emui_charge_type);
static struct attribute *lya_usb_compat_attrs[] = {
	&dev_attr_emui_charge_type.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_usb_compat);
#endif

static ssize_t sample_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);
	ssize_t size;

	mutex_lock(&b->mutex);
	if (!b->valid || time_after(jiffies, b->sampled_at + 60 * HZ))
		size = sysfs_emit(buf, "valid=0 error=%d\n", b->last_error ?: -EAGAIN);
	else
		size = sysfs_emit(buf, "valid=1 sequence=%u capacity=%d voltage_uv=%d current_out_ua=%d average_out_ua=%d temperature_decic=%d nominal_fcc_uah=%d remaining_uah=%d unusable_uah=%d full_uah=%d status=%d health=%d online=%u phase=%u control_enabled=%u control_faulted=%u control_current_ma=%d monitor_awake=%u eoc_armed=%u eoc_qualifying=%u\n",
			b->sample_sequence, b->capacity.percent, b->sample.voltage_uv, b->sample.current_out_ua,
			b->average_current_out_ua, b->temperature_decic, b->charge.nominal_fcc_uah,
			b->charge.remaining_uah, b->load.unusable_uah, b->capacity.full_uah,
			b->status, b->health, b->online, b->charger_state.charge_phase,
			b->control_enabled, b->control_faulted, b->control_current_ma, b->monitor_awake,
			b->termination.armed, b->termination.tracking);
	mutex_unlock(&b->mutex);
	return size;
}
#ifdef CONFIG_THERMAL_EMULATION
/* Root-only diagnostic hook. Real telemetry/NTC/faults remain authoritative. */
static int lya_battery_set_diagnostic_temperature(struct lya_battery_power *b, int value)
{
	int ret = 0;

	if (value != -1000 && (value < -400 || value > 1250))
		return -EINVAL;
	mutex_lock(&b->mutex);
	if (b->stopping) {
		ret = -ESHUTDOWN;
		goto out;
	}
	if (!b->control_enabled) {
		ret = -EOPNOTSUPP;
		goto out;
	}
	/* Inhibit first; changing a diagnostic value never enables from cache. */
	if (!b->suspended) {
		ret = lya_battery_stop_fcp(b);
		ret = ret ?: lya_battery_charger_control(b->charger, 0,
			lya_charge_input_limit(b->source_allowed_ma), 4200, false);
		b->control_current_ma = 0;
		if (ret) {
			b->control_faulted = true;
			b->valid = false;
			b->last_error = ret;
			goto out;
		}
		if (b->valid && b->online)
			b->status = POWER_SUPPLY_STATUS_NOT_CHARGING;
	}
	if (value == -1000 || !b->diagnostic_enabled)
		memset(&b->diagnostic_policy, 0, sizeof(b->diagnostic_policy));
	b->diagnostic_enabled = value != -1000;
	b->diagnostic_temperature = value;
	if (b->ready && !b->suspended && !b->pm_transition)
		mod_delayed_work(system_power_efficient_wq, &b->poll, 0);
out:
	lya_battery_update_monitor(b);
	mutex_unlock(&b->mutex);
	return ret;
}

static ssize_t diagnostic_charge_temperature_show(struct device *dev,
		struct device_attribute *attr, char *buf)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);
	ssize_t size;

	mutex_lock(&b->mutex);
	size = b->diagnostic_enabled ? sysfs_emit(buf, "%d\n", b->diagnostic_temperature) :
		sysfs_emit(buf, "off\n");
	mutex_unlock(&b->mutex);
	return size;
}

static ssize_t diagnostic_charge_temperature_store(struct device *dev,
		struct device_attribute *attr, const char *buf, size_t size)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);
	int value = -1000, ret;

	if (!sysfs_streq(buf, "off")) {
		ret = kstrtoint(buf, 10, &value);
		if (ret)
			return ret;
		if (value < -400 || value > 1250)
			return -EINVAL;
	}
	ret = lya_battery_set_diagnostic_temperature(b, value);
	return ret ? ret : size;
}
static DEVICE_ATTR(diagnostic_charge_temperature, 0600,
	diagnostic_charge_temperature_show, diagnostic_charge_temperature_store);
#endif
static ssize_t charging_sleep_state_show(struct device *dev,
		struct device_attribute *attr, char *buf)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);
	ssize_t count;

	mutex_lock(&b->mutex);
	count = sysfs_emit(buf, "rtc=%u requested=%u retained=%u retained_callbacks=%u alarm_pending=%u alarm_wakes=%u deadline_ns=%lld dcp_settle_until_ns=%lld full_rechecks=%u full_recheck_until_ns=%lld\n",
		!!alarmtimer_get_rtcdev(), b->sleep_requested, b->sleep_retained,
		b->sleep_keeps, b->alarm_armed && ktime_before(ktime_get_boottime(), b->sleep_deadline),
		READ_ONCE(b->alarm_wakes), (long long)ktime_to_ns(b->sleep_deadline),
		(long long)ktime_to_ns(b->dcp_settle_until), b->full_rechecks,
		(long long)ktime_to_ns(b->full_recheck_until));
	mutex_unlock(&b->mutex);
	return count;
}
static DEVICE_ATTR_RO(charging_sleep_state);
static DEVICE_ATTR_RO(sample);
static struct attribute *lya_battery_power_attrs[] = {
	&dev_attr_sample.attr,
	&dev_attr_charging_sleep_state.attr,
#ifdef CONFIG_THERMAL_EMULATION
	&dev_attr_diagnostic_charge_temperature.attr,
#endif
	NULL
};
ATTRIBUTE_GROUPS(lya_battery_power);

static void lya_battery_cancel_poll(void *data)
{
	struct lya_battery_power *b = data;

	mutex_lock(&b->mutex);
	b->stopping = true;
	b->ready = false;
	mutex_unlock(&b->mutex);
	alarm_cancel(&b->sleep_alarm);
	cancel_delayed_work_sync(&b->poll);
	mutex_lock(&b->mutex);
	if (b->alarm_wake)
		__pm_relax(b->alarm_wake);
	b->alarm_armed = false;
	lya_battery_stop_fcp(b);
	if (b->control_enabled)
		lya_battery_charger_control(b->charger, 0, 0, 4200, false);
	b->valid = false;
	lya_battery_update_monitor(b);
	mutex_unlock(&b->mutex);
}

static int lya_battery_power_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_battery_power *b;
	struct power_supply_config config = {};
#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
	struct lya_nvme_battery nv;
#endif
	int ret;

	if (!of_machine_is_compatible("huawei,lya"))
		return -ENODEV;
	b = devm_kzalloc(dev, sizeof(*b), GFP_KERNEL);
	if (!b)
		return -ENOMEM;
	b->dev = dev;
#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
	ret = lya_nvme_read_battery(&nv);
	if (ret)
		return dev_err_probe(dev, ret, "battery NV state unavailable\n");
	b->learned_full_uah = nv.learned_full_uah;
	b->cycle_hundredths = nv.cycles_hundredths;
#else
	if (of_property_read_u32(dev->of_node, "huawei,learned-full-microamp-hours", &b->learned_full_uah) ||
	    of_property_read_u32(dev->of_node, "huawei,charge-cycles-hundredths", &b->cycle_hundredths) ||
	    b->learned_full_uah < 100000 || b->learned_full_uah > 10000000 ||
	    b->cycle_hundredths > 100000000)
		return -EINVAL;
#endif
	if (of_property_read_u32(dev->of_node, "huawei,design-capacity-microamp-hours", &b->design_uah) ||
	    of_property_read_u32(dev->of_node, "huawei,termination-percent", &b->termination_percent) ||
	    b->design_uah < 100000 || b->design_uah > 10000000 ||
	    b->termination_percent < 50 || b->termination_percent > 100)
		return -EINVAL;
	b->coul = devm_lya_battery_coul_get(dev);
	if (IS_ERR(b->coul))
		return dev_err_probe(dev, PTR_ERR(b->coul), "Coul/NTC provider unavailable\n");
	b->charger = devm_lya_battery_charger_get(dev);
	if (IS_ERR(b->charger))
		return dev_err_probe(dev, PTR_ERR(b->charger), "Hi6523 provider unavailable\n");
	b->source_managed = of_property_read_bool(dev->of_node, "huawei,bc12-source-managed");
	if (b->source_managed) {
		b->vbus_events = devm_lya_pmic_vbus_get(dev);
		if (IS_ERR(b->vbus_events))
			return dev_err_probe(dev, PTR_ERR(b->vbus_events), "PMIC VBUS events unavailable\n");
	}
	b->source_allowed_ma = b->source_managed ? 0 : 100;
	b->control_enabled = of_property_read_bool(dev->of_node, "huawei,conservative-charge-control");
	if (b->control_enabled) {
		ret = lya_battery_charger_control(b->charger, 0,
			lya_charge_input_limit(b->source_allowed_ma), 4200, false);
		if (ret)
			return dev_err_probe(dev, ret, "cannot inhibit inherited charging\n");
	}
	mutex_init(&b->mutex);
	INIT_DELAYED_WORK(&b->poll, lya_battery_poll);
	alarm_init(&b->sleep_alarm, ALARM_BOOTTIME, lya_battery_alarm);
	if (b->control_enabled) {
		b->monitor_wake = wakeup_source_register(dev, "lya-usb-charge-monitor");
		if (!b->monitor_wake)
			return -ENOMEM;
		b->alarm_wake = wakeup_source_register(dev, "lya-dcp-charge-alarm");
		if (!b->alarm_wake) {
			wakeup_source_unregister(b->monitor_wake);
			return -ENOMEM;
		}
		ret = devm_add_action_or_reset(dev, lya_battery_monitor_unregister, b);
		if (ret)
			return ret;
	}
	b->last_error = -EAGAIN;
	dev_set_drvdata(dev, b);
	config.drv_data = b;
	config.fwnode = dev_fwnode(dev);
	b->battery = devm_power_supply_register(dev, &lya_battery_desc, &config);
	if (IS_ERR(b->battery))
		return PTR_ERR(b->battery);
#if IS_ENABLED(CONFIG_HUAWEI_LYA_FINGERPRINT)
	config.attr_grp = lya_usb_compat_groups;
#endif
	b->usb = devm_power_supply_register(dev, &lya_usb_desc, &config);
	if (IS_ERR(b->usb))
		return PTR_ERR(b->usb);
	/* LIFO devres: cancel worker before unregistering either supply/provider. */
	ret = devm_add_action_or_reset(dev, lya_battery_cancel_poll, b);
	if (ret)
		return ret;
	/* DWC3 can acquire the USB supply during registration. Its setter may
	 * tighten input immediately, but may not queue a poll or notify a supply
	 * until both registrations and cleanup are complete.
	 */
	mutex_lock(&b->mutex);
	b->ready = true;
	mutex_unlock(&b->mutex);
	/* Allow firmware/USB IPC initialization to settle before the first ADC request. */
	queue_delayed_work(system_power_efficient_wq, &b->poll,
			   msecs_to_jiffies(b->control_enabled ? 1000 : 30000));
	dev_info(dev, "live %s battery model; learned FCC %uuAh, conservative charge control=%u; no NV writes\n",
		 LYA_MODEL_NAME, b->learned_full_uah, b->control_enabled);
	return 0;
}

/* A USB PM disconnect can change source allowance while userspace is frozen.
 * Emitting PSY uevents there wakes NETLINK and aborts every automatic suspend.
 * Quiesce before any device suspend callback; defer notifications/fresh polls
 * until complete, including when another device aborts the suspend attempt.
 */
static int lya_battery_prepare(struct device *dev)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);

	mutex_lock(&b->mutex);
	b->pm_transition = true;
	lya_battery_update_monitor(b);
	mutex_unlock(&b->mutex);
	cancel_delayed_work_sync(&b->poll);
	return 0;
}

static void lya_battery_complete(struct device *dev)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);
	unsigned long delay = 0;
	ktime_t now;

	mutex_lock(&b->mutex);
	b->pm_transition = false;
	now = ktime_get_boottime();
	if (b->full_recheck_until && ktime_before(now, b->full_recheck_until))
		delay = msecs_to_jiffies(ktime_ms_delta(b->full_recheck_until, now));
	if (b->ready && !b->stopping)
		mod_delayed_work(system_power_efficient_wq, &b->poll, delay);
	mutex_unlock(&b->mutex);
}

/* Ordinary/data-source sleep inhibits. An epoch-qualified DCP grant may live
 * for one fresh eight-second RTC deadline, with the 20-second hardware WDT on.
 * USB removes bias and cold-exits the PHY as both Huawei references do.
 */
static int lya_battery_suspend(struct device *dev)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);
	ktime_t observed;
	int ret = 0, stop;

	cancel_delayed_work_sync(&b->poll);
	mutex_lock(&b->mutex);
	b->sleep_retained = false;
	b->sleep_full = false;
	if (b->sleep_requested && lya_battery_sleep_ready(b)) {
		observed = ktime_get_boottime();
		ret = lya_battery_refresh(b);
		b->last_error = ret;
		b->valid = !ret;
		if (!ret) {
			lya_battery_alarm_update(b, observed);
			b->sleep_retained = lya_battery_sleep_ready(b);
			b->sleep_full = b->sleep_retained && lya_battery_full_can_sleep(b);
		}
	}
	if (!b->sleep_retained) {
		b->sleep_requested = false;
		ret = ret ?: lya_battery_stop_fcp(b);
		lya_battery_source_revoke(b);
		if (b->control_enabled) {
			stop = lya_battery_charger_control(b->charger, 0, 0, 4200, false);
			if (stop)
				b->control_faulted = true;
			ret = ret ?: stop;
			b->control_current_ma = 0;
		}
		alarm_cancel(&b->sleep_alarm);
		b->alarm_armed = false;
	}
	if (b->sleep_retained)
		b->sleep_keeps++;
	b->suspended = !ret;
	if (b->valid)
		b->pm_usb_online = b->source_managed && b->online && lya_battery_source_valid(b);
	b->valid = false;
	lya_battery_update_monitor(b);
	mutex_unlock(&b->mutex);
	return ret;
}

static int lya_battery_resume(struct device *dev)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);
	int ret = 0, status_ret;
	struct lya_hi6523_status status;
	u8 chip, raw[2];
	bool present;

	mutex_lock(&b->mutex);
	/* Source complete must classify again. Suppliers have resumed before
	 * this consumer, so watchdog and cable checks can use live hardware.
	 */
	if (b->sleep_retained) {
		/* RTC can wake before the hrtimer callback; hold through complete. */
		__pm_stay_awake(b->alarm_wake);
		/* Inspect the previous watchdog before disable/reconfiguration can
		 * erase evidence of a missed deadline. Never silently restart it.
		 */
		status_ret = lya_battery_charger_read(b->charger, &chip, raw);
		if (!status_ret) {
			lya_hi6523_decode(raw[0], raw[1], &status);
			if (status.watchdog_fault)
				status_ret = -ETIMEDOUT;
		}
		if (status_ret)
			b->control_faulted = true;
		/* Active charging follows the usual immediate withdrawal. A
		 * clean DONE may keep its registers through the fresh DCP check
		 * until at most 10 s from the last pre-sleep supervision.
		 */
		if (!status_ret && b->sleep_full && lya_battery_valid_done(&status) &&
		    !b->control_faulted && !b->control_inhibit &&
		    b->source_type == POWER_SUPPLY_USB_TYPE_DCP && b->source_allowed_ma == 500 &&
		    lya_battery_source_valid(b) && !lya_battery_vbus_read(b->coul, &present) &&
		    present && lya_battery_source_valid(b) &&
		    ktime_before(ktime_get_boottime(), ktime_add_ms(b->sleep_deadline, 2000)))
			b->full_recheck_until = ktime_add_ms(b->sleep_deadline, 2000);
		else {
			lya_battery_source_revoke(b);
			ret = lya_battery_charger_control(b->charger, 0, 0, 4200, false);
			b->control_current_ma = 0;
			if (ret)
				b->control_faulted = true;
			ret = ret ?: status_ret;
		}
	}
	b->sleep_requested = false;
	b->sleep_retained = false;
	b->sleep_full = false;
	b->suspended = false;
	alarm_cancel(&b->sleep_alarm);
	b->alarm_armed = false;
	mutex_unlock(&b->mutex);
	/* Complete queues fresh work after every supplier has resumed. */
	return ret;
}

static int lya_battery_freeze(struct device *dev)
{
	struct lya_battery_power *b = dev_get_drvdata(dev);

	mutex_lock(&b->mutex);
	b->sleep_requested = false;
	mutex_unlock(&b->mutex);
	return lya_battery_suspend(dev);
}

static void lya_battery_shutdown(struct platform_device *pdev)
{
	lya_battery_cancel_poll(platform_get_drvdata(pdev));
}

static const struct dev_pm_ops lya_battery_pm = {
	.prepare = lya_battery_prepare,
	.complete = lya_battery_complete,
#ifdef CONFIG_PM_SLEEP
	.suspend = lya_battery_suspend,
	.resume = lya_battery_resume,
	.freeze = lya_battery_freeze,
	.thaw = lya_battery_resume,
	.poweroff = lya_battery_freeze,
	.restore = lya_battery_resume,
#endif
};

static const struct of_device_id lya_battery_power_match[] = {
	{ .compatible = "huawei,lya-battery-power" }, { }
};
MODULE_DEVICE_TABLE(of, lya_battery_power_match);
static struct platform_driver lya_battery_power_driver = {
	.probe = lya_battery_power_probe,
	.shutdown = lya_battery_shutdown,
	.driver = { .name = "lya-battery-power", .of_match_table = lya_battery_power_match,
		.pm = pm_sleep_ptr(&lya_battery_pm),
		.dev_groups = lya_battery_power_groups, .suppress_bind_attrs = true },
};
builtin_platform_driver(lya_battery_power_driver);
MODULE_LICENSE("GPL");
