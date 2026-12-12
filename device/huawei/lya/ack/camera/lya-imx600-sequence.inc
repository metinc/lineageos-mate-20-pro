/* SPDX-License-Identifier: GPL-2.0-only */

enum imx600_pin {
	IMX600_RESET, IMX600_RESET2, IMX600_VCM, IMX600_XSHUT,
};

enum camera_rail {
	CAMERA_IOVDD, CAMERA_LDO1, CAMERA_LDO2, CAMERA_LDO3, CAMERA_LDO4, CAMERA_BUCK1,
	CAMERA_TELE_DVDD,
};

static const char *const imx600_pin_names[] = {
	"camera-reset", "camera-reset2", "camera-vcm", "camera-xshut",
};

static const struct {
	const char *name;
	int microvolts;
	unsigned int delay_us;
} imx600_rails[] = {
	{ "camera-iovdd", 1800000, 0 },
	{ "camera-ldo1", 2800000, 10000 },
	{ "camera-ldo2", 2800000, 0 },
	{ "camera-ldo3", 1800000, 0 },
	{ "camera-ldo4", 2800000, 0 },
	{ "camera-buck1", 1100000, 0 },
	{ "camera-tele-dvdd", 1205000, 0 },
};

struct imx600_trial {
	struct gpio_desc *gpio[ARRAY_SIZE(imx600_pin_names)];
	struct regulator_bulk_data supplies[ARRAY_SIZE(imx600_rails)];
	int idle_uv[ARRAY_SIZE(imx600_rails)];
	struct hwspinlock *gpio0_lock;
	struct imx600_clock_state clock;
	unsigned long rails_enabled;
	unsigned long selectors_changed;
	u32 rx_attempted;
	bool mclk_attempted, pll_held;
};

static int imx600_drive_pin(struct imx600_trial *t, enum imx600_pin pin, int level)
{
	struct gpio_desc *desc = t->gpio[pin];
	int ret;

	if (pin == IMX600_RESET2) {
		ret = hwspin_lock_timeout_raw(t->gpio0_lock, 20);
		if (ret)
			return ret;
	}
	ret = gpiod_direction_output_raw(desc, level);
	if (!ret) {
		ret = gpiod_get_raw_value(desc);
		if (ret >= 0)
			ret = ret == level ? 0 : -EIO;
	}
	if (pin == IMX600_RESET2)
		hwspin_unlock_raw(t->gpio0_lock);
	return ret;
}

static int imx600_prepare_rails(struct imx600_trial *t, unsigned long rails)
{
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(t->supplies); i++) {
		struct regulator *rail = t->supplies[i].consumer;
		int ret;

		if (!(rails & BIT(i)))
			continue;
		ret = regulator_is_enabled(rail);
		if (ret)
			return ret < 0 ? ret : -EBUSY;
		ret = regulator_get_voltage(rail);
		if (ret <= 0)
			return ret ?: -EIO;
		t->idle_uv[i] = ret;
	}
	return 0;
}

static int imx600_enable_rail(struct imx600_trial *t, unsigned int i)
{
	struct regulator *rail = t->supplies[i].consumer;
	int want = imx600_rails[i].microvolts;
	int ret;

	t->selectors_changed |= BIT(i);
	ret = regulator_set_voltage(rail, want, want);
	if (ret)
		return ret;
	ret = regulator_get_voltage(rail);
	if (ret != want)
		return ret < 0 ? ret : -ERANGE;
	ret = regulator_enable(rail);
	if (ret)
		return ret;
	t->rails_enabled |= BIT(i);
	ret = regulator_is_enabled(rail);
	if (ret != 1)
		return ret < 0 ? ret : -EIO;
	if (imx600_rails[i].delay_us)
		usleep_range(imx600_rails[i].delay_us, imx600_rails[i].delay_us + 1000);
	return 0;
}

