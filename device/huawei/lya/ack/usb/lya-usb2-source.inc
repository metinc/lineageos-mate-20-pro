/* SPDX-License-Identifier: GPL-2.0-only */
/* Single fixed-sink source owner. No host, Type-C current or PD negotiation. */
#if IS_ENABLED(CONFIG_HUAWEI_LYA_BATTERY_POWER)
static bool lya_fcp_probe;
module_param_named(fcp_probe, lya_fcp_probe, bool, 0600);
MODULE_PARM_DESC(fcp_probe, "Read Huawei adapter capabilities once per verified wall attachment");
static bool lya_fcp_voltage_trial;
module_param_named(fcp_voltage_trial, lya_fcp_voltage_trial, bool, 0600);
MODULE_PARM_DESC(fcp_voltage_trial, "Verify the Huawei adapter's 9 V transition and 5 V rollback");
static bool lya_fcp_charge = true;
module_param_named(fcp_charge, lya_fcp_charge, bool, 0600);
MODULE_PARM_DESC(fcp_charge, "Allow supervised Huawei 9 V FCP charging (default on)");
static bool lya_scp_auth_probe;
#ifdef CONFIG_HUAWEI_LYA_SCP_AUTH
module_param_named(scp_auth_probe, lya_scp_auth_probe, bool, 0600);
MODULE_PARM_DESC(scp_auth_probe, "Authenticate a Huawei SCP adapter without a charging grant");
#endif
static bool lya_scp_isolation_probe;
static bool lya_scp_lvc_probe;
#ifdef CONFIG_HUAWEI_LYA_SCP_HARDWARE
module_param_named(scp_isolation_probe, lya_scp_isolation_probe, bool, 0600);
MODULE_PARM_DESC(scp_isolation_probe, "Pulse the normal charge-path cutoff at 5 V once");
module_param_named(scp_lvc_probe, lya_scp_lvc_probe, bool, 0600);
MODULE_PARM_DESC(scp_lvc_probe, "Verify low-voltage SCP adapter control and 5 V rollback once");
#endif

static int lya_source_contract(struct lya_usb2_glue *g, enum power_supply_usb_type type, unsigned int epoch)
{
	return lya_battery_source_set(g->source_usb, type, epoch);
}

struct lya_source_observation {
	struct lya_usb2_glue *owner;
	unsigned int epoch;
};

static int lya_source_vbus_read(void *data, bool *present)
{
	struct lya_source_observation *observation = data;
	struct lya_usb2_glue *g = observation->owner;
	int ret;

	if (observation->epoch != lya_pmic_vbus_epoch(g->vbus_events))
		return -ENOLINK;
	ret = lya_battery_vbus_read(g->source_coul, present);
	if (ret)
		return ret;
	return observation->epoch == lya_pmic_vbus_epoch(g->vbus_events) ? 0 : -ENOLINK;
}

/* Atomic notifier: hold wake and queue; never perform I2C, SPMI or controller operations here.
 * The PMIC owner already requested wake on the shared parent IRQ.
 */
static int lya_source_vbus_event(struct notifier_block *notifier, unsigned long event, void *data)
{
	struct lya_usb2_glue *g = container_of(notifier, struct lya_usb2_glue, source_notifier);

	if (data != g->vbus_events || (event != LYA_PMIC_VBUS_RISE && event != LYA_PMIC_VBUS_FALL))
		return NOTIFY_DONE;
	if (READ_ONCE(g->source_irq_armed) && !READ_ONCE(g->source_stopping)) {
		__pm_stay_awake(g->source_wake);
		mod_delayed_work(system_freezable_wq, &g->source_work, 0);
	}
	return NOTIFY_OK;
}

static int lya_source_check_dcp(struct lya_usb2_glue *g, const struct lya_bc12_vbus *vbus)
{
	int ret;

	g->source_bias_valid = false;
	ret = lya_usb2_phy_bc12_check(g->phy, vbus, &g->source_bias);
	if (!ret) {
		g->source_bias_sequence++;
		g->source_bias_valid = true;
	}
	return ret;
}

