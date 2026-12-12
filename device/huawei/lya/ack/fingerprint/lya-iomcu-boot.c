// SPDX-License-Identifier: GPL-2.0-only
/* Start the installed EMUI 9 Kirin 980 sensor-hub firmware. */
#include <linux/completion.h>
#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/io.h>
#include <linux/kfifo.h>
#include <linux/lya-iomcu-mailbox.h>
#include <linux/mailbox_client.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/platform_device.h>
#include <linux/poll.h>
#include <linux/pm_wakeup.h>
#include <linux/slab.h>
#include <linux/timekeeping.h>
#include <linux/uaccess.h>
#include <linux/unaligned.h>
#include <linux/workqueue.h>
#include <linux/lya-motion.h>

#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
#include <linux/lya-nvme.h>
#endif

#define IOMCU_STARTUP		0x00070001
#define IOMCU_COUNTER_LO	0x1008
#define IOMCU_COUNTER_HI	0x100c
#define IOMCU_TX_TIMEOUT_MS	300
#define IOMCU_READY_TIMEOUT_MS	2000
#define IOMCU_TAG_SYS		0x89
#define IOMCU_STATUS_CHANGE	0x2b
#define IOMCU_DYNLOAD_REQ	0x2d
#define IOMCU_TAG_FP_UD		0x39
#define IOMCU_TAG_TP		0x81
#define IOMCU_TAG_SPI		0x82
#define IOMCU_TAG_I3C		0x91
#define IOMCU_SPI_TRANSFER	0x27
#define IOMCU_CONFIG_REQ	0x07
#define IOMCU_SET_PARAMETERS	0x02
#define IOMCU_FRAGMENT		0xff
#define IOMCU_MIN_READY		2
#define IOMCU_FULL_READY	4
#define IOMCU_LOG_INFO		3
#define IOMCU_FP_DATA		0x1f
#define IOMCU_FP_DATA_LENGTH	20
#define IOMCU_TAG_SHMEM		0x8e
#define IOMCU_SHMEM_SEND_ACK	0x3e

struct lya_iomcu_fp_event {
	__le64 timestamp_ns;
	__le32 code;
} __packed;

static_assert(sizeof(struct lya_iomcu_fp_event) == 12);

struct lya_iomcu_config {
	u8 reserved0[224];
	__le32 log_level;
	u8 reserved1[28];
	__le64 syscounter;
	__le64 boottime_ns;
	u8 reserved2[24];
	__le32 current_gain;
	__le32 current_offset;
	__le32 shunt_mohm;
	u8 reserved3[4];
};

static_assert(sizeof(struct lya_iomcu_config) == 312);
static_assert(offsetof(struct lya_iomcu_config, syscounter) == 256);

/* The EMUI 9 fingerprint_platform_data layout for the LYA Baikal node. */
struct lya_iomcu_goodix_config {
	__le32 subcommand;
	u8 bus_type;
	u8 bus_number;
	u8 disable_sample_thread;
	__le32 spi_control;
	u8 padding;
	__le16 chip_register;
	__le16 chip_id;
	__le16 product_id;
	__le16 irq_gpio;
	__le16 hub_irq_gpio;
	__le16 cs_gpio;
	__le16 reset_gpio;
	__le16 hub_reset_gpio;
	__le16 poll_interval;
	__le16 hover_supported;
} __packed;

static_assert(sizeof(struct lya_iomcu_goodix_config) == 32);
static_assert(offsetof(struct lya_iomcu_goodix_config, chip_register) == 12);

static const struct lya_iomcu_goodix_config lya_goodix_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus_type = IOMCU_TAG_SPI,
	.bus_number = 2,
	.spi_control = cpu_to_le32(0xd9),
	.chip_register = cpu_to_le16(0xf1),
	.chip_id = cpu_to_le16(0x1204),
	.product_id = cpu_to_le16(0x2a),
	.irq_gpio = cpu_to_le16(226),
	.hub_irq_gpio = cpu_to_le16(1005),
	.cs_gpio = cpu_to_le16(217),
	.reset_gpio = cpu_to_le16(238),
	.poll_interval = cpu_to_le16(50),
	.hover_supported = cpu_to_le16(1),
};