static int imx600_start_phy(struct lya_dss_power *p, struct imx600_trial *t, u32 rx_gates)
{
	int ret;

	ret = clk_prepare_enable(p->ppll2);
	if (ret)
		return ret;
	t->pll_held = true;
	ret = lya_ldi_ppll2_health(p->ppll2);
	if (ret)
		return ret;
	if (clk_get_rate(p->ppll2) != 1920000000)
		return -ERANGE;
	ret = hwspin_lock_timeout(p->lock, 20);
	if (ret)
		return ret;
	ret = imx600_configure_clocks(p, &t->clock, rx_gates == IMX576_RX_GATE);
	if (!ret) {
		t->rx_attempted = rx_gates;
		ret = imx600_gate_clock(p, 0x30, t->rx_attempted, true);
	}
	hwspin_unlock(p->lock);
	return ret;
}

static int imx600_switch_mclk(struct lya_dss_power *p, u32 gates, bool on)
{
	int ret = hwspin_lock_timeout(p->lock, 20);

	if (ret)
		return ret;
	ret = imx600_gate_clock(p, 0x50, gates, on);
	hwspin_unlock(p->lock);
	return ret;
}

static int imx600_stop_phy(struct lya_dss_power *p, struct imx600_trial *t, bool mclk_off)
{
	int ret = 0;

	if (!t->clock.configured)
		goto release;
	ret = hwspin_lock_timeout(p->lock, 20);
	if (ret)
		return ret;
	if (t->rx_attempted)
		ret = imx600_gate_clock(p, 0x30, t->rx_attempted, false);
	if (!ret && mclk_off)
		ret = imx600_restore_clock_fields(p, &t->clock);
	hwspin_unlock(p->lock);
release:
	if (!ret && mclk_off && t->pll_held)
		clk_disable_unprepare(p->ppll2);
	return ret;
}

static int imx600_power_up(struct lya_dss_power *p, struct imx600_trial *t)
{
	unsigned int i;
	int ret;

	ret = imx600_start_phy(p, t, IMX600_RX_GATES);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	ret = imx600_drive_pin(t, IMX600_VCM, 1);
	if (ret)
		return ret;
	ret = imx600_enable_rail(t, 0);
	if (ret)
		return ret;
	ret = imx600_drive_pin(t, IMX600_XSHUT, 1);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	for (i = 1; i < CAMERA_TELE_DVDD; i++) {
		ret = imx600_enable_rail(t, i);
		if (ret)
			return ret;
	}
	t->mclk_attempted = true;
	ret = imx600_switch_mclk(p, BIT(16), true);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	ret = imx600_switch_mclk(p, BIT(18), true);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	ret = imx600_drive_pin(t, IMX600_RESET, 1);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	ret = imx600_drive_pin(t, IMX600_RESET2, 1);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	return 0;
}

static int imx600_disable_rail(struct imx600_trial *t, unsigned int i)
{
	struct regulator *rail = t->supplies[i].consumer;
	int ret;

	if (t->rails_enabled & BIT(i)) {
		ret = regulator_disable(rail);
		if (ret)
			return ret;
	}
	ret = regulator_is_enabled(rail);
	if (ret)
		return ret < 0 ? ret : -EIO;
	if (!(t->selectors_changed & BIT(i)))
		return 0;
	ret = regulator_set_voltage(rail, t->idle_uv[i], t->idle_uv[i]);
	if (ret)
		return ret;
	ret = regulator_get_voltage(rail);
	return ret == t->idle_uv[i] ? 0 : (ret < 0 ? ret : -ERANGE);
}

static int imx600_power_down(struct lya_dss_power *p, struct imx600_trial *t)
{
	int ret, first, mclk_off = 0;
	unsigned int i;

	first = imx600_drive_pin(t, IMX600_RESET2, 0);
	usleep_range(1000, 1500);
	ret = imx600_drive_pin(t, IMX600_RESET, 0);
	first = first ?: ret;
	if (t->mclk_attempted)
		mclk_off = imx600_switch_mclk(p, IMX600_MCLK_GATES, false);
	first = first ?: mclk_off;
	for (i = CAMERA_TELE_DVDD; i-- > 1; ) {
		ret = imx600_disable_rail(t, i);
		first = first ?: ret;
	}
	ret = imx600_drive_pin(t, IMX600_XSHUT, 0);
	first = first ?: ret;
	ret = imx600_disable_rail(t, 0);
	first = first ?: ret;
	ret = imx600_drive_pin(t, IMX600_VCM, 0);
	first = first ?: ret;
	ret = imx600_stop_phy(p, t, !mclk_off);
	return first ?: ret;
}