static int lya_source_fcp_probe(struct lya_usb2_glue *g, const struct lya_bc12_vbus *vbus,
				unsigned int epoch, enum lya_fcp_mode mode)
{
	struct lya_fcp_capabilities caps = {};
	enum lya_bc12_type kind;
	int ret, restore;

	g->source_fcp_probed = true;
	g->source_bias_valid = false;
	if (mode == LYA_SCP_ISOLATION_TRIAL)
		WRITE_ONCE(lya_scp_isolation_probe, false);
	if (mode == LYA_SCP_LVC_TRIAL)
		WRITE_ONCE(lya_scp_lvc_probe, false);
	/* The Hi6523 comparator must own the pins without SoC DCP stimulus. */
	ret = lya_usb2_phy_bc12_end(g->phy);
	if (ret)
		return ret;
	ret = lya_battery_source_fcp_probe(g->source_usb, epoch, mode, &caps, &restore);
	if (mode == LYA_SCP_ISOLATION_TRIAL) {
		dev_info(g->dev, "LYA_SCP isolation epoch=%u before_mv=%d cutoff_mv=%d restored_mv=%d result=%d restore=%d\n",
			 epoch, caps.normal_path_before_mv, caps.normal_path_cutoff_mv,
			 caps.normal_path_restored_mv, ret, restore);
		dev_info(g->dev, "LYA_SCP VAC epoch=%u before_mv=%d cutoff_mv=%d restored_mv=%d cutoff_error=%d restored_error=%d\n",
			 epoch, caps.scp_vac_before_mv, caps.scp_vac_cutoff_mv,
			 caps.scp_vac_restored_mv, caps.scp_vac_cutoff_error,
			 caps.scp_vac_restored_error);
		if (caps.normal_path_before_mv)
			dev_info(g->dev, "LYA_SCP RT9748 epoch=%u device_info=0x%02x adc_control=0x%02x charge_control=0x%02x result=%d\n",
				 epoch, caps.scp_load_switch.device_info, caps.scp_load_switch.adc_control,
				 caps.scp_load_switch.charge_control, caps.scp_load_switch.error);
		if (caps.normal_path_before_mv && !caps.scp_load_switch.error)
			dev_info(g->dev, "LYA_SCP RT9748 ADC epoch=%u vbus_mv=%d ibus_ma=%d vbat_mv=%d ibat_ma=%d\n",
				 epoch, caps.scp_load_switch.vbus_mv, caps.scp_load_switch.ibus_ma,
				 caps.scp_load_switch.vbat_mv, caps.scp_load_switch.ibat_ma);
	}
	if (mode == LYA_SCP_LVC_TRIAL)
		dev_info(g->dev, "LYA_SCP LVC epoch=%u start_mv=%d measured_mv=%d adapter_mv=%u restored_mv=%d result=%d restore=%d\n",
			 epoch, caps.trial_lvc_start_mv, caps.trial_lvc_mv, caps.trial_lvc_reported_mv,
			 caps.trial_5v_mv, ret, restore);
	if (restore) {
		dev_err(g->dev, "LYA_USB_SOURCE trial restore failed: %d\n", restore);
		return -EIO;
	}
	if (mode == LYA_SCP_AUTH_TRIAL)
		dev_info(g->dev, "LYA_SCP auth epoch=%u result=%d scp_type=%02x,%02x,%02x\n",
			 epoch, ret, caps.scp_type0, caps.scp_type1, caps.scp_direct_type);
	else if (mode != LYA_SCP_ISOLATION_TRIAL && mode != LYA_SCP_LVC_TRIAL) {
		if (ret)
			dev_info(g->dev, "LYA_FCP probe epoch=%u result=%d\n", epoch, ret);
		else
			dev_info(g->dev, "LYA_FCP probe epoch=%u vendor=%u voltage_mv=%u,%u,%u power_mw=%u scp_lvc=%u scp_sc=%u scp_type=%02x,%02x,%02x\n",
				 epoch, caps.vendor, caps.voltage_mv[0], caps.voltage_mv[1],
				 caps.voltage_mv[2], caps.fcp_max_power_mw,
				 caps.scp_low_voltage, caps.scp_switch_capacitor,
				 caps.scp_type0, caps.scp_type1, caps.scp_direct_type);
	}
	if (caps.scp_limits.max_mv || caps.scp_limits_error)
		dev_info(g->dev, "LYA_SCP limits epoch=%u voltage_mv=%u,%u current_ma=%u,%u usable_ma=%u,%u result=%d\n",
			 epoch, caps.scp_limits.min_mv, caps.scp_limits.max_mv,
			 caps.scp_limits.min_ma, caps.scp_limits.max_ma,
			 caps.scp_limits.usable_min_ma, caps.scp_limits.usable_max_ma,
			 caps.scp_limits_error);
	if (caps.scp_output_mv || caps.scp_output_error)
		dev_info(g->dev, "LYA_SCP output epoch=%u voltage_mv=%u current_ma=%u result=%d\n",
			 epoch, caps.scp_output_mv, caps.scp_output_ma, caps.scp_output_error);
	if (mode == LYA_FCP_VOLTAGE_TRIAL && !ret)
		dev_info(g->dev, "LYA_FCP voltage trial epoch=%u measured_9v_mv=%d restored_5v_mv=%d\n",
			 epoch, caps.trial_9v_mv, caps.trial_5v_mv);
	if (mode == LYA_FCP_CHARGE && !ret) {
		g->source_fcp = true;
		dev_info(g->dev, "LYA_FCP charge epoch=%u voltage_mv=%d\n", epoch,
			 caps.trial_9v_mv);
		return 0;
	}
	ret = lya_usb2_phy_bc12_begin(g->phy, vbus, &kind);
	if (ret)
		return ret;
	if (kind != LYA_BC12_DCP)
		return -EAGAIN;
	return lya_source_check_dcp(g, vbus);
}

