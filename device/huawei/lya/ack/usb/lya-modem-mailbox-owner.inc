// SPDX-License-Identifier: GPL-2.0-only
struct lya_modem_mailbox {
	unsigned int index;
	u32 destination;
	u32 header;
	unsigned int timeout_us;
};

static const struct lya_modem_mailbox lya_modem_routes[] = {
	[LYA_MODEM_MAILBOX_LPM3] = { 16, BIT(3), 0x00090300, 300000 },
	[LYA_MODEM_MAILBOX_HIFI] = { 29, BIT(4), 0x00002000, 5000000 },
};

enum {
	MBOX_SOURCE = 0x00,
	MBOX_DESTINATION = 0x04,
	MBOX_DEST_STATUS = 0x0c,
	MBOX_MODE = 0x10,
	MBOX_IRQ_MASK = 0x14,
	MBOX_IRQ_CLEAR = 0x18,
	MBOX_SEND = 0x1c,
	MBOX_DATA = 0x20,
	MBOX_STRIDE = 0x40,
	MBOX_WORDS = 8,
};

#define MBOX_AUTO_ACK BIT(0)
#define MBOX_DEST_PENDING BIT(6)

static int lya_mailbox_release(void __iomem *channel)
{
	unsigned int i;

	if (readl(channel + MBOX_SOURCE) != LYA_UV_AP ||
	    !(readl(channel + MBOX_MODE) & LYA_UV_ACK))
		return -EIO;
	for (i = 0; i < MBOX_WORDS; i++)
		writel(0, channel + MBOX_DATA + sizeof(u32) * i);
	writel(LYA_UV_AP, channel + MBOX_IRQ_CLEAR);
	writel(~0U, channel + MBOX_IRQ_MASK);
	writel(LYA_UV_AP, channel + MBOX_SOURCE);
	return (readl(channel + MBOX_MODE) & LYA_UV_IDLE) ? 0 : -EIO;
}

static int lya_mailbox_claim(void __iomem *ipc, void __iomem *channel)
{
	unsigned int attempt;
	u32 mode = readl(channel + MBOX_MODE);
	int ret;

	if (!(mode & LYA_UV_IDLE)) {
		if (readl(channel + MBOX_SOURCE) != LYA_UV_AP || !(mode & LYA_UV_ACK))
			return -EBUSY;
		ret = lya_mailbox_release(channel);
		if (ret)
			return ret;
	}
	for (attempt = 0; attempt < 3; attempt++) {
		writel(LYA_UV_IPC_KEY, ipc + LYA_UV_IPC_LOCK);
		if (!readl(ipc + LYA_UV_IPC_LOCK))
			break;
		udelay(10);
	}
	if (attempt == 3)
		return -EIO;
	if (!(readl(channel + MBOX_MODE) & LYA_UV_IDLE))
		return -EBUSY;
	writel(LYA_UV_AP, channel + MBOX_SOURCE);
	return readl(channel + MBOX_SOURCE) == LYA_UV_AP ? 0 : -EBUSY;
}

static int lya_modem_mailbox_send(void __iomem *ipc, const struct lya_modem_mailbox *route,
				 u32 request, u32 *reply)
{
	void __iomem *channel = ipc + MBOX_STRIDE * route->index;
	u32 value, response;
	int ret;

	ret = lya_mailbox_claim(ipc, channel);
	if (ret)
		return ret;

	/* Manual ACK, with the AP interrupt masked while polling MODE. */
	writel(~route->destination, channel + MBOX_IRQ_MASK);
	writel(route->destination, channel + MBOX_DESTINATION);
	writel(0, channel + MBOX_MODE);
	writel(route->header, channel + MBOX_DATA);
	writel(request, channel + MBOX_DATA + sizeof(u32));
	writel(LYA_UV_AP, channel + MBOX_SEND);
	ret = readl_poll_timeout(channel + MBOX_MODE, value, value & (LYA_UV_ACK | LYA_UV_IDLE),
				 100, route->timeout_us);
	if (ret)
		return ret; /* The receiver may still own the pending request. */
	if (!(value & LYA_UV_ACK) || readl(channel + MBOX_SOURCE) != LYA_UV_AP)
		return -EIO;
	response = readl(channel + MBOX_DATA + sizeof(u32));
	ret = lya_mailbox_release(channel);
	if (!ret)
		*reply = response;
	return ret;
}

static struct platform_device *lya_modem_mailbox_owner(void)
{
	struct device_node *node __free(device_node) =
		of_find_compatible_node(NULL, NULL, "hisilicon,kirin980-usb-voltage");

