/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Opt-in policy for FunctionFS owners which close and republish descriptors on
 * disconnect. Disconnect the gadget child before its controller suspends. The
 * controller must not expose the old binding during resume: only a successful
 * fresh gadget_bind_driver() may reopen allow_connect.
 *
 * Device PM holds gadget->dev's lock; connect_lock serializes VBUS, pullup and
 * binding. No userspace work is awaited while tasks are frozen. Freezer-only
 * pm_test does not execute this callback. Default-off retains ordinary gadget
 * suspend semantics, including owners which keep their descriptors open.
 */
static void usb_udc_rebind_complete_locked(struct usb_udc *udc)
{
	if (udc->rebind_pending) {
		dev_info(&udc->dev, "suspend rebind complete\n");
		udc->rebind_pending = false;
	}
}

#ifdef CONFIG_PM_SLEEP
static int gadget_rebind_suspend(struct device *dev)
{
	struct usb_gadget *gadget = dev_to_usb_gadget(dev);
	struct usb_udc *udc = gadget->udc;
	int ret;

	ret = pm_generic_suspend(dev);
	if (ret)
		return ret;

	mutex_lock(&udc->connect_lock);
	/* Before configuration there may be no ENABLE/DISABLE event for the
	 * descriptor owner to consume, so retain ordinary reconnect semantics.
	 */
	if (!udc->rebind_after_suspend || !udc->started ||
	    !udc->allow_connect || !gadget->connected ||
	    gadget->state != USB_STATE_CONFIGURED)
		goto out;

	udc->allow_connect = false;
	ret = usb_gadget_disconnect_locked(gadget);
	if (ret) {
		int restore;

		udc->allow_connect = true;
		restore = usb_udc_connect_control_locked(udc);
		dev_err(&udc->dev, "suspend disconnect failed: %d, restore: %d\n",
			ret, restore);
	} else {
		udc->rebind_pending = true;
		dev_info(&udc->dev, "suspend disconnected; awaiting fresh binding\n");
	}
out:
	mutex_unlock(&udc->connect_lock);
	/* A failed suspend callback is not resumed by the device PM core. */
	if (ret)
		pm_generic_resume(dev);
	return ret;
}

static const struct dev_pm_ops gadget_rebind_pm_ops = {
	.suspend = gadget_rebind_suspend,
};
#endif

static ssize_t rebind_after_suspend_show(struct device *dev,
		struct device_attribute *attr, char *buf)
{
	struct usb_udc *udc = container_of(dev, struct usb_udc, dev);
	bool enabled;

	mutex_lock(&udc->connect_lock);
	enabled = udc->rebind_after_suspend;
	mutex_unlock(&udc->connect_lock);
	return sysfs_emit(buf, "%u\n", enabled);
}

static ssize_t rebind_after_suspend_store(struct device *dev,
		struct device_attribute *attr, const char *buf, size_t n)
{
	struct usb_udc *udc = container_of(dev, struct usb_udc, dev);
	bool enabled;
	int ret;

	ret = kstrtobool(buf, &enabled);
	if (ret)
		return ret;
	device_lock(&udc->gadget->dev);
	mutex_lock(&udc->connect_lock);
	/* Disabling policy cannot make an obsolete binding usable again. */
	if (udc->rebind_pending)
		ret = -EBUSY;
	else
		udc->rebind_after_suspend = enabled;
	mutex_unlock(&udc->connect_lock);
	device_unlock(&udc->gadget->dev);
	if (ret)
		return ret;
	return n;
}
static DEVICE_ATTR_RW(rebind_after_suspend);