static int lya_source_clear(struct lya_usb2_glue *g)
{
	int ret = lya_source_contract(g, POWER_SUPPLY_USB_TYPE_UNKNOWN, 0);

	g->source_bias_valid = false;
	/* Never release bias/reconfigure data before withdrawing charge permission. */
	if (ret)
		return ret;
	if (g->source_child) {
		of_platform_depopulate(g->dev);
		g->source_child = false;
		g->source_needs_halt = true;
	}
	ret = lya_usb2_phy_bc12_end(g->phy);
	if (!ret) {
		g->source_fcp = false;
		g->source_kind = LYA_BC12_UNKNOWN;
	}
	return ret;
}

/* source_lock held. of_platform_depopulate synchronously stops DWC3 DMA/IRQs
 * and drops child PHY references. Generic gadget drivers stay registered and
 * can bind to the replacement UDC (gadget_match_driver in upstream udc/core.c).
 */
/* Removal must have stopped the real controller, not merely balanced PHY
 * references. Parent clocks stay held; read only after the child is gone.
 */
static int lya_source_controller_stopped(struct lya_usb2_glue *g)
{
	void __iomem *core;
	int ret;

	if (!g->source_needs_halt)
		return 0;
	ret = lya_usb2_phy_check(g->phy, true);
	if (ret)
		return ret;
	core = ioremap(g->core_ctrl + (0xc704 - LYA_DWC3_GUCTL1), 12);
	if (!core)
		return -ENOMEM;
	g->source_stopped_dctl = readl(core);
	g->source_stopped_dsts = readl(core + 8);
	iounmap(core);
	if ((g->source_stopped_dctl & BIT(31)) || !(g->source_stopped_dsts & BIT(22)))
		return -EBUSY;
	g->source_needs_halt = false;
	return 0;
}