	if (!node || !of_property_read_bool(node, "huawei,enable-modem-reset-mailboxes"))
		return NULL;
	return of_find_device_by_node(node);
}

bool lya_modem_mailbox_ready(void)
{
	struct platform_device *pdev = lya_modem_mailbox_owner();
	bool ready;

	if (!pdev)
		return false;
	device_lock(&pdev->dev);
	ready = device_is_bound(&pdev->dev) && platform_get_drvdata(pdev);
	device_unlock(&pdev->dev);
	put_device(&pdev->dev);
	return ready;
}
EXPORT_SYMBOL_GPL(lya_modem_mailbox_ready);

int lya_modem_mailbox_xfer(enum lya_modem_mailbox_route route, u32 request, u32 *reply)
{
	struct platform_device *pdev;
	struct lya_usb_voltage *v;
	int ret = -ENODEV;

	if ((unsigned int)route >= ARRAY_SIZE(lya_modem_routes) || !reply)
		return -EINVAL;
	pdev = lya_modem_mailbox_owner();
	if (!pdev)
		return -ENODEV;
	device_lock(&pdev->dev);
	v = device_is_bound(&pdev->dev) ? platform_get_drvdata(pdev) : NULL;
	/* The device lock serializes reset. AVS uses channel 13 and its own mutex. */
	if (v)
		ret = lya_modem_mailbox_send(v->ipc, &lya_modem_routes[route], request, reply);
	device_unlock(&pdev->dev);
	put_device(&pdev->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_modem_mailbox_xfer);

int lya_hisp200_mailbox_receive(struct lya_usb_voltage *v, u32 *message)
{
	const u32 gic = BIT(1), isp = BIT(8);
	void __iomem *channel = v->ipc + 8 * MBOX_STRIDE;
	u32 mode = readl(channel + MBOX_MODE);
	unsigned int i;

	if (!(mode & MBOX_DEST_PENDING))
		return -EAGAIN;
	if (readl(channel + MBOX_SOURCE) != isp || readl(channel + MBOX_DEST_STATUS) != gic)
		return -EIO;
	*message = readl(channel + MBOX_DATA);
	for (i = 0; i < MBOX_WORDS; i++)
		writel(0, channel + MBOX_DATA + sizeof(u32) * i);
	writel(gic, channel + MBOX_IRQ_CLEAR);
	if (!(mode & MBOX_AUTO_ACK))
		writel(gic, channel + MBOX_SEND);
	return 0;
}
EXPORT_SYMBOL_GPL(lya_hisp200_mailbox_receive);

static int lya_mailbox_kick_tx(struct lya_usb_voltage *v, unsigned int index,
			       u32 destination, u32 word)
{
	void __iomem *channel = v->ipc + index * MBOX_STRIDE;
	u32 mode;
	unsigned int i;
	int ret;

	ret = lya_mailbox_claim(v->ipc, channel);
	if (ret)
		return ret;
	writel(~destination, channel + MBOX_IRQ_MASK);
	writel(destination, channel + MBOX_DESTINATION);
	writel(MBOX_AUTO_ACK, channel + MBOX_MODE);
	writel(word, channel + MBOX_DATA);
	for (i = 1; i < MBOX_WORDS; i++)
		writel(0, channel + MBOX_DATA + i * sizeof(u32));
	writel(LYA_UV_AP, channel + MBOX_SEND);
	ret = readl_poll_timeout(channel + MBOX_MODE, mode, mode & (LYA_UV_ACK | LYA_UV_IDLE),
				 100, 300000);
	if (ret || mode & LYA_UV_IDLE)
		return ret;
	return lya_mailbox_release(channel);
}

int lya_hisp200_mailbox_kick_tx(struct lya_usb_voltage *v)
{
	/* The stock ISP async notification uses queue ID 1. */
	return lya_mailbox_kick_tx(v, 23, BIT(8), 1);
}
EXPORT_SYMBOL_GPL(lya_hisp200_mailbox_kick_tx);

int lya_hifi_audio_mailbox_kick(void)
{
	struct platform_device *pdev = lya_modem_mailbox_owner();
	struct lya_usb_voltage *v;
	int ret = -ENODEV;

	if (!pdev)
		return -ENODEV;
	device_lock(&pdev->dev);
	v = device_is_bound(&pdev->dev) ? platform_get_drvdata(pdev) : NULL;
	if (v)
		/* Stock mailbox 18 carries the AP source and message IRQ, both 0. */
		ret = lya_mailbox_kick_tx(v, 18, BIT(4), 0);
	device_unlock(&pdev->dev);
	put_device(&pdev->dev);
	return ret;
}
EXPORT_SYMBOL_GPL(lya_hifi_audio_mailbox_kick);
