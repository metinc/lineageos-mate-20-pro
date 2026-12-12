// SPDX-License-Identifier: GPL-2.0-only
/* LYA always-on HiIPCV230 channels for the installed sensor-hub firmware. */
#include <linux/bitops.h>
#include <linux/clk.h>
#include <linux/delay.h>
#include <linux/interrupt.h>
#include <linux/io.h>
#include <linux/log2.h>
#include <linux/lya-iomcu-mailbox.h>
#include <linux/mailbox_controller.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeirq.h>
#include <linux/pm_wakeup.h>
#include <linux/property.h>
#include <linux/slab.h>

#define IOMCU_MBOX_TX			0
#define IOMCU_MBOX_RX			1
#define IOMCU_MBOX_STRIDE		0x40
#define IOMCU_MBOX_SOURCE		0x00
#define IOMCU_MBOX_DESTINATION		0x04
#define IOMCU_MBOX_DEST_STATUS		0x0c
#define IOMCU_MBOX_MODE			0x10
#define IOMCU_MBOX_IRQ_MASK		0x14
#define IOMCU_MBOX_IRQ_CLEAR		0x18
#define IOMCU_MBOX_SEND			0x1c
#define IOMCU_MBOX_DATA			0x20
#define IOMCU_MBOX_UNLOCK		0xa00
#define IOMCU_MBOX_KEY			0x1acce551

#define IOMCU_MBOX_AUTO_ACK		BIT(0)
#define IOMCU_MBOX_IDLE			BIT(4)
#define IOMCU_MBOX_DEST_PENDING		BIT(6)
#define IOMCU_MBOX_ACK			BIT(7)
#define IOMCU_MBOX_AP			BIT(1)
#define IOMCU_MBOX_HUB			BIT(0)

struct lya_iomcu_mbox {
	void __iomem *base;
	struct mbox_controller controller;
	struct mbox_chan channels[2];
	int rx_irq;
};

static struct lya_iomcu_mbox *lya_iomcu_mbox_owner(struct mbox_chan *chan)
{
	return container_of(chan->mbox, struct lya_iomcu_mbox, controller);
}

static bool lya_iomcu_mbox_tx_done(struct mbox_chan *chan)
{
	struct lya_iomcu_mbox *mbox = lya_iomcu_mbox_owner(chan);
	void __iomem *tx = mbox->base;
	u32 mode = readl(tx + IOMCU_MBOX_MODE);

	if (mode & IOMCU_MBOX_IDLE)
		return true;
	if (!(mode & IOMCU_MBOX_ACK) ||
	    readl(tx + IOMCU_MBOX_SOURCE) != IOMCU_MBOX_AP)
		return false;

	writel(IOMCU_MBOX_AP, tx + IOMCU_MBOX_IRQ_CLEAR);
	writel(~0U, tx + IOMCU_MBOX_IRQ_MASK);
	writel(IOMCU_MBOX_AP, tx + IOMCU_MBOX_SOURCE);
	return readl(tx + IOMCU_MBOX_MODE) & IOMCU_MBOX_IDLE;
}

static int lya_iomcu_mbox_send(struct mbox_chan *chan, void *message)
{
	struct lya_iomcu_mbox *mbox = lya_iomcu_mbox_owner(chan);
	void __iomem *tx = mbox->base;
	const struct lya_iomcu_tx_frame *frame = message;
	unsigned int attempt, i;

	if (chan != &mbox->channels[IOMCU_MBOX_TX])
		return -EOPNOTSUPP;
	if (!lya_iomcu_mbox_tx_done(chan))
		return -EBUSY;
	for (attempt = 0; attempt < 3; attempt++) {
		writel(IOMCU_MBOX_KEY, tx + IOMCU_MBOX_UNLOCK);
		if (!readl(tx + IOMCU_MBOX_UNLOCK))
			break;
		udelay(10);
	}
	if (attempt == 3)
		return -EIO;
	if (!(readl(tx + IOMCU_MBOX_MODE) & IOMCU_MBOX_IDLE))
		return -EBUSY;

	writel(IOMCU_MBOX_AP, tx + IOMCU_MBOX_SOURCE);
	if (readl(tx + IOMCU_MBOX_SOURCE) != IOMCU_MBOX_AP)
		return -EBUSY;
	/* Poll for completion with the AP interrupt masked in either mode. */
	writel((u32)~IOMCU_MBOX_HUB, tx + IOMCU_MBOX_IRQ_MASK);
	writel(IOMCU_MBOX_HUB, tx + IOMCU_MBOX_DESTINATION);
	writel(frame->auto_ack ? IOMCU_MBOX_AUTO_ACK : 0, tx + IOMCU_MBOX_MODE);
	for (i = 0; i < LYA_IOMCU_MBOX_WORDS; i++)
		writel(frame->words[i], tx + IOMCU_MBOX_DATA + i * sizeof(u32));
	writel(IOMCU_MBOX_AP, tx + IOMCU_MBOX_SEND);
	return 0;
}