static int lya_source_step(struct lya_usb2_glue *g)
{
	struct lya_source_observation observation = { .owner = g,
		.epoch = lya_pmic_vbus_epoch(g->vbus_events) };
	struct lya_bc12_vbus vbus = { .read = lya_source_vbus_read, .ctx = &observation };
	enum lya_bc12_type kind;
	enum power_supply_usb_type type;
	union power_supply_propval contract_state;
	bool present, full_recheck = false;
	int ret;

	if (g->source_seen_epoch != observation.epoch) {
		g->source_recheck = true;
		g->source_fcp_probed = false;
	}
	if (g->source_recheck) {
		full_recheck = g->source_kind == LYA_BC12_DCP && !g->source_child && !g->source_fcp &&
			g->source_seen_epoch == observation.epoch &&
			lya_battery_source_full_recheck(g->source_usb, observation.epoch);
		if (!full_recheck) {
			ret = lya_source_clear(g);
			if (ret)
				return ret;
		}
		g->source_recheck = false;
		g->source_seen_epoch = observation.epoch;
	}
	ret = lya_source_vbus_read(&observation, &present);
	if (ret)
		return ret;
	g->source_present = present;
	if (!present)
		return g->source_kind == LYA_BC12_UNKNOWN ? 0 : lya_source_clear(g);
	if (!full_recheck && g->source_kind != LYA_BC12_UNKNOWN) {
		ret = power_supply_get_property(g->source_usb, POWER_SUPPLY_PROP_USB_TYPE, &contract_state);
		if (ret)
			return ret;
		if (contract_state.intval != POWER_SUPPLY_USB_TYPE_UNKNOWN) {
			if (g->source_fcp) {
				if (READ_ONCE(lya_fcp_charge))
					return 0;
			} else if (g->source_kind != LYA_BC12_DCP) {
				return lya_usb2_phy_check(g->phy, true);
			} else if (g->source_fcp_probed || !READ_ONCE(lya_fcp_charge) ||
				   !lya_battery_source_fcp_ready(g->source_usb, observation.epoch)) {
				return lya_source_check_dcp(g, &vbus);
			}
		}
		/* The battery revoked this source or the mode needs to change. */
		ret = lya_source_clear(g);
		if (ret)
			return ret;
	}
	/* Child must be absent at every comparator drive, including rechecks. */
	if (g->source_child)
		return -EBUSY;
	ret = lya_source_controller_stopped(g);
	if (ret)
		return ret;
	ret = lya_usb2_phy_bc12_begin(g->phy, &vbus, &kind);
	if (ret)
		return ret;
	if (kind != LYA_BC12_SDP && kind != LYA_BC12_CDP && kind != LYA_BC12_DCP)
		return -EINVAL;
	type = kind == LYA_BC12_DCP ? POWER_SUPPLY_USB_TYPE_DCP :
		kind == LYA_BC12_CDP ? POWER_SUPPLY_USB_TYPE_CDP : POWER_SUPPLY_USB_TYPE_SDP;
	if (kind == LYA_BC12_DCP) {
		bool try_voltage = READ_ONCE(lya_fcp_voltage_trial);
		bool fast_charge = READ_ONCE(lya_fcp_charge);
		bool try_auth = READ_ONCE(lya_scp_auth_probe);
		bool try_isolation = READ_ONCE(lya_scp_isolation_probe);
		bool try_lvc = READ_ONCE(lya_scp_lvc_probe);
		enum lya_fcp_mode mode = try_isolation ? LYA_SCP_ISOLATION_TRIAL :
			try_auth ? LYA_SCP_AUTH_TRIAL :
			try_lvc ? LYA_SCP_LVC_TRIAL :
			try_voltage ? LYA_FCP_VOLTAGE_TRIAL :
			fast_charge ? LYA_FCP_CHARGE : LYA_FCP_CAPABILITIES;

		ret = lya_source_check_dcp(g, &vbus);
		if (ret)
			return ret;
		if (!full_recheck && !g->source_fcp_probed &&
		    (try_isolation || try_auth || try_lvc || try_voltage || fast_charge ||
		     READ_ONCE(lya_fcp_probe)) &&
		    (mode != LYA_FCP_CHARGE || lya_battery_source_fcp_ready(g->source_usb, observation.epoch))) {
			ret = lya_source_fcp_probe(g, &vbus, observation.epoch, mode);
			if (ret)
				return ret;
		}
	}
	if (!g->source_fcp) {
		ret = lya_source_contract(g, type, observation.epoch);
		if (ret)
			return ret;
	}
	if (kind != LYA_BC12_DCP) {
		/* CDP uses the same conservative configured USB allowance as SDP.
		 * Do not carry analog detection bias into an active data controller.
		 */
		g->source_child = true; /* Also clean up partial population on failure. */
		ret = of_platform_populate(g->dev->of_node, NULL, NULL, g->dev);
		if (ret)
			return ret;
	}
	g->source_kind = kind;
	g->source_generation++;
	dev_info(g->dev, "LYA_USB_SOURCE generation=%u kind=%u data=%u\n",
		 g->source_generation, kind, g->source_child);
	return 0;
}