/* EMUI 9 tp_ud_platform_data for the LYA Synaptics tp_ud/tp1 node. */
struct lya_iomcu_touch_config {
	__le32 subcommand;
	struct {
		u8 type;
		u8 number;
		u8 disable_sample_thread;
		__le32 address;
	} __packed bus;
	__le16 reg;
	__le16 irq_gpio;
	__le16 hub_irq_gpio;
	__le16 cs_gpio;
	__le16 pressure_supported;
	__le16 anti_forgery_supported;
	__le32 controller;
	__le32 hover_enabled;
	__le32 i2c_max_speed;
	__le32 spi_max_speed;
	u8 spi_mode;
	__le16 firmware_registers[8];
	__le16 hub_irq_flags;
	__le16 cs_low_delay;
	__le16 algorithm[9];
};

static_assert(sizeof(struct lya_iomcu_touch_config) == 80);
static_assert(offsetof(struct lya_iomcu_touch_config, reg) == 12);
static_assert(offsetof(struct lya_iomcu_touch_config, algorithm) == 62);

static const struct lya_iomcu_touch_config lya_touch_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = {
		.type = IOMCU_TAG_I3C,
		.disable_sample_thread = 1,
		.address = cpu_to_le32(0x70),
	},
	.irq_gpio = cpu_to_le16(198),
	.hub_irq_gpio = cpu_to_le16(1005),
	.cs_gpio = cpu_to_le16(236),
	.pressure_supported = cpu_to_le16(1),
	.hover_enabled = cpu_to_le32(1),
	.spi_max_speed = cpu_to_le32(10000000),
};

struct lya_iomcu_boot {
	struct mbox_client client;
	struct mbox_chan *tx;
	struct miscdevice fingerprinthub;
	DECLARE_KFIFO(events, struct lya_iomcu_fp_event, 32);
	spinlock_t event_lock;
	wait_queue_head_t event_wait;
	unsigned int active_types;
	bool opened;
	struct completion min_ready;
	struct completion full_ready;
	struct completion reply;
	struct mutex lock;
	struct lya_iomcu_config config;
	void __iomem *shared_config;
	void __iomem *counter;
	struct gpio_desc *reset;
	struct lya_iomcu_tx_frame frame;
	u32 last_rx[3];
	unsigned int received;
	u32 reply_error;
	u32 reply_data;
	u16 reply_length;
	u32 reply_key;
	u16 transaction;
	u8 sequence;
	/* Core and motion (3), fingerprint (5), light, ToF, pressure and compass. */
	u16 file_ids[14];
	u8 file_count;
	bool fingerprint_enabled;
	bool motion_enabled;
	bool light_enabled;
	bool proximity_enabled;
	bool pressure_enabled;
	bool magnetometer_enabled;
	bool step_events_enabled;
	void __iomem *sar_rpc_shmem;
	struct completion sar_rpc_ack;
	struct miscdevice motion;
	DECLARE_KFIFO(motion_events, struct lya_motion_event, 256);
	spinlock_t motion_lock;
	wait_queue_head_t motion_wait;
	u32 motion_period[LYA_MOTION_SENSOR_COUNT];
	s64 motion_time[LYA_MOTION_SENSOR_COUNT];
	/* A stock step-detector batch can carry 100 sixteen-byte records. */
	u8 motion_packet[16 + 100 * 16];
	u16 motion_length;
	u16 motion_offset;
	u8 motion_sequence;
	u8 motion_tag;
	bool motion_opened;
	void __iomem *motion_shmem;
	size_t motion_shmem_size;
	struct work_struct motion_ack_work;
	u32 motion_ack_sensor;
	u32 motion_ack_size;
	bool started;
	bool transport_failed;
};