static irqreturn_t lya_iomcu_mbox_receive(int irq, void *data)
{
	struct mbox_chan *chan = data;
	struct lya_iomcu_mbox *mbox = lya_iomcu_mbox_owner(chan);
	void __iomem *rx = mbox->base + IOMCU_MBOX_STRIDE;
	u32 mode = readl(rx + IOMCU_MBOX_MODE);
	u32 words[LYA_IOMCU_MBOX_WORDS];
	bool from_hub;
	unsigned int i;

	if (!(mode & IOMCU_MBOX_DEST_PENDING) ||
	    readl(rx + IOMCU_MBOX_DEST_STATUS) != IOMCU_MBOX_AP)
		return IRQ_NONE;
	from_hub = readl(rx + IOMCU_MBOX_SOURCE) == IOMCU_MBOX_HUB;
	if (from_hub) {
		for (i = 0; i < LYA_IOMCU_MBOX_WORDS; i++)
			words[i] = readl(rx + IOMCU_MBOX_DATA + i * sizeof(u32));
	}
	for (i = 0; i < LYA_IOMCU_MBOX_WORDS; i++)
		writel(0, rx + IOMCU_MBOX_DATA + i * sizeof(u32));
	writel(IOMCU_MBOX_AP, rx + IOMCU_MBOX_IRQ_CLEAR);
	if (!(mode & IOMCU_MBOX_AUTO_ACK))
		writel(IOMCU_MBOX_AP, rx + IOMCU_MBOX_SEND);
	/* A woken reader can immediately request another firmware operation. */
	readl(rx + IOMCU_MBOX_MODE);
	if (from_hub)
		mbox_chan_received_data(chan, words);
	return IRQ_HANDLED;
}

static int lya_iomcu_mbox_startup(struct mbox_chan *chan)
{
	struct lya_iomcu_mbox *mbox = lya_iomcu_mbox_owner(chan);

	if (chan != &mbox->channels[IOMCU_MBOX_RX])
		return 0;

	return request_irq(mbox->rx_irq, lya_iomcu_mbox_receive, 0,
			   "lya-iomcu-mailbox", chan);
}

static void lya_iomcu_mbox_shutdown(struct mbox_chan *chan)
{
	struct lya_iomcu_mbox *mbox = lya_iomcu_mbox_owner(chan);

	if (chan == &mbox->channels[IOMCU_MBOX_RX])
		free_irq(mbox->rx_irq, chan);
}

static const struct mbox_chan_ops lya_iomcu_mbox_ops = {
	.send_data = lya_iomcu_mbox_send,
	.startup = lya_iomcu_mbox_startup,
	.shutdown = lya_iomcu_mbox_shutdown,
	.last_tx_done = lya_iomcu_mbox_tx_done,
};

int lya_iomcu_mailbox_set_wake(struct mbox_chan *chan, bool enabled)
{
	struct device *dev = lya_iomcu_mbox_owner(chan)->controller.dev;

	if (device_may_wakeup(dev) == enabled)
		return 0;
	return device_set_wakeup_enable(dev, enabled);
}

static int lya_iomcu_mbox_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct lya_iomcu_mbox *mbox;
	struct clk *pclk;
	u32 tx_mode, rx_mode;
	int ret;

	mbox = devm_kzalloc(dev, sizeof(*mbox), GFP_KERNEL);
	if (!mbox)
		return -ENOMEM;
	mbox->base = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(mbox->base))
		return PTR_ERR(mbox->base);
	mbox->rx_irq = platform_get_irq(pdev, 0);
	if (mbox->rx_irq < 0)
		return mbox->rx_irq;
	pclk = devm_clk_get_enabled(dev, "apb_pclk");
	if (IS_ERR(pclk))
		return dev_err_probe(dev, PTR_ERR(pclk), "failed to enable APB clock\n");

	tx_mode = readl(mbox->base + IOMCU_MBOX_MODE);
	rx_mode = readl(mbox->base + IOMCU_MBOX_STRIDE + IOMCU_MBOX_MODE);
	if (!is_power_of_2(tx_mode & GENMASK(7, 4)) ||
	    !is_power_of_2(rx_mode & GENMASK(7, 4)))
		return dev_err_probe(dev, -EIO, "invalid mailbox modes TX=%#x RX=%#x\n",
				     tx_mode, rx_mode);

	mbox->controller.dev = dev;
	mbox->controller.ops = &lya_iomcu_mbox_ops;
	mbox->controller.chans = mbox->channels;
	mbox->controller.num_chans = ARRAY_SIZE(mbox->channels);
	mbox->controller.txdone_poll = true;
	mbox->controller.txpoll_period = 1;
	ret = devm_mbox_controller_register(dev, &mbox->controller);
	if (ret)
		return dev_err_probe(dev, ret, "failed to register mailboxes\n");
	if (device_property_read_bool(dev, "wakeup-source")) {
		ret = devm_device_init_wakeup(dev);
		if (ret)
			return ret;
		ret = devm_pm_set_wake_irq(dev, mbox->rx_irq);
		if (ret)
			return dev_err_probe(dev, ret, "failed to arm mailbox wake IRQ\n");
		device_wakeup_disable(dev);
	}
	dev_info(dev, "sensor hub mailbox ready, TX mode %#x, RX mode %#x, receive IRQ %d\n",
		 tx_mode, rx_mode, mbox->rx_irq);
	return 0;
}

static const struct of_device_id lya_iomcu_mbox_of_match[] = {
	{ .compatible = "hisilicon,lya-iomcu-mailbox" },
	{ }
};

static struct platform_driver lya_iomcu_mbox_driver = {
	.probe = lya_iomcu_mbox_probe,
	.driver = {
		.name = "lya-iomcu-mailbox",
		.of_match_table = lya_iomcu_mbox_of_match,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_iomcu_mbox_driver);