/* Retry classification even if Android sleeps with no usable source grant.
 * This callback only holds wake and queues work; PHY/SPMI/I2C wait for resume.
 */
static void lya_source_retry_alarm(struct alarm *alarm, ktime_t now)
{
	struct lya_usb2_glue *g = container_of(alarm, struct lya_usb2_glue, source_retry_alarm);

	(void)now;
	if (!READ_ONCE(g->source_irq_armed) || READ_ONCE(g->source_stopping))
		return;
	WRITE_ONCE(g->source_retry_wakes, READ_ONCE(g->source_retry_wakes) + 1);
	__pm_stay_awake(g->source_wake);
	mod_delayed_work(system_freezable_wq, &g->source_work, 0);
}

/* source_lock held. This deadline grants no current and may use fresh time;
 * battery charging deadlines are separately anchored to fresh acquisition.
 */
static bool lya_source_retry_arm(struct lya_usb2_glue *g, unsigned int delay_ms)
{
	if (!alarmtimer_get_rtcdev())
		return false;
	g->source_retry_deadline = ktime_add_ms(ktime_get_boottime(), delay_ms);
	g->source_retry_armed = true;
	alarm_start(&g->source_retry_alarm, g->source_retry_deadline);
	return true;
}

static void lya_source_poll(struct work_struct *work)
{
	struct lya_usb2_glue *g = container_of(to_delayed_work(work), struct lya_usb2_glue, source_work);
	int ret = 0, cleanup;
	bool retry_awake = false;

	mutex_lock(&g->source_lock);
	if (g->source_stopping || g->source_pm || g->source_error)
		goto out;
	/* A queued old poll cannot bypass a deferred retry. A physical epoch
	 * change overrides it immediately; the old cable's grant is already off.
	 */
	if (g->source_retry_armed && ktime_before(ktime_get_boottime(), g->source_retry_deadline) &&
	    g->source_seen_epoch == lya_pmic_vbus_epoch(g->vbus_events))
		goto out;
	alarm_cancel(&g->source_retry_alarm);
	g->source_retry_armed = false;
	ret = lya_source_step(g);
	if (ret) {
		cleanup = lya_source_clear(g);
		/* Absent source during detection is a normal cable edge. Timeout
		 * may retry with no data/charge allowance; all other failures latch.
		 */
		if (cleanup || (ret != -ENOLINK && ret != -ETIMEDOUT && ret != -EAGAIN)) {
			g->source_error = cleanup ?: ret;
			dev_err(g->dev, "LYA_USB_SOURCE fault=%d cleanup=%d\n", ret, cleanup);
			goto out;
		}
	}
	if (ret == -ETIMEDOUT || ret == -ENOLINK) {
		if (lya_source_retry_arm(g, ret == -ETIMEDOUT ? 5000 : 1000))
			goto out;
		/* Without a wake-capable RTC, stay awake for the existing retry. */
		retry_awake = true;
	}
	if (ret == -EAGAIN)
		retry_awake = true;
	if (retry_awake)
		__pm_stay_awake(g->source_wake);
	queue_delayed_work(system_freezable_wq, &g->source_work,
			   msecs_to_jiffies(ret == -EAGAIN ? 20 : ret == -ETIMEDOUT ? 5000 : 1000));
out:
	/* Supplier complete may follow ours. Retain wake ownership while retrying
	 * its temporary -EAGAIN; no charge permission survives the failed step.
	 */
	if (g->source_wake && !retry_awake)
		__pm_relax(g->source_wake);
	mutex_unlock(&g->source_lock);
}