static void lya_iomcu_queue_event(struct lya_iomcu_boot *boot, u32 code, bool cancel)
{
	const struct lya_iomcu_fp_event event = {
		.timestamp_ns = cpu_to_le64(ktime_get_boottime_ns()),
		.code = cpu_to_le32(code),
	};
	unsigned long flags;
	bool queued;

	spin_lock_irqsave(&boot->event_lock, flags);
	if (cancel)
		kfifo_reset(&boot->events);
	queued = kfifo_in(&boot->events, &event, 1);
	spin_unlock_irqrestore(&boot->event_lock, flags);
	if (queued)
		wake_up_interruptible(&boot->event_wait);
}

static bool lya_motion_receive(struct lya_iomcu_boot *boot, const u32 *frame);

static void lya_iomcu_boot_receive(struct mbox_client *client, void *message)
{
	struct lya_iomcu_boot *boot = container_of(client, struct lya_iomcu_boot, client);
	const u32 *frame = message;
	u8 tag = frame[0], command = frame[0] >> 8;
	u16 transaction = frame[1];
	u16 length = frame[1] >> 16;
	u16 status = frame[2];

	if (boot->sar_rpc_shmem && tag == IOMCU_TAG_SHMEM && command == IOMCU_SHMEM_SEND_ACK) {
		complete(&boot->sar_rpc_ack);
		return;
	}

	if (tag == IOMCU_TAG_FP_UD && command == IOMCU_FP_DATA) {
		if (length == IOMCU_FP_DATA_LENGTH && READ_ONCE(boot->active_types)) {
			lya_iomcu_queue_event(boot, frame[6], false);
			pm_wakeup_event(boot->client.dev, 2000);
		}
		return;
	}

	if (boot->motion_enabled && lya_motion_receive(boot, frame))
		return;

	boot->received++;
	memcpy(boot->last_rx, frame, sizeof(boot->last_rx));

	if (length < sizeof(u32) ||
	    length > (LYA_IOMCU_MBOX_WORDS - 2) * sizeof(u32))
		return;

	if (tag == IOMCU_TAG_SYS && command == IOMCU_STATUS_CHANGE) {
		if (status == IOMCU_MIN_READY)
			complete(&boot->min_ready);
		else if (status == IOMCU_FULL_READY)
			complete(&boot->full_ready);
	} else if ((tag | command << 8 | (u32)transaction << 16) ==
		   READ_ONCE(boot->reply_key)) {
		WRITE_ONCE(boot->reply_error, frame[2]);
		/* The stock response puts a subcommand word after errno. */
		boot->reply_length = length > 2 * sizeof(u32) ?
				     length - 2 * sizeof(u32) : 0;
		boot->reply_data = frame[4];
		complete(&boot->reply);
	}
}

static u64 lya_iomcu_counter(struct lya_iomcu_boot *boot)
{
	u32 high, low, check;
	int i;

	for (i = 0; i < 3; i++) {
		high = readl(boot->counter + IOMCU_COUNTER_HI);
		low = readl(boot->counter + IOMCU_COUNTER_LO);
		check = readl(boot->counter + IOMCU_COUNTER_HI);
		if (high == check)
			return (u64)high << 32 | low;
	}
	return 0;
}

