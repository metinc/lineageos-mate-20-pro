/* SPDX-License-Identifier: GPL-2.0-only */
/* Kirin 980 AP to HiFi control mailbox, using the installed EMUI ABI. */

#define HIFI_DATA_BASE			0x2e980000
#define HIFI_DATA_SIZE			0x580000
#define HIFI_FLAG_OFFSET		0x3c5000
#define HIFI_LOAD_RESULT		0x14
#define HIFI_POWER_STATUS		0x20
#define HIFI_POWER_OFF			0x55ff55ff
#define HIFI_MAILBOX_OFFSET		0x412c00
#define HIFI_MAILBOX_HEAD_SIZE		40
#define HIFI_MAILBOX_HEAD_COUNT		30
#define HIFI_TX_HEAD			(2 * HIFI_MAILBOX_HEAD_SIZE)
#define HIFI_RX_HEAD			(3 * HIFI_MAILBOX_HEAD_SIZE)
#define HIFI_TX_QUEUE			(HIFI_MAILBOX_HEAD_COUNT * HIFI_MAILBOX_HEAD_SIZE)
#define HIFI_QUEUE_SIZE			0x1800
#define HIFI_RX_QUEUE			(HIFI_TX_QUEUE + HIFI_QUEUE_SIZE)
#define HIFI_QUEUE_DATA_SIZE		(HIFI_QUEUE_SIZE - 4 * sizeof(u32))
#define HIFI_PROTECT_FIRST		0x55aa55aa
#define HIFI_PROTECT_SECOND		0x5a5a5a5a
#define HIFI_MAGIC			0xa5a5a5a5
#define HIFI_MAILCODE_MISC		0x00040004
#define HIFI_SET_AUDIO_MODE		0xdd97
#define HIFI_VOICE_ROUTING		0xddc0
#define HIFI_VOICE_VOLUME		0xdd70

static struct {
	void __iomem *flags;
	void __iomem *mailbox;
	struct gpio_desc *receiver_reset;
	struct miscdevice misc;
	u32 sequence;
} hifi_voice;

struct hifi_audio_message {
	__le32 partition, write_slice, read_slice, sequence;
	__le32 priority, code, reserved[2], payload_size;
	__le32 payload[5];
};

static bool hifi_guards(void __iomem *addr)
{
	return readl(addr) == HIFI_PROTECT_FIRST &&
	       readl(addr + sizeof(u32)) == HIFI_PROTECT_SECOND;
}

static bool hifi_queue_ready(void __iomem *head, void __iomem *queue)
{
	return hifi_guards(head) &&
	       hifi_guards(head + HIFI_MAILBOX_HEAD_SIZE - 2 * sizeof(u32)) &&
	       hifi_guards(queue) &&
	       hifi_guards(queue + HIFI_QUEUE_SIZE - 2 * sizeof(u32));
}

static bool hifi_header_blank(void __iomem *head)
{
	u32 marker = readl(head);

	if (marker != 0 && marker != U32_MAX)
		return false;
	for (unsigned int i = 1; i < HIFI_MAILBOX_HEAD_SIZE / sizeof(u32); i++)
		if (readl(head + i * sizeof(u32)) != marker)
			return false;
	return true;
}

static void hifi_init_queue(void __iomem *head, void __iomem *queue)
{
	memset_io(queue, 0, HIFI_QUEUE_SIZE);
	memset_io(head, 0, HIFI_MAILBOX_HEAD_SIZE);
	writel(HIFI_PROTECT_FIRST, queue);
	writel(HIFI_PROTECT_SECOND, queue + sizeof(u32));
	writel(HIFI_PROTECT_FIRST, queue + HIFI_QUEUE_SIZE - 2 * sizeof(u32));
	writel(HIFI_PROTECT_SECOND, queue + HIFI_QUEUE_SIZE - sizeof(u32));
	writel(HIFI_PROTECT_FIRST, head + HIFI_MAILBOX_HEAD_SIZE - 2 * sizeof(u32));
	writel(HIFI_PROTECT_SECOND, head + HIFI_MAILBOX_HEAD_SIZE - sizeof(u32));
	writel(HIFI_PROTECT_SECOND, head + sizeof(u32));
	/* Firmware uses the head guards to detect that the queue is ready. */
	wmb();
	writel(HIFI_PROTECT_FIRST, head);
}

static int hifi_prepare_queues(void)
{
	void __iomem *base = hifi_voice.mailbox;
	bool tx_ready = hifi_queue_ready(base + HIFI_TX_HEAD, base + HIFI_TX_QUEUE);
	bool rx_ready = hifi_queue_ready(base + HIFI_RX_HEAD, base + HIFI_RX_QUEUE);

	if (readl(hifi_voice.flags + HIFI_LOAD_RESULT))
		return -ENODEV;
	if (tx_ready && rx_ready)
		return 0;
	if (readl(hifi_voice.flags + HIFI_POWER_STATUS) != HIFI_POWER_OFF ||
	    (!tx_ready && !hifi_header_blank(base + HIFI_TX_HEAD)) ||
	    (!rx_ready && !hifi_header_blank(base + HIFI_RX_HEAD)))
		return -EUCLEAN;
	if (!tx_ready)
		hifi_init_queue(base + HIFI_TX_HEAD, base + HIFI_TX_QUEUE);
	if (!rx_ready)
		hifi_init_queue(base + HIFI_RX_HEAD, base + HIFI_RX_QUEUE);
	return 0;
}