static int imx600_sequence(struct lya_dss_power *p, struct imx600_trial *t,
			   int (*sensor_action)(struct lya_dss_power *p, void *data), void *data)
{
	struct device *dev = p->dev;
	struct pinctrl_state *state;
	struct pinctrl *pinctrl;
	unsigned int i;
	int ret, restore;

	ret = imx600_prepare_rails(t, GENMASK(CAMERA_TELE_DVDD - 1, 0));
	if (ret)
		return ret;
	pinctrl = pinctrl_get(dev);
	if (IS_ERR(pinctrl))
		return PTR_ERR(pinctrl);
	state = pinctrl_lookup_state(pinctrl, "camera");
	if (IS_ERR(state)) {
		ret = PTR_ERR(state);
		goto put_pinctrl;
	}
	ret = pinctrl_select_state(pinctrl, state);
	if (ret)
		goto put_pinctrl;
	for (i = 0; i < ARRAY_SIZE(t->gpio); i++) {
		ret = imx600_drive_pin(t, i, 0);
		if (ret)
			goto put_pinctrl;
	}
	ret = imx600_power_up(p, t);
	dev_info(dev, "IMX600 power-up ret=%d rails=%#lx clock_gates=%#x/%#x\n",
		 ret, t->rails_enabled,
		 (u32)(readl(p->pericrg + 0x3c) & IMX600_RX_GATES),
		 (u32)(readl(p->pericrg + 0x5c) & IMX600_MCLK_GATES));
	if (!ret && sensor_action)
		ret = sensor_action(p, data);
	restore = imx600_power_down(p, t);
	dev_info(dev, "IMX600 power-down restore=%d\n", restore);
	if (restore)
		p->isp_clock_faulted = true;
	ret = ret ?: restore;
put_pinctrl:
	pinctrl_put(pinctrl);
	return ret;
}

static int imx600_sensor_pulse(struct lya_dss_power *p,
			      int (*sensor_action)(struct lya_dss_power *p, void *data), void *data)
{
	struct device *dev = p->dev;
	struct imx600_trial trial = {};
	unsigned int i, acquired = 0;
	int id, ret;

	if (!p->native_clocks || !p->state.dss.held || p->state.faulted || p->isp_clock_faulted) {
		ret = -EAGAIN;
		goto out;
	}
	id = of_hwspin_lock_get_id(dev->of_node, 1);
	if (id != 1) {
		ret = id < 0 ? id : -EINVAL;
		goto out;
	}
	trial.gpio0_lock = hwspin_lock_request_specific(id);
	if (!trial.gpio0_lock) {
		ret = -EBUSY;
		goto out;
	}
	for (i = 0; i < ARRAY_SIZE(trial.gpio); i++) {
		trial.gpio[i] = gpiod_get(dev, imx600_pin_names[i], GPIOD_ASIS);
		if (IS_ERR(trial.gpio[i])) {
			ret = PTR_ERR(trial.gpio[i]);
			goto put_gpio;
		}
		acquired++;
		if (gpiod_cansleep(trial.gpio[i])) {
			ret = -EINVAL;
			goto put_gpio;
		}
	}
	for (i = 0; i < CAMERA_TELE_DVDD; i++)
		trial.supplies[i].supply = imx600_rails[i].name;
	ret = regulator_bulk_get(dev, CAMERA_TELE_DVDD, trial.supplies);
	if (!ret) {
		ret = imx600_sequence(p, &trial, sensor_action, data);
		regulator_bulk_free(CAMERA_TELE_DVDD, trial.supplies);
	}
put_gpio:
	while (acquired)
		gpiod_put(trial.gpio[--acquired]);
	hwspin_lock_free(trial.gpio0_lock);
out:
	dev_info(dev, "IMX600 power pulse ret=%d restore_failed=%u\n", ret, p->isp_clock_faulted);
	return ret;
}