static int lya_iomcu_request(struct lya_iomcu_boot *boot, struct mbox_chan *tx,
			    u8 tag, u8 command, const void *payload, u16 length,
			    bool response)
{
	struct lya_iomcu_tx_frame *frame = &boot->frame;
	u16 transaction = boot->transaction++;
	size_t first, offset = 0, chunk;
	int ret;

	if (boot->transport_failed)
		return -EIO;
	reinit_completion(&boot->reply);
	WRITE_ONCE(boot->reply_key, response ? tag | (command + 1) << 8 |
		   (u32)transaction << 16 : U32_MAX);
	memset(frame, 0, sizeof(*frame));
	frame->words[0] = tag | command << 8 | (response ? BIT(16) : 0) |
			  (u32)boot->sequence++ << 24;
	frame->words[1] = transaction | (u32)length << 16;
	first = min_t(size_t, length, sizeof(frame->words) - 2 * sizeof(u32));
	if (first)
		memcpy(&frame->words[2], payload, first);
	ret = mbox_send_message(tx, frame);
	if (ret < 0)
		goto failed_transport;

	for (offset = first; offset < length; offset += chunk) {
		memset(frame->words, 0, sizeof(frame->words));
		frame->words[0] = IOMCU_FRAGMENT | boot->sequence++ << 8;
		chunk = min_t(size_t, length - offset, sizeof(frame->words) - 2);
		memcpy((u8 *)frame->words + 2, (const u8 *)payload + offset, chunk);
		ret = mbox_send_message(tx, frame);
		if (ret < 0)
			goto failed_transport;
	}

	if (!response)
		return 0;
	if (!wait_for_completion_timeout(&boot->reply,
					 msecs_to_jiffies(IOMCU_READY_TIMEOUT_MS))) {
		dev_err(boot->client.dev,
			"sensor hub reply timed out for tag %#x command %#x\n",
			tag, command);
		return -ETIMEDOUT;
	}
	if (READ_ONCE(boot->reply_error)) {
		dev_err(boot->client.dev, "sensor hub rejected tag %#x command %#x: %#x\n",
			tag, command, boot->reply_error);
		return -EREMOTEIO;
	}
	return 0;

failed_transport:
	/* A failed submission can leave this frame in the mailbox core queue. */
	boot->transport_failed = true;
	dev_err(boot->client.dev,
		"sensor hub mailbox failed for tag %#x command %#x offset %zu: %d\n",
		tag, command, offset, ret);
	return ret;
}

static int lya_iomcu_dynload(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	/* Flag 0 supplies the file list. Flag 2 terminates it. */
	struct {
		u8 flag;
		u8 count;
		__le16 ids[ARRAY_SIZE(boot->file_ids)];
	} files = { .count = boot->file_count };
	const u8 end[] = { 2, 0 };
	unsigned int i;
	int ret;

	for (i = 0; i < boot->file_count; i++)
		files.ids[i] = cpu_to_le16(boot->file_ids[i]);
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_SYS, IOMCU_DYNLOAD_REQ,
			       &files, 2 + files.count * sizeof(__le16), true);
	if (ret)
		return ret;
	return lya_iomcu_request(boot, tx, IOMCU_TAG_SYS, IOMCU_DYNLOAD_REQ,
				 end, sizeof(end), true);
}

static int lya_iomcu_goodix_spi(struct lya_iomcu_boot *boot,
			       struct mbox_chan *tx, const u8 *bytes,
			       size_t count, u16 receive)
{
	struct {
		u8 bus;
		u8 padding[3];
		__le32 control;
		__le16 rx_length;
		__le16 tx_length;
		u8 data[3];
	} __packed request = {
		.bus = lya_goodix_config.bus_number,
		.control = lya_goodix_config.spi_control,
		.rx_length = cpu_to_le16(receive),
		.tx_length = cpu_to_le16(count),
	};

	memcpy(request.data, bytes, count);
	return lya_iomcu_request(boot, tx, IOMCU_TAG_SPI, IOMCU_SPI_TRANSFER,
				 &request, offsetof(typeof(request), data) + count, true);
}

static int lya_iomcu_detect_goodix(struct lya_iomcu_boot *boot,
				  struct mbox_chan *tx)
{
	/* Stock fingerprint_ud_sensor_detect and Baikal combo detection. */
	const u8 idle[] = { 0xc0 };
	const u8 address[] = { 0xf0, 0x00, 0x04 };
	const u8 chip_id[] = { 0xf1 };
	int ret;

