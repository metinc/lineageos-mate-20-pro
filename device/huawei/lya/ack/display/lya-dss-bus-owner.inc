/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by the existing shared PMCTRL owner, preserving its other clients. */
static unsigned int lya_dss_bus_read(void *context, unsigned int offset)
{
	struct lya_usb_voltage *v = context;

	return readl(v->pmctrl + offset);
}

static void lya_dss_bus_write(void *context, unsigned int offset, unsigned int value)
{
	struct lya_usb_voltage *v = context;

	writel(value, v->pmctrl + offset);
}

static void lya_dss_bus_delay(void *context)
{
	udelay(2);
}

int lya_ldi_bus_drain(struct lya_usb_voltage *v)
{
	struct lya_dss_bus_cycle cycle = {};
	const struct lya_dss_bus_io io = {
		.context = v, .read = lya_dss_bus_read,
		.write = lya_dss_bus_write, .delay = lya_dss_bus_delay,
	};
	int ret;

	mutex_lock(&v->mutex);
	if (!v->ldi_users || v->ldi_failed || v->dss_bus_failed) {
		ret = -EIO;
		goto out;
	}
	ret = lya_dss_bus_drain(&io, &cycle);
	if (ret) {
		v->dss_bus_failed = true;
		dev_err(v->dev, "DSS bus drain failed %d idle=%08x/%08x/%08x active=%08x/%08x/%08x\n",
			ret, cycle.idle.request, cycle.idle.ack, cycle.idle.status,
			cycle.active.request, cycle.active.ack, cycle.active.status);
	} else if (v->dss_bus_drains++ < 8) {
		dev_info(v->dev, "DSS bus drained idle=%08x/%08x/%08x active=%08x/%08x/%08x\n",
			 cycle.idle.request, cycle.idle.ack, cycle.idle.status,
			 cycle.active.request, cycle.active.ack, cycle.active.status);
	}
out:
	mutex_unlock(&v->mutex);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_ldi_bus_drain);