static void lya_source_wake_unregister(void *data)
{
	struct lya_usb2_glue *g = data;

	alarm_cancel(&g->source_retry_alarm);
	wakeup_source_unregister(g->source_wake);
}

static void lya_source_supply_put(void *data)
{
	power_supply_put(data);
}

static int lya_source_init(struct lya_usb2_glue *g)
{
	int ret;

	g->vbus_events = devm_lya_pmic_vbus_get(g->dev);
	if (IS_ERR(g->vbus_events))
		return PTR_ERR(g->vbus_events);
	g->source_coul = devm_lya_battery_coul_get(g->dev);
	if (IS_ERR(g->source_coul))
		return PTR_ERR(g->source_coul);
	g->source_usb = power_supply_get_by_name("lya-usb");
	if (!g->source_usb)
		return -EPROBE_DEFER;
	ret = devm_add_action_or_reset(g->dev, lya_source_supply_put, g->source_usb);
	if (ret)
		return ret;
	if (!device_is_bound(g->source_usb->dev.parent))
		return -EPROBE_DEFER;
	if (!device_link_add(g->dev, g->source_usb->dev.parent, DL_FLAG_AUTOREMOVE_CONSUMER))
		return -ENOMEM;
	g->source_wake = wakeup_source_register(g->dev, "lya-usb-source-recovery");
	if (!g->source_wake)
		return -ENOMEM;
	alarm_init(&g->source_retry_alarm, ALARM_BOOTTIME, lya_source_retry_alarm);
	ret = devm_add_action_or_reset(g->dev, lya_source_wake_unregister, g);
	if (ret)
		return ret;
	mutex_init(&g->source_lock);
	INIT_DELAYED_WORK(&g->source_work, lya_source_poll);
	g->source_recheck = true;
	/* Withdraw before probe succeeds; work starts only after initialization. */
	ret = lya_source_contract(g, POWER_SUPPLY_USB_TYPE_UNKNOWN, 0);
	if (ret)
		return ret;
	g->source_notifier.notifier_call = lya_source_vbus_event;
	return devm_lya_pmic_vbus_subscribe(g->dev, g->vbus_events, &g->source_notifier);
}

