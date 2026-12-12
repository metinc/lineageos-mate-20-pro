/* SPDX-License-Identifier: GPL-2.0-only */

#define IMX600_RX_GATES		(BIT(20) | BIT(22))
#define IMX600_MCLK_GATES	(BIT(16) | BIT(18))
#define IMX576_RX_GATE		BIT(21)
#define IMX576_MCLK_GATE	BIT(17)
#define OV08A10_RX_GATE		BIT(17)
#define OV08A10_MCLK_GATE	BIT(18)
#define CAMERA_MCLK1_FIELD	6

static const struct {
	u16 offset;
	u16 mask;
	u16 enabled;
} imx600_clock_fields[] = {
	{ 0x0d4, BIT(9), BIT(9) },	/* A53HPM mux to PPLL2 */
	{ 0x0f4, BIT(7), BIT(7) },	/* A53HPM AND gate, followed by fixed /4 */
	{ 0x0f0, BIT(12), BIT(12) },	/* RX PHY AND gate, followed by fixed /6 */
	{ 0x0c4, BIT(8), 0 },		/* RX PHY mux to 80 MHz */
	{ 0x108, BIT(3), 0 },		/* MCLK0 mux to 19.2 MHz */
	{ 0x10c, BIT(10), 0 },		/* MCLK2 mux to 19.2 MHz */
	{ 0x10c, BIT(13), 0 },		/* MCLK1 mux to 19.2 MHz */
};

static bool imx600_clock_field_write(void __iomem *crg, unsigned int index, u16 value)
{
	u16 mask = imx600_clock_fields[index].mask;
	void __iomem *reg = crg + imx600_clock_fields[index].offset;

	writel((u32)mask << 16 | value, reg);
	return (readl(reg) & mask) == value;
}

struct imx600_clock_state {
	u16 fields[ARRAY_SIZE(imx600_clock_fields)];
	unsigned int count;
	bool configured;
};

static int imx600_configure_clocks(struct lya_dss_power *p, struct imx600_clock_state *state,
				  bool front)
{
	void __iomem *crg = p->pericrg;
	unsigned int i;

	/* Other sensors may use the shared PHY and divided MCLK parents. */
	if (hisp200_wait_gates(crg + 0x38, IMX600_RX_GATES | OV08A10_RX_GATE | IMX576_RX_GATE, false) ||
	    hisp200_wait_gates(crg + 0x48, BIT(2), false) ||
	    hisp200_wait_gates(crg + 0x58, GENMASK(18, 16), false))
		return -EBUSY;

	state->count = front ? ARRAY_SIZE(state->fields) : CAMERA_MCLK1_FIELD;
	for (i = 0; i < state->count; i++)
		state->fields[i] = readl(crg + imx600_clock_fields[i].offset) &
				   imx600_clock_fields[i].mask;

	/* Keep the common mux stable if the inherited A53HPM path is live. */
	if (state->fields[1] && !state->fields[0])
		return -EBUSY;

	state->configured = true;
	for (i = 0; i < state->count; i++)
		if (!imx600_clock_field_write(crg, i, imx600_clock_fields[i].enabled))
			return -EIO;
	return 0;
}

static int imx600_gate_clock(struct lya_dss_power *p, u32 offset, u32 bits, bool on)
{
	void __iomem *gate = p->pericrg + offset;

	writel(bits, gate + (on ? 0 : 4));
	return hisp200_wait_gates(gate + 8, bits, on);
}

static int imx600_restore_clock_fields(struct lya_dss_power *p, struct imx600_clock_state *state)
{
	unsigned int i;
	int ret = 0;

	for (i = state->count; i-- > 0; )
		if (!imx600_clock_field_write(p->pericrg, i, state->fields[i]))
			ret = -EIO;
	return ret;
}

static int imx600_clock_pulse_locked(struct lya_dss_power *p, bool *restore_failed)
{
	struct imx600_clock_state state = {};
	int ret, mclk_restore, rx_restore;

	ret = imx600_configure_clocks(p, &state, false);
	if (ret)
		goto restore;
	ret = imx600_gate_clock(p, 0x30, IMX600_RX_GATES, true);
	if (!ret)
		ret = imx600_gate_clock(p, 0x50, IMX600_MCLK_GATES, true);
	if (!ret) {
		udelay(100);
		dev_info(p->dev, "IMX600 gates enabled rx=%#x mclk=%#x\n",
			 (u32)(readl(p->pericrg + 0x3c) & IMX600_RX_GATES),
			 (u32)(readl(p->pericrg + 0x5c) & IMX600_MCLK_GATES));
	}
	mclk_restore = imx600_gate_clock(p, 0x50, IMX600_MCLK_GATES, false);
	rx_restore = imx600_gate_clock(p, 0x30, IMX600_RX_GATES, false);
	*restore_failed = mclk_restore || rx_restore;
restore:
	if (state.configured && !*restore_failed && imx600_restore_clock_fields(p, &state))
		*restore_failed = true;
	return ret ?: (*restore_failed ? -EIO : 0);
}

static ssize_t imx600_clock_pulse_store(struct device *dev, struct device_attribute *attr,
				       const char *buf, size_t count)
{
	struct lya_dss_power *p = dev_get_drvdata(dev);
	bool restore_failed = false;
	int ret;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	if (!sysfs_streq(buf, "1"))
		return -EINVAL;

	mutex_lock(&p->mutex);
	if (!p->native_clocks || !p->state.dss.held || p->state.faulted || p->isp_clock_faulted) {
		ret = -EAGAIN;
		goto out;
	}

	ret = clk_prepare_enable(p->ppll2);
	if (ret)
		goto out;
	ret = lya_ldi_ppll2_health(p->ppll2);
	if (!ret && clk_get_rate(p->ppll2) != 1920000000)
		ret = -ERANGE;
	if (!ret)
		ret = hwspin_lock_timeout(p->lock, 20);
	if (!ret) {
		ret = imx600_clock_pulse_locked(p, &restore_failed);
		hwspin_unlock(p->lock);
	}
	if (!restore_failed)
		clk_disable_unprepare(p->ppll2);
	else
		p->isp_clock_faulted = true;
out:
	dev_info(dev, "IMX600 sensor clocks ret=%d restore_failed=%u\n", ret, restore_failed);
	mutex_unlock(&p->mutex);
	return ret ?: count;
}
static DEVICE_ATTR_WO(imx600_clock_pulse);