static int hifi_send_audio_command(u16 command, u16 selector, const u32 *args,
				  unsigned int count)
{
	void __iomem *head = hifi_voice.mailbox + HIFI_TX_HEAD;
	void __iomem *data = hifi_voice.mailbox + HIFI_TX_QUEUE + 2 * sizeof(u32);
	const u32 slice = readl(sp.sctrl + 0x534);
	unsigned int size = offsetof(struct hifi_audio_message, payload) +
			    (count + 3) * sizeof(u32);
	struct hifi_audio_message message = {
		.partition = cpu_to_le32(HIFI_MAGIC),
		.write_slice = cpu_to_le32(slice),
		.sequence = cpu_to_le32(hifi_voice.sequence),
		.code = cpu_to_le32(HIFI_MAILCODE_MISC),
		.payload_size = cpu_to_le32((count + 3) * sizeof(u32)),
		.payload[0] = cpu_to_le32(command | (u32)selector << 16),
	};
	u32 front, rear, offset, first;
	int ret;

	if (count > ARRAY_SIZE(message.payload) - 3)
		return -EINVAL;
	for (unsigned int i = 0; i < count; i++)
		message.payload[i + 1] = cpu_to_le32(args[i]);
	message.payload[count + 2] = cpu_to_le32(U32_MAX);
	ret = hifi_prepare_queues();
	if (ret)
		return ret;
	front = readl(head + 2 * sizeof(u32));
	rear = readl(head + 3 * sizeof(u32));
	if (front >= HIFI_QUEUE_DATA_SIZE / sizeof(u32) ||
	    rear >= HIFI_QUEUE_DATA_SIZE / sizeof(u32))
		return -EUCLEAN;
	/* Each control transaction waits for DSP consumption before reusing TX. */
	if (front != rear)
		return -EBUSY;

	offset = front * sizeof(u32);
	first = min_t(u32, size, HIFI_QUEUE_DATA_SIZE - offset);
	memcpy_toio(data + offset, &message, first);
	if (first < size)
		memcpy_toio(data, (const u8 *)&message + first, size - first);
	front = ((offset + size) % HIFI_QUEUE_DATA_SIZE) / sizeof(u32);
	writel(slice, head + 4 * sizeof(u32));
	wmb();
	writel(front, head + 2 * sizeof(u32));
	hifi_voice.sequence++;

	ret = lya_hifi_audio_mailbox_kick();
	if (ret)
		return ret;
	return readl_poll_timeout(head + 3 * sizeof(u32), rear, rear == front, 100, 300000);
}

static int hifi_set_audio_mode(u32 mode)
{
	return hifi_send_audio_command(HIFI_SET_AUDIO_MODE, 0, &mode, 1);
}

#include "lya-voice-route.inc"

static ssize_t hifi_voice_mailbox_show(struct device *dev, struct device_attribute *attr,
					char *buf)
{
	void __iomem *tx = hifi_voice.mailbox + HIFI_TX_HEAD;
	void __iomem *rx = hifi_voice.mailbox + HIFI_RX_HEAD;

	return sysfs_emit(buf, "load=%08x power=%08x tx=%08x %u/%u rx=%08x %u/%u call=%u mute=%u\n",
			  readl(hifi_voice.flags + HIFI_LOAD_RESULT),
			  readl(hifi_voice.flags + HIFI_POWER_STATUS),
			  readl(tx), readl(tx + 8), readl(tx + 12),
			  readl(rx), readl(rx + 8), readl(rx + 12),
			  READ_ONCE(sp.voice_active), READ_ONCE(voice_muted));
}

static ssize_t hifi_voice_mailbox_store(struct device *dev, struct device_attribute *attr,
					 const char *buf, size_t len)
{
	int ret;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	if (!sysfs_streq(buf, "normal"))
		return -EINVAL;

	mutex_lock(&audio_lock);
	if (sp.playing || sp.recording || sp.voice_active) {
		ret = -EBUSY;
	} else if (lya_modem_mailbox_ready()) {
		pm_stay_awake(dev);
		ret = hifi_set_audio_mode(0);
		pm_relax(dev);
	} else {
		ret = -ENODEV;
	}
	mutex_unlock(&audio_lock);
	if (ret)
		return ret;
	return len;
}
static DEVICE_ATTR_ADMIN_RW(hifi_voice_mailbox);

static struct attribute *hifi_voice_attrs[] = {
	&dev_attr_hifi_voice_mailbox.attr,
	NULL,
};

static const struct attribute_group hifi_voice_group = {
	.attrs = hifi_voice_attrs,
};

static int hifi_voice_probe(struct device *dev)
{
	struct device_node *node __free(device_node) =
		of_parse_phandle(dev->of_node, "memory-region", 0);
	struct reserved_mem *region;

	if (!node)
		return 0;
	region = of_reserved_mem_lookup(node);
	if (!region || region->base != HIFI_DATA_BASE || region->size != HIFI_DATA_SIZE ||
	    !of_property_read_bool(node, "no-map"))
		return -EINVAL;

	hifi_voice.flags = devm_ioremap_wc(dev, region->base + HIFI_FLAG_OFFSET, PAGE_SIZE);
	hifi_voice.mailbox = devm_ioremap_wc(dev, region->base + HIFI_MAILBOX_OFFSET,
					   HIFI_RX_QUEUE + HIFI_QUEUE_SIZE);
	if (!hifi_voice.flags || !hifi_voice.mailbox)
		return -ENOMEM;
	hifi_voice.receiver_reset = devm_gpiod_get(dev, "receiver-reset", GPIOD_ASIS);
	if (IS_ERR(hifi_voice.receiver_reset))
		return PTR_ERR(hifi_voice.receiver_reset);
	hifi_voice.misc = (struct miscdevice) {
		.minor = MISC_DYNAMIC_MINOR, .name = "lya-voice",
		.fops = &voice_ops, .mode = 0600, .parent = dev,
	};
	return devm_device_add_group(dev, &hifi_voice_group);
}