static int lya_source_prepare(struct lya_usb2_glue *g)
{
	int ret;

	if (!g->source_managed)
		return 0;
	mutex_lock(&g->source_lock);
	g->source_pm = true;
	mutex_unlock(&g->source_lock);
	cancel_delayed_work_sync(&g->source_work);
	mutex_lock(&g->source_lock);
	/* Both Huawei prepare paths remove DCP VDP_SRC before PHY shutdown.
	 * Keep only a bounded battery grant; the battery suspend callback refreshes
	 * NTC/control and arms its RTC alarm before any I2C supplier sleeps.
	 */
	ret = -EOPNOTSUPP;
	if (g->source_kind == LYA_BC12_DCP && !g->source_child && !g->source_fcp &&
	    !g->source_recheck && !g->source_error) {
		struct lya_source_observation observation = { .owner = g,
			.epoch = g->source_seen_epoch };
		struct lya_bc12_vbus vbus = { .read = lya_source_vbus_read, .ctx = &observation };

		ret = lya_source_check_dcp(g, &vbus);
		if (!ret)
			ret = lya_battery_source_sleep(g->source_usb, observation.epoch);
	}
	if (ret) {
		int revoke = lya_source_contract(g, POWER_SUPPLY_USB_TYPE_UNKNOWN, 0);

		if (revoke || (ret != -EOPNOTSUPP && ret != -ENOLINK))
			g->source_error = revoke ?: ret;
		ret = g->source_error;
	}
	g->source_recheck = true;
	g->source_bias_valid = false;
	if (ret) {
		alarm_cancel(&g->source_retry_alarm);
		g->source_retry_armed = false;
	}
	/* A delivered edge whose queued work was quiesced must not strand
	 * reclassification behind the freezer either.
	 */
	if (!ret && g->source_seen_epoch != lya_pmic_vbus_epoch(g->vbus_events) &&
	    !lya_source_retry_arm(g, 1000))
		__pm_stay_awake(g->source_wake);
	mutex_unlock(&g->source_lock);
	return ret;
}

/* PM failed after prepare may have preserved a timed DCP grant. Revoke it
 * before returning the error; do not attempt inaccessible PHY cleanup here.
 */
static void lya_source_pm_fault(struct lya_usb2_glue *g, int error)
{
	int ret;

	if (!g->source_managed)
		return;
	mutex_lock(&g->source_lock);
	ret = lya_source_contract(g, POWER_SUPPLY_USB_TYPE_UNKNOWN, 0);
	g->source_error = ret ?: error;
	g->source_bias_valid = false;
	alarm_cancel(&g->source_retry_alarm);
	g->source_retry_armed = false;
	__pm_relax(g->source_wake);
	mutex_unlock(&g->source_lock);
}

static void lya_source_complete(struct lya_usb2_glue *g)
{
	if (!g->source_managed)
		return;
	mutex_lock(&g->source_lock);
	g->source_pm = false;
	if (!g->source_stopping && !g->source_error && !g->faulted) {
		/* Keep SystemSuspend out until classification hands off to the
		 * battery's fresh-control wake source, or revokes a failed source.
		 */
		__pm_stay_awake(g->source_wake);
		mod_delayed_work(system_freezable_wq, &g->source_work, 0);
	}
	mutex_unlock(&g->source_lock);
}

static int lya_source_stop(struct lya_usb2_glue *g)
{
	if (!g->source_managed)
		return 0;
	mutex_lock(&g->source_lock);
	WRITE_ONCE(g->source_stopping, true);
	WRITE_ONCE(g->source_irq_armed, false);
	mutex_unlock(&g->source_lock);
	lya_pmic_vbus_unsubscribe(g->vbus_events, &g->source_notifier);
	alarm_cancel(&g->source_retry_alarm);
	cancel_delayed_work_sync(&g->source_work);
	mutex_lock(&g->source_lock);
	g->source_error = lya_source_clear(g);
	g->source_retry_armed = false;
	if (g->source_wake)
		__pm_relax(g->source_wake);
	mutex_unlock(&g->source_lock);
	return g->source_error;
}
#else
static int lya_source_init(struct lya_usb2_glue *g) { return -EOPNOTSUPP; }
static int lya_source_clear(struct lya_usb2_glue *g) { return -EOPNOTSUPP; }
static bool lya_source_retry_arm(struct lya_usb2_glue *g, unsigned int delay_ms) { return false; }
static int lya_source_prepare(struct lya_usb2_glue *g) { return 0; }
static void lya_source_complete(struct lya_usb2_glue *g) { }
static void lya_source_pm_fault(struct lya_usb2_glue *g, int error) { }
static int lya_source_stop(struct lya_usb2_glue *g) { return 0; }
#endif

static int lya_usb2_glue_prepare(struct device *dev)
{
	return lya_source_prepare(dev_get_drvdata(dev));
}