	ret = gpiod_direction_output(boot->reset, 1);
	if (ret)
		return ret;
	fsleep(10000);
	gpiod_set_value_cansleep(boot->reset, 0);
	fsleep(10000);
	gpiod_set_value_cansleep(boot->reset, 1);

	ret = lya_iomcu_goodix_spi(boot, tx, idle, sizeof(idle), 0);
	if (ret)
		return ret;
	msleep(100);
	ret = lya_iomcu_goodix_spi(boot, tx, address, sizeof(address), 0);
	if (ret)
		return ret;
	ret = lya_iomcu_goodix_spi(boot, tx, chip_id, sizeof(chip_id), 2);
	if (ret)
		return ret;
	if (boot->reply_length != 2 || (u16)boot->reply_data != 0x0a04) {
		dev_err(boot->client.dev, "unexpected Baikal SPI ID: %04x (%u bytes)\n",
			(u16)boot->reply_data, boot->reply_length);
		return -ENODEV;
	}
	dev_info(boot->client.dev, "sensor hub read Baikal SPI ID 04 0a\n");
	return 0;
}

#include "lya-iomcu-fingerprinthub.inc"
#include "lya-iomcu-motion.inc"
#include "lya-iomcu-sar.inc"

static int lya_iomcu_boot_firmware(struct lya_iomcu_boot *boot)
{
	struct device *dev = boot->client.dev;
	struct mbox_chan *tx, *rx;
	bool light_found = false;
	bool proximity_found = false;
	bool pressure_found = false;
	bool magnetometer_found = false;
	bool sar_found = false;
	u64 counter;
	int ret;

	tx = mbox_request_channel_byname(&boot->client, "tx");
	if (IS_ERR(tx))
		return PTR_ERR(tx);
	rx = mbox_request_channel_byname(&boot->client, "rx");
	if (IS_ERR(rx)) {
		ret = PTR_ERR(rx);
		goto free_tx;
	}
	counter = lya_iomcu_counter(boot);
	if (!counter) {
		ret = -EIO;
		goto free_rx;
	}
	boot->started = true;
	boot->config.syscounter = cpu_to_le64(counter);
	boot->config.boottime_ns = cpu_to_le64(ktime_get_boottime_ns());
	memcpy_toio(boot->shared_config, &boot->config, sizeof(boot->config));
	/* Publish the DDR configuration before ringing the firmware mailbox. */
	wmb();

	boot->frame.words[0] = IOMCU_STARTUP;
	boot->frame.auto_ack = true;
	ret = mbox_send_message(tx, &boot->frame);
	if (ret < 0) {
		dev_err(dev, "sensor hub startup mailbox transfer failed: %d\n", ret);
		goto free_rx;
	}
	dev_info(dev, "sensor hub startup mailbox acknowledged\n");
	if (!wait_for_completion_timeout(&boot->min_ready,
					 msecs_to_jiffies(IOMCU_READY_TIMEOUT_MS))) {
		dev_err(dev, "sensor hub minimum-system ready timed out\n");
		ret = -ETIMEDOUT;
		goto free_rx;
	}
	dev_info(dev, "sensor hub minimum system ready\n");

	if (boot->fingerprint_enabled) {
		ret = lya_iomcu_detect_goodix(boot, tx);
		if (ret) {
			dev_err(dev, "sensor hub Goodix SPI detection failed: %d\n", ret);
			goto free_rx;
		}
	}
	if (boot->motion_enabled) {
		ret = lya_iomcu_detect_motion(boot, tx);
		if (ret)
			goto free_rx;
		if (of_property_present(dev->of_node, "huawei,als-offset")) {
			ret = lya_iomcu_detect_light(boot, tx);
			if (!ret) {
				light_found = true;
				boot->file_ids[boot->file_count++] = IOMCU_APDS9253_FILE;
			} else {
				dev_warn(dev, "APDS9253 detection failed: %d\n", ret);
			}
		}
		if (of_property_present(dev->of_node, "huawei,tof-offset")) {
			ret = lya_iomcu_detect_proximity(boot, tx);
			if (!ret) {
				proximity_found = true;
				boot->file_ids[boot->file_count++] = IOMCU_TMF8701_FILE;
			} else {
				dev_warn(dev, "TMF8701 detection failed: %d\n", ret);
			}
		}
		if (of_property_present(dev->of_node, "huawei,airpress-offset")) {
			ret = lya_iomcu_read_chip_id(boot, tx, 0, 0x77, 0x00, 0xff, 0x50);
			if (!ret) {
				pressure_found = true;
				boot->file_ids[boot->file_count++] = IOMCU_BMP380_FILE;
			} else {
				dev_warn(dev, "BMP380 detection failed: %d\n", ret);
			}
		}
		if (of_property_present(dev->of_node, "huawei,mag-offset")) {
			ret = lya_iomcu_detect_magnetometer(boot, tx);
			if (!ret) {
				magnetometer_found = true;
				boot->file_ids[boot->file_count++] = IOMCU_AK09918_FILE;
			} else {
				dev_warn(dev, "AK09918 detection failed: %d\n", ret);
			}
		}
		if (boot->sar_rpc_shmem) {
			ret = lya_iomcu_read_chip_id(boot, tx, 0, 0x28, 0xfa, 0xff, 0x23);
			if (!ret) {
				sar_found = true;
				boot->file_ids[boot->file_count++] = IOMCU_RPC_FILE;
				boot->file_ids[boot->file_count++] = IOMCU_SX9323_FILE;
			} else {
				dev_warn(dev, "SX9323 detection failed: %d\n", ret);
			}
		}
	}

	ret = lya_iomcu_dynload(boot, tx);
	if (ret) {
		dev_err(dev, "sensor hub file setup failed: %d\n", ret);
		goto free_rx;
	}
	if (!wait_for_completion_timeout(&boot->full_ready,
					 msecs_to_jiffies(IOMCU_READY_TIMEOUT_MS))) {
		dev_err(dev, "sensor hub full-MCU ready timed out\n");
		ret = -ETIMEDOUT;
		goto free_rx;
	}
	dev_info(dev, "sensor hub full MCU ready\n");

	if (boot->fingerprint_enabled) {
		ret = lya_iomcu_request(boot, tx, IOMCU_TAG_FP_UD, IOMCU_CONFIG_REQ,
				       &lya_goodix_config, sizeof(lya_goodix_config), true);
		if (ret) {
			dev_err(dev, "sensor hub Goodix configuration failed: %d\n", ret);
			goto free_rx;
		}
		dev_info(dev, "sensor hub accepted Goodix board configuration\n");

		ret = lya_iomcu_request(boot, tx, IOMCU_TAG_TP, IOMCU_CONFIG_REQ,
				       &lya_touch_config, sizeof(lya_touch_config), true);
		if (ret) {
			dev_err(dev, "sensor hub Synaptics touch configuration failed: %d\n", ret);
			goto free_rx;
		}
		dev_info(dev, "sensor hub accepted Synaptics touch configuration\n");
	}
	if (boot->motion_enabled) {
		ret = lya_iomcu_configure_motion(boot, tx);
		if (ret)
			goto free_rx;
	}
	if (light_found) {
		ret = lya_iomcu_configure_light(boot, tx);
		if (!ret)
			boot->light_enabled = true;
		else
			dev_warn(dev, "APDS9253 configuration failed: %d\n", ret);
	}
	if (proximity_found) {
		ret = lya_iomcu_configure_proximity(boot, tx);
		if (!ret)
			WRITE_ONCE(boot->proximity_enabled, true);
		else
			dev_warn(dev, "TMF8701 configuration failed: %d\n", ret);
	}
	if (pressure_found) {
		ret = lya_iomcu_configure_pressure(boot, tx);
		if (!ret)
			WRITE_ONCE(boot->pressure_enabled, true);
		else
			dev_warn(dev, "BMP380 configuration failed: %d\n", ret);
	}
	if (magnetometer_found) {
		ret = lya_iomcu_configure_magnetometer(boot, tx);
		if (!ret)
			WRITE_ONCE(boot->magnetometer_enabled, true);
		else
			dev_warn(dev, "AK09918 configuration failed: %d\n", ret);
	}
	if (sar_found) {
		ret = lya_iomcu_configure_sar(boot, tx);
		if (ret)
			dev_warn(dev, "SX9323 radio proximity setup failed: %d\n", ret);
	}

	boot->tx = tx;
	if (boot->fingerprint_enabled) {
		ret = misc_register(&boot->fingerprinthub);
		if (ret)
			goto clear_tx;
	}
	if (boot->motion_enabled) {
		ret = misc_register(&boot->motion);
		if (ret) {
			if (boot->fingerprint_enabled)
				misc_deregister(&boot->fingerprinthub);
			goto clear_tx;
		}
	}
	return 0;

clear_tx:
	boot->tx = NULL;

free_rx:
	mbox_free_channel(rx);
	if (ret)
		dev_err(dev, "sensor hub received %u frames, last header and status: %08x %08x %08x\n",
			boot->received, boot->last_rx[0], boot->last_rx[1], boot->last_rx[2]);
free_tx:
	mbox_free_channel(tx);
	return ret;
}