#ifdef LYA_HISP200_BOOT_TRIAL
static int imx576_power_up(struct lya_dss_power *p, struct imx600_trial *t)
{
	int ret;

	ret = imx600_start_phy(p, t, IMX576_RX_GATE);
	if (!ret)
		ret = imx600_enable_rail(t, CAMERA_LDO1);
	if (!ret)
		ret = imx600_enable_rail(t, CAMERA_BUCK1);
	if (!ret)
		ret = imx600_enable_rail(t, CAMERA_IOVDD);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	t->mclk_attempted = true;
	ret = imx600_switch_mclk(p, IMX576_MCLK_GATE, true);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	ret = imx600_drive_pin(t, IMX600_RESET, 1);
	if (!ret)
		usleep_range(1000, 1500);
	return ret;
}

static int imx576_sensor_pulse(struct lya_dss_power *p,
			      int (*sensor_action)(struct lya_dss_power *, void *), void *data)
{
	static const unsigned int rails[] = { CAMERA_IOVDD, CAMERA_BUCK1, CAMERA_LDO1 };
	struct device *dev = p->dev;
	struct imx600_trial trial = {};
	struct pinctrl *pins;
	unsigned int i;
	int ret, restore, result, mclk_off = 0;

	if (!p->native_clocks || !p->state.dss.held || p->state.faulted || p->isp_clock_faulted)
		return -EAGAIN;
	trial.gpio[IMX600_RESET] = gpiod_get(dev, "camera-front-reset", GPIOD_ASIS);
	if (IS_ERR(trial.gpio[IMX600_RESET]))
		return PTR_ERR(trial.gpio[IMX600_RESET]);
	pins = pinctrl_get_select(dev, "camera-front");
	if (IS_ERR(pins)) {
		ret = PTR_ERR(pins);
		goto put_gpio;
	}
	for (i = 0; i < CAMERA_TELE_DVDD; i++)
		trial.supplies[i].supply = imx600_rails[i].name;
	ret = regulator_bulk_get(dev, CAMERA_TELE_DVDD, trial.supplies);
	if (ret)
		goto put_pins;
	ret = imx600_prepare_rails(&trial, BIT(CAMERA_IOVDD) | BIT(CAMERA_BUCK1) | BIT(CAMERA_LDO1));
	if (ret)
		goto put_supplies;
	ret = imx600_drive_pin(&trial, IMX600_RESET, 0);
	if (ret)
		goto put_supplies;
	ret = imx576_power_up(p, &trial);
	dev_info(dev, "IMX576 power-up ret=%d rails=%#lx\n", ret, trial.rails_enabled);
	if (!ret)
		ret = sensor_action(p, data);
	restore = imx600_drive_pin(&trial, IMX600_RESET, 0);
	usleep_range(1000, 1500);
	if (trial.mclk_attempted)
		mclk_off = imx600_switch_mclk(p, IMX576_MCLK_GATE, false);
	restore = restore ?: mclk_off;
	for (i = 0; i < ARRAY_SIZE(rails); i++) {
		result = imx600_disable_rail(&trial, rails[i]);
		restore = restore ?: result;
	}
	result = imx600_stop_phy(p, &trial, !mclk_off);
	restore = restore ?: result;
	dev_info(dev, "IMX576 power-down restore=%d\n", restore);
	if (restore)
		p->isp_clock_faulted = true;
	ret = ret ?: restore;
put_supplies:
	regulator_bulk_free(CAMERA_TELE_DVDD, trial.supplies);
put_pins:
	pinctrl_put(pins);
put_gpio:
	gpiod_put(trial.gpio[IMX600_RESET]);
	return ret;
}

static int ov08a10_power_up(struct lya_dss_power *p, struct imx600_trial *t)
{
	int ret = imx600_start_phy(p, t, OV08A10_RX_GATE);

	if (ret)
		return ret;
	usleep_range(1000, 1500);
	ret = imx600_enable_rail(t, CAMERA_TELE_DVDD);
	if (!ret)
		ret = imx600_enable_rail(t, CAMERA_IOVDD);
	if (!ret)
		ret = imx600_drive_pin(t, IMX600_VCM, 1);
	if (!ret)
		ret = imx600_enable_rail(t, CAMERA_LDO2);
	if (!ret)
		ret = imx600_enable_rail(t, CAMERA_LDO4);
	if (ret)
		return ret;
	t->mclk_attempted = true;
	ret = imx600_switch_mclk(p, OV08A10_MCLK_GATE, true);
	if (ret)
		return ret;
	usleep_range(1000, 1500);
	ret = imx600_drive_pin(t, IMX600_RESET, 1);
	if (!ret)
		usleep_range(1000, 1500);
	return ret;
}