static void lya_usb2_glue_complete(struct device *dev)
{
	lya_source_complete(dev_get_drvdata(dev));
}

static ssize_t source_state_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	struct lya_usb2_glue *g = dev_get_drvdata(dev);
	ssize_t count;

	if (!g->source_managed)
		return sysfs_emit(buf, "managed=0\n");
	mutex_lock(&g->source_lock);
	count = sysfs_emit(buf, "managed=1 generation=%u kind=%u present=%u data=%u fault=%d pm=%u stopping=%u irq_epoch=%u seen_epoch=%u stopped_dctl=%08x stopped_dsts=%08x dcp_bias_valid=%u dcp_bias_sequence=%u bc_ctrl0=%08x bc_ctrl1=%08x bc_ctrl2=%08x bc_status=%08x retry_pending=%u retry_wakes=%u retry_deadline_ns=%lld\n",
		g->source_generation, g->source_kind, g->source_present, g->source_child,
		g->source_error, g->source_pm, g->source_stopping,
		lya_pmic_vbus_epoch(g->vbus_events), g->source_seen_epoch,
		g->source_stopped_dctl, g->source_stopped_dsts,
		g->source_bias_valid && !g->source_pm && !g->source_stopping && !g->source_error,
		g->source_bias_sequence, g->source_bias.ctrl0, g->source_bias.ctrl1,
		g->source_bias.ctrl2, g->source_bias.status,
		g->source_retry_armed && !g->source_stopping && !g->source_error &&
			ktime_before(ktime_get_boottime(), g->source_retry_deadline),
		READ_ONCE(g->source_retry_wakes), (long long)ktime_to_ns(g->source_retry_deadline));
	mutex_unlock(&g->source_lock);
	return count;
}
static DEVICE_ATTR_RO(source_state);

/* Revoke the current lease, stop data and classify the actual source again.
 * Renegotiation also re-arms the adapter probe after a verified wall rollback.
 */
static ssize_t source_rescan_store(struct device *dev, struct device_attribute *attr,
				   const char *buf, size_t count)
{
	struct lya_usb2_glue *g = dev_get_drvdata(dev);
	bool renegotiate = sysfs_streq(buf, "renegotiate");
	bool deferred = sysfs_streq(buf, "deferred");
	int ret = 0;

	if (!g->source_managed || (!renegotiate && !deferred && !sysfs_streq(buf, "rescan")))
		return -EINVAL;
	mutex_lock(&g->source_lock);
	if (g->source_pm || g->source_stopping || g->source_error)
		ret = -EBUSY;
	else if (renegotiate && (g->source_kind != LYA_BC12_DCP || !g->source_present ||
				 g->source_child || g->source_seen_epoch != lya_pmic_vbus_epoch(g->vbus_events)))
		ret = -EAGAIN;
	else {
		alarm_cancel(&g->source_retry_alarm);
		g->source_retry_armed = false;
		g->source_recheck = true;
		if (deferred || renegotiate) {
			ret = lya_source_clear(g);
			if (ret) {
				g->source_error = ret;
				goto out;
			}
		}
		if (renegotiate) {
			g->source_fcp_probed = false;
			g->source_recheck = false;
		} else if (deferred) {
			if (lya_source_retry_arm(g, 8000)) {
				/* Non-sync: a running poll waits on source_lock, then sees
				 * the armed deadline. No cancellation under its own mutex.
				 */
				cancel_delayed_work(&g->source_work);
				__pm_relax(g->source_wake);
				goto out;
			}
			ret = -EOPNOTSUPP;
		}
		mod_delayed_work(system_freezable_wq, &g->source_work, 0);
	}
out:
	mutex_unlock(&g->source_lock);
	return ret ?: count;
}
static DEVICE_ATTR_WO(source_rescan);
static struct attribute *lya_usb_source_attrs[] = {
	&dev_attr_source_state.attr, &dev_attr_source_rescan.attr, NULL,
};
ATTRIBUTE_GROUPS(lya_usb_source);