static ssize_t start_store(struct device *dev, struct device_attribute *attr,
			   const char *buf, size_t count)
{
	struct lya_iomcu_boot *boot = dev_get_drvdata(dev);
	int ret;

	if (!sysfs_streq(buf, "1"))
		return -EINVAL;

	guard(mutex)(&boot->lock);
	if (boot->started)
		return -EALREADY;
	pm_stay_awake(dev);
	ret = lya_iomcu_boot_firmware(boot);
	pm_relax(dev);
	return ret ? ret : count;
}
static DEVICE_ATTR_WO(start);

static struct attribute *lya_iomcu_boot_attrs[] = {
	&dev_attr_start.attr,
	NULL,
};
ATTRIBUTE_GROUPS(lya_iomcu_boot);

static int lya_iomcu_boot_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct device_node *coul __free(device_node) =
		of_parse_phandle(dev->of_node, "huawei,coul-observer", 0);
	struct lya_iomcu_boot *boot;
	struct resource *counter;
	u32 gain, offset, shunt;
#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
	struct lya_nvme_battery nv;
	int ret;
#endif

	boot = devm_kzalloc(dev, sizeof(*boot), GFP_KERNEL);
	if (!boot)
		return -ENOMEM;
	boot->fingerprint_enabled = of_property_present(dev->of_node, "huawei,fingerprint-files");
	boot->motion_enabled = of_property_read_bool(dev->of_node, "huawei,lsm6dsm");
	if (boot->motion_enabled) {
		boot->step_events_enabled = of_property_read_bool(dev->of_node, "huawei,step-events");
		/* Basic sensor app and the two driver IDs selected by the stock LYA DT. */
		boot->file_ids[boot->file_count++] = 0;
		boot->file_ids[boot->file_count++] = 0x22;
		boot->file_ids[boot->file_count++] = 0x24;
		boot->motion_shmem = devm_platform_ioremap_resource_byname(pdev, "sensor-data");
		if (IS_ERR(boot->motion_shmem))
			return PTR_ERR(boot->motion_shmem);
		boot->motion_shmem_size = resource_size(
			platform_get_resource_byname(pdev, IORESOURCE_MEM, "sensor-data"));
		if (of_property_present(dev->of_node, "huawei,sx9323-offset")) {
			struct resource *resource =
				platform_get_resource_byname(pdev, IORESOURCE_MEM, "rpc-config");

			if (!resource || resource_size(resource) < sizeof(lya_sar_rpc_config))
				return -EINVAL;
			boot->sar_rpc_shmem = devm_ioremap_resource(dev, resource);
			if (IS_ERR(boot->sar_rpc_shmem))
				return PTR_ERR(boot->sar_rpc_shmem);
		}
	}
	if (boot->fingerprint_enabled) {
		boot->reset = devm_gpiod_get(dev, "reset", GPIOD_ASIS);
		if (IS_ERR(boot->reset))
			return dev_err_probe(dev, PTR_ERR(boot->reset), "Goodix reset unavailable\n");
		if (of_property_read_u16_array(dev->of_node, "huawei,fingerprint-files",
					       boot->file_ids + boot->file_count, 5))
			return -EINVAL;
		boot->file_count += 5;
	}
	if (!boot->file_count || !coul ||
	    of_property_read_u32(dev->of_node, "huawei,shunt-milliohms", &shunt))
		return -EINVAL;