static int ov08a10_sensor_pulse(struct lya_dss_power *p,
			      int (*sensor_action)(struct lya_dss_power *, void *), void *data)
{
	static const unsigned int rails[] = {
		CAMERA_TELE_DVDD, CAMERA_IOVDD, CAMERA_LDO2, CAMERA_LDO4,
	};
	struct device *dev = p->dev;
	struct imx600_trial trial = {};
	struct pinctrl *pins;
	unsigned long required = 0;
	unsigned int i, acquired = 0;
	int ret, restore, result, mclk_off = 0;

	if (!p->native_clocks || !p->state.dss.held || p->state.faulted || p->isp_clock_faulted)
		return -EAGAIN;
	trial.gpio[IMX600_RESET] = gpiod_get(dev, "camera-tele-reset", GPIOD_ASIS);
	if (IS_ERR(trial.gpio[IMX600_RESET]))
		return PTR_ERR(trial.gpio[IMX600_RESET]);
	trial.gpio[IMX600_VCM] = gpiod_get(dev, "camera-vcm", GPIOD_ASIS);
	if (IS_ERR(trial.gpio[IMX600_VCM])) {
		ret = PTR_ERR(trial.gpio[IMX600_VCM]);
		goto put_reset;
	}
	pins = pinctrl_get_select(dev, "camera-tele");
	if (IS_ERR(pins)) {
		ret = PTR_ERR(pins);
		goto put_vcm;
	}
	for (i = 0; i < ARRAY_SIZE(rails); i++) {
		unsigned int rail = rails[i];
		struct regulator *consumer = regulator_get(dev, imx600_rails[rail].name);

		if (IS_ERR(consumer)) {
			ret = PTR_ERR(consumer);
			goto put_supplies;
		}
		trial.supplies[rail].consumer = consumer;
		acquired++;
		required |= BIT(rail);
	}
	ret = imx600_prepare_rails(&trial, required);
	if (ret)
		goto put_supplies;
	ret = imx600_drive_pin(&trial, IMX600_RESET, 0);
	if (ret)
		goto put_supplies;
	ret = ov08a10_power_up(p, &trial);
	dev_info(dev, "OV08A10 power-up ret=%d rails=%#lx\n", ret, trial.rails_enabled);
	if (!ret)
		ret = sensor_action(p, data);
	restore = imx600_drive_pin(&trial, IMX600_RESET, 0);
	usleep_range(1000, 1500);
	if (trial.mclk_attempted)
		mclk_off = imx600_switch_mclk(p, OV08A10_MCLK_GATE, false);
	restore = restore ?: mclk_off;
	for (i = ARRAY_SIZE(rails); i-- > 0; ) {
		result = imx600_disable_rail(&trial, rails[i]);
		restore = restore ?: result;
		if (rails[i] == CAMERA_LDO2) {
			result = imx600_drive_pin(&trial, IMX600_VCM, 0);
			restore = restore ?: result;
		}
	}
	result = imx600_stop_phy(p, &trial, !mclk_off);
	restore = restore ?: result;
	dev_info(dev, "OV08A10 power-down restore=%d\n", restore);
	if (restore)
		p->isp_clock_faulted = true;
	ret = ret ?: restore;
put_supplies:
	while (acquired)
		regulator_put(trial.supplies[rails[--acquired]].consumer);
	pinctrl_put(pins);
put_vcm:
	gpiod_put(trial.gpio[IMX600_VCM]);
put_reset:
	gpiod_put(trial.gpio[IMX600_RESET]);
	return ret;
}

#endif

static ssize_t imx600_power_pulse_store(struct device *dev, struct device_attribute *attr,
				       const char *buf, size_t count)
{
	struct lya_dss_power *p = dev_get_drvdata(dev);
	int ret;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	if (!sysfs_streq(buf, "1"))
		return -EINVAL;
	mutex_lock(&p->mutex);
	ret = imx600_sensor_pulse(p, NULL, NULL);
	mutex_unlock(&p->mutex);
	return ret ?: count;
}
static DEVICE_ATTR_WO(imx600_power_pulse);