#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
	ret = lya_nvme_read_battery(&nv);
	if (ret)
		return dev_err_probe(dev, ret, "current sense NV calibration unavailable\n");
	gain = nv.c_gain;
	offset = nv.c_offset;
#else
	if (of_property_read_u32(coul, "huawei,c-gain", &gain) ||
	    of_property_read_u32(coul, "huawei,c-offset", &offset))
		return -EINVAL;
#endif

	boot->shared_config = devm_platform_ioremap_resource_byname(pdev, "config");
	if (IS_ERR(boot->shared_config))
		return PTR_ERR(boot->shared_config);
	counter = platform_get_resource_byname(pdev, IORESOURCE_MEM, "counter");
	if (!counter)
		return -EINVAL;
	/* This read-only window is also used by the modem timer slice. */
	boot->counter = devm_ioremap(dev, counter->start, resource_size(counter));
	if (!boot->counter)
		return -ENOMEM;

	boot->config.log_level = cpu_to_le32(IOMCU_LOG_INFO);
	boot->config.current_gain = cpu_to_le32(gain);
	boot->config.current_offset = cpu_to_le32(offset);
	boot->config.shunt_mohm = cpu_to_le32(shunt);
	boot->reply_key = U32_MAX;
	boot->client.dev = dev;
	boot->client.tx_block = true;
	boot->client.tx_tout = IOMCU_TX_TIMEOUT_MS;
	boot->client.rx_callback = lya_iomcu_boot_receive;
	init_completion(&boot->min_ready);
	init_completion(&boot->full_ready);
	init_completion(&boot->reply);
	init_completion(&boot->sar_rpc_ack);
	mutex_init(&boot->lock);
	spin_lock_init(&boot->event_lock);
	init_waitqueue_head(&boot->event_wait);
	INIT_KFIFO(boot->events);
	boot->fingerprinthub = (struct miscdevice) {
		.minor = MISC_DYNAMIC_MINOR,
		.name = "fingerprinthub_ud",
		.fops = &lya_fhb_fops,
		.parent = dev,
		.mode = 0600,
	};
	spin_lock_init(&boot->motion_lock);
	init_waitqueue_head(&boot->motion_wait);
	INIT_KFIFO(boot->motion_events);
	INIT_WORK(&boot->motion_ack_work, lya_motion_ack);
	boot->motion = (struct miscdevice) {
		.minor = MISC_DYNAMIC_MINOR,
		.name = "lya-motion",
		.fops = &lya_motion_fops,
		.parent = dev,
		.mode = 0600,
	};
	platform_set_drvdata(pdev, boot);

	return devm_device_init_wakeup(dev);
}

static const struct of_device_id lya_iomcu_boot_of_match[] = {
	{ .compatible = "hisilicon,lya-iomcu-boot" },
	{ }
};

static struct platform_driver lya_iomcu_boot_driver = {
	.probe = lya_iomcu_boot_probe,
	.driver = {
		.name = "lya-iomcu-boot",
		.of_match_table = lya_iomcu_boot_of_match,
		.dev_groups = lya_iomcu_boot_groups,
		.suppress_bind_attrs = true,
	},
};
builtin_platform_driver(lya_iomcu_boot_driver);
