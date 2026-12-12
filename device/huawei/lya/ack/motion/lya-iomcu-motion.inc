// SPDX-License-Identifier: GPL-2.0-only
#define IOMCU_MOTION_OPEN	0x01
#define IOMCU_MOTION_CLOSE	0x03
#define IOMCU_MOTION_INTERVAL	0x05
#define IOMCU_MOTION_DATA	0x1f
#define IOMCU_MOTION_FLUSH	0x0a
#define IOMCU_MOTION_OFFSET	0x03
#define IOMCU_GYRO_TEMP_OFFSET	0x21
#define IOMCU_I2C_TRANSFER	0x29
#define IOMCU_TAG_I2C		0x83
#define IOMCU_TAG_MAG		0x03
#define IOMCU_TAG_ALS		0x04
#define IOMCU_TAG_PS		0x05
#define IOMCU_TAG_PRESSURE	0x0a
#define IOMCU_TAG_SIGNIFICANT	0x0f
#define IOMCU_TAG_STEP_DETECTOR	0x10
#define IOMCU_TAG_STEP_COUNTER	0x11
#define IOMCU_TAG_TOF		0x1f
#define IOMCU_APDS9253_FILE	0x29
#define IOMCU_TMF8701_FILE	0x63
#define IOMCU_BMP380_FILE	0x52
#define IOMCU_AK09918_FILE	0x43
#define IOMCU_FW_DOWNLOAD	0x09
/* The installed EMUI 9 kernel dispatches shared notifications on tag 0x8e. */
#define IOMCU_SHMEM_RECEIVE	0x3b
#define IOMCU_SHMEM_ACK		0x3c

struct lya_iomcu_motion_bus {
	u8 type;
	u8 number;
	u8 disable_sample_thread;
	__le32 address;
} __packed;

#define LSM6DSM_BUS { .type = IOMCU_TAG_I2C, .number = 1, .address = cpu_to_le32(0x6a) }

/* Installed EMUI 9 sensor_manager uses 112 and 82 bytes after the subcommand. */
static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	u8 axis[3];
	u8 negate[3];
	u8 interrupt_pin;
	__le16 gpio[3];
	__le16 poll_ms;
	__le32 offset_and_sensitivity[6];
	u8 device_type;
	u8 calibration_style;
	u8 calibration_way;
	u8 padding;
	__le16 threshold[3];
	u8 wakeup_duration;
	u8 extension[53];
} lya_accel_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = LSM6DSM_BUS,
	.axis = { 1, 0, 2 },
	.negate = { 1, 0, 0 },
	.interrupt_pin = 1,
	.gpio = { cpu_to_le16(200), cpu_to_le16(215), cpu_to_le16(1013) },
	.poll_ms = cpu_to_le16(10),
	.calibration_way = 1,
	.threshold = { cpu_to_le16(250), cpu_to_le16(250), cpu_to_le16(320) },
	.wakeup_duration = 0x60,
};

static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	u8 exist;
	u8 position;
	u8 axis[3];
	u8 negate[3];
	u8 padding;
	__le16 gpio[3];
	__le16 poll_ms;
	u8 factory_offset_y;
	u8 still_threshold;
	u8 calibration_way;
	u8 reserved;
	__le16 calibration_threshold;
	__le16 range_dps;
	u8 extension[50];
} __packed lya_gyro_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = LSM6DSM_BUS,
	.position = 2,
	.axis = { 1, 0, 2 },
	.negate = { 1, 0, 0 },
	.gpio = { cpu_to_le16(202) },
	.poll_ms = cpu_to_le16(10),
	.factory_offset_y = 100,
	.still_threshold = 5,
	.calibration_way = 1,
	.calibration_threshold = cpu_to_le16(572),
	.range_dps = cpu_to_le16(2000),
};

static_assert(sizeof(lya_accel_config) == 116);
static_assert(sizeof(lya_gyro_config) == 86);
static_assert(sizeof(struct lya_motion_event) == 32);

/* EMUI 9 als_platform_data, including row 54 for the installed APDS9253. */
static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	u8 alignment;
	__le16 gpio;
	u8 integration_time;
	u8 gain;
	__le16 poll_ms;
	__le16 init_ms;
	__le16 threshold;
	__le16 ga[3];
	__le16 coe_bcd[3];
	u8 phone_type;
	u8 phone_version;
	u8 phone_colour;
	__le16 coefficients[21];
	u8 reserved[27];
} __packed lya_light_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = { .type = IOMCU_TAG_I2C, .address = cpu_to_le32(0x52) },
	.gpio = cpu_to_le16(6),
	.integration_time = 0xdb,
	.gain = 1,
	.poll_ms = cpu_to_le16(LYA_LIGHT_MIN_PERIOD_MS),
	.init_ms = cpu_to_le16(150),
	.threshold = cpu_to_le16(1),
	.ga = { cpu_to_le16(4166), cpu_to_le16(3900), cpu_to_le16(4500) },
	.phone_type = 37,
	.phone_version = 12,
	.phone_colour = 0xd2,
	.coefficients = {
		cpu_to_le16(16282), cpu_to_le16(702), cpu_to_le16(19418),
		cpu_to_le16(18134), cpu_to_le16(15373), cpu_to_le16(968),
		cpu_to_le16(1002), cpu_to_le16(968), cpu_to_le16(296),
		cpu_to_le16(136), cpu_to_le16(117), cpu_to_le16(658),
		cpu_to_le16(996), cpu_to_le16(246), cpu_to_le16(9),
		cpu_to_le16(2686), cpu_to_le16(6789), cpu_to_le16(4000),
		cpu_to_le16(100), cpu_to_le16(1), cpu_to_le16(24),
	},
};

static_assert(sizeof(lya_light_config) == 106);
static_assert(offsetof(typeof(lya_light_config), coefficients) == 37);

/* EMUI 9's 80-byte airpress_data and the installed BMP380 DT values. */
static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	u8 alignment;
	__le32 offset;
	__le32 support_touch;
	__le16 poll_ms;
	__le16 touch_calibration_order;
	__le16 touch_wait_ms;
	__le16 touch_threshold[4];
	u8 extension[50];
} __packed lya_pressure_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = { .type = IOMCU_TAG_I2C, .address = cpu_to_le32(0x77) },
	.poll_ms = cpu_to_le16(500),
	.touch_calibration_order = cpu_to_le16(3),
	.touch_threshold = { cpu_to_le16(0x0266), cpu_to_le16(0x033a),
			     cpu_to_le16(0x07c7), cpu_to_le16(0x089b) },
};

static_assert(sizeof(lya_pressure_config) == 84);
static_assert(offsetof(typeof(lya_pressure_config), poll_ms) == 20);

/* Installed EMUI 9 mag_data layout, with the AK09918 board matrix. */
static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	u8 axis[3];
	u8 negate[3];
	u8 outbit;
	u8 calibration_method;
	u8 alignment;
	__le16 gpio_drdy;
	__le16 gpio_reset;
	u8 soft_filter;
	u8 charger_trigger;
	u8 softiron[27];
	u8 padding;
	__le16 poll_ms;
	u8 extension[50];
} __packed lya_magnetometer_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = { .type = IOMCU_TAG_I2C, .address = cpu_to_le32(0x0c) },
	.axis = { 1, 0, 2 },
	.negate = { 0, 0, 1 },
	.calibration_method = 2,
	.softiron = {
		0x37, 0x25, 0x29, 0x02, 0xac, 0xff, 0x29, 0x02, 0x75,
		0x26, 0xec, 0xff, 0xac, 0xff, 0xec, 0xff, 0x06, 0x2a,
	},
	.poll_ms = cpu_to_le16(LYA_MAGNETOMETER_MIN_PERIOD_MS),
};

static_assert(sizeof(lya_magnetometer_config) == 106);
static_assert(offsetof(typeof(lya_magnetometer_config), softiron) == 26);
static_assert(offsetof(typeof(lya_magnetometer_config), poll_ms) == 54);

/* Stock config for TAG_PS when replace_by_tof skips the PA224. */
static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	__le32 thresholds[8];
	__le16 timing_and_calibration[10];
	u8 integration[15];
} lya_proximity_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus.type = IOMCU_TAG_I2C,
	.thresholds = {
		cpu_to_le32(750), cpu_to_le32(100), cpu_to_le32(60),
		cpu_to_le32(70), cpu_to_le32(5500),
	},
	.timing_and_calibration = {
		cpu_to_le16(206), cpu_to_le16(230), cpu_to_le16(50),
		cpu_to_le16(250), cpu_to_le16(100), 0, cpu_to_le16(40),
		cpu_to_le16(120), cpu_to_le16(200), cpu_to_le16(250),
	},
	.integration = { 5, 0x33, 0xff, 0, 2, 100, 8, 4, 102, 2, 200, 50, 4, 12 },
};

static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	__le32 calibration_threshold[4];
} lya_tof_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = { .type = IOMCU_TAG_I2C, .address = cpu_to_le32(0x41) },
	.calibration_threshold = {
		cpu_to_le32(10000), cpu_to_le32(10000), cpu_to_le32(10000), cpu_to_le32(10000),
	},
};

static_assert(sizeof(lya_proximity_config) == 80);
static_assert(offsetof(typeof(lya_proximity_config), integration) == 64);
static_assert(sizeof(lya_tof_config) == 28);

static int lya_iomcu_read_chip_id(struct lya_iomcu_boot *boot, struct mbox_chan *tx,
				 u8 bus, u32 address, u8 reg, u8 mask, u8 expected)
{
	const struct {
		u8 bus;
		u8 padding[3];
		__le32 address;
		__le16 rx_length;
		__le16 tx_length;
		u8 reg;
	} __packed request = {
		.bus = bus,
		.address = cpu_to_le32(address),
		.rx_length = cpu_to_le16(1),
		.tx_length = cpu_to_le16(1),
		.reg = reg,
	};
	int ret;

	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_I2C, IOMCU_I2C_TRANSFER,
			       &request, sizeof(request), true);
	if (ret)
		return ret;
	if (!boot->reply_length || (boot->reply_data & mask) != expected)
		return dev_err_probe(boot->client.dev, -ENODEV,
				     "I2C%u device %#x ID read %#x (%u bytes)\n",
				     bus, address, boot->reply_data & 0xff, boot->reply_length);
	return 0;
}

static int lya_iomcu_detect_motion(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	int ret = lya_iomcu_read_chip_id(boot, tx, 1, 0x6a, 0x0f, 0xff, 0x6a);

	if (ret)
		return ret;
	dev_info(boot->client.dev, "sensor hub read LSM6DSM WHO_AM_I 0x6a\n");
	return 0;
}

static int lya_iomcu_detect_light(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	int ret = lya_iomcu_read_chip_id(boot, tx, 0, 0x52, 0x06, 0xff, 0xc2);

	if (ret)
		return ret;
	dev_info(boot->client.dev, "sensor hub read APDS9253 chip ID 0xc2\n");
	return 0;
}

static int lya_iomcu_detect_proximity(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	int ret = lya_iomcu_read_chip_id(boot, tx, 0, 0x41, 0xe3, 0x3f, 0x07);

	if (!ret)
		dev_info(boot->client.dev, "sensor hub read TMF8701 chip ID %#x\n",
			 boot->reply_data & 0xff);
	return ret;
}

static int lya_iomcu_detect_magnetometer(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	int ret = lya_iomcu_read_chip_id(boot, tx, 0, 0x0c, 0x00, 0xff, 0x48);

	if (ret)
		return ret;
	return lya_iomcu_read_chip_id(boot, tx, 0, 0x0c, 0x01, 0xff, 0x0c);
}

static int lya_iomcu_read_calibration(struct lya_iomcu_boot *boot, const char *property,
				     unsigned int number, const char *name, u8 *data, size_t size)
{
#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
	return lya_nvme_read(number, name, data, size);
#else
	return of_property_read_u8_array(boot->client.dev->of_node, property, data, size);
#endif
}

static int lya_iomcu_configure_proximity(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	const __le32 download[] = { cpu_to_le32(IOMCU_FW_DOWNLOAD), cpu_to_le32(1) };
	struct {
		__le32 command;
		u8 data[47];
	} __packed offset = { .command = cpu_to_le32(IOMCU_MOTION_OFFSET) };
	int ret;

	ret = lya_iomcu_read_calibration(boot, "huawei,tof-offset", 334, "PSENSOR",
				       offset.data, sizeof(offset.data));
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_PS, IOMCU_CONFIG_REQ,
			       &lya_proximity_config, sizeof(lya_proximity_config), true);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_TOF, IOMCU_CONFIG_REQ,
			       &lya_tof_config, sizeof(lya_tof_config), true);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_TOF, IOMCU_CONFIG_REQ,
			       download, sizeof(download), false);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_TOF, IOMCU_CONFIG_REQ,
			       &offset, sizeof(offset), true);
	if (!ret)
		dev_info(boot->client.dev, "sensor hub accepted TMF8701 configuration and factory calibration\n");
	return ret;
}

static int lya_iomcu_configure_light(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	struct {
		__le32 command;
		u8 data[14];
	} __packed offset = { .command = cpu_to_le32(IOMCU_MOTION_OFFSET) };
	int ret;

	ret = lya_iomcu_read_calibration(boot, "huawei,als-offset", 339, "LSENSOR",
				       offset.data, sizeof(offset.data));
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_ALS, IOMCU_CONFIG_REQ,
			       &lya_light_config, sizeof(lya_light_config), true);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_ALS, IOMCU_CONFIG_REQ,
			       &offset, sizeof(offset), false);
	if (!ret)
		dev_info(boot->client.dev, "sensor hub configured APDS9253 with factory calibration\n");
	return ret;
}

static int lya_iomcu_configure_pressure(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	struct {
		__le32 command;
		u8 data[4];
	} offset = { .command = cpu_to_le32(IOMCU_MOTION_OFFSET) };
	int ret;

	ret = lya_iomcu_read_calibration(boot, "huawei,airpress-offset", 332, "AIRDATA",
				       offset.data, sizeof(offset.data));
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_PRESSURE, IOMCU_CONFIG_REQ,
			       &lya_pressure_config, sizeof(lya_pressure_config), true);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_PRESSURE, IOMCU_CONFIG_REQ,
			       &offset, sizeof(offset), false);
	if (!ret)
		dev_info(boot->client.dev, "sensor hub configured BMP380 with factory calibration\n");
	return ret;
}

static int lya_iomcu_configure_magnetometer(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	struct {
		__le32 command;
		u8 data[12];
	} offset = { .command = cpu_to_le32(IOMCU_MOTION_OFFSET) };
	int ret;

	ret = lya_iomcu_read_calibration(boot, "huawei,mag-offset", 233, "msensor",
				       offset.data, sizeof(offset.data));
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_MAG, IOMCU_CONFIG_REQ,
			       &lya_magnetometer_config, sizeof(lya_magnetometer_config), true);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_MAG, IOMCU_CONFIG_REQ,
			       &offset, sizeof(offset), false);
	if (!ret)
		dev_info(boot->client.dev, "sensor hub configured AK09918 with saved calibration\n");
	return ret;
}

static int lya_iomcu_configure_motion(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	static const struct {
		u32 tag;
		u32 command;
		u32 size;
		const char *property;
		unsigned int number;
		const char *name;
	} calibration[] = {
		{ LYA_MOTION_ACCEL, IOMCU_MOTION_OFFSET, 60, "huawei,accel-offset", 307, "gsensor" },
		{ LYA_MOTION_GYRO, IOMCU_MOTION_OFFSET, 72, "huawei,gyro-offset", 341, "GYRO" },
		{ LYA_MOTION_GYRO, IOMCU_GYRO_TEMP_OFFSET, 56, "huawei,gyro-temp-offset", 377, "GYTMP" },
	};
	struct {
		__le32 command;
		u8 data[72];
	} payload;
	int i, ret;

	ret = lya_iomcu_request(boot, tx, LYA_MOTION_ACCEL, IOMCU_CONFIG_REQ,
			       &lya_accel_config, sizeof(lya_accel_config), true);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, LYA_MOTION_GYRO, IOMCU_CONFIG_REQ,
			       &lya_gyro_config, sizeof(lya_gyro_config), true);
	if (ret)
		return ret;

	for (i = 0; i < ARRAY_SIZE(calibration); i++) {
		ret = lya_iomcu_read_calibration(boot, calibration[i].property,
					       calibration[i].number, calibration[i].name,
					       payload.data, calibration[i].size);
		if (ret)
			return ret;
		payload.command = cpu_to_le32(calibration[i].command);
		ret = lya_iomcu_request(boot, tx, calibration[i].tag, IOMCU_CONFIG_REQ,
				       &payload, sizeof(payload.command) + calibration[i].size,
				       false);
		if (ret)
			return ret;
	}
	dev_info(boot->client.dev, "sensor hub configured LSM6DSM and sent factory calibration\n");
	return 0;
}

static u8 lya_motion_handle(struct lya_iomcu_boot *boot, u32 tag)
{
	if (tag == LYA_MOTION_ACCEL || tag == LYA_MOTION_GYRO)
		return tag;
	if (tag == IOMCU_TAG_PS && READ_ONCE(boot->proximity_enabled))
		return LYA_MOTION_PROXIMITY;
	if (tag == IOMCU_TAG_PRESSURE && READ_ONCE(boot->pressure_enabled))
		return LYA_MOTION_PRESSURE;
	if (tag == IOMCU_TAG_MAG && READ_ONCE(boot->magnetometer_enabled))
		return LYA_MOTION_MAGNETOMETER;
	if (boot->step_events_enabled) {
		if (tag == IOMCU_TAG_STEP_COUNTER)
			return LYA_MOTION_STEP_COUNTER;
		if (tag == IOMCU_TAG_STEP_DETECTOR)
			return LYA_MOTION_STEP_DETECTOR;
		if (tag == IOMCU_TAG_SIGNIFICANT)
			return LYA_MOTION_SIGNIFICANT;
	}
	return tag == IOMCU_TAG_ALS && READ_ONCE(boot->light_enabled) ? LYA_MOTION_LIGHT : 0;
}

static u8 lya_motion_firmware_tag(u32 handle)
{
	if (handle == LYA_MOTION_PROXIMITY)
		return IOMCU_TAG_PS;
	if (handle == LYA_MOTION_PRESSURE)
		return IOMCU_TAG_PRESSURE;
	if (handle == LYA_MOTION_MAGNETOMETER)
		return IOMCU_TAG_MAG;
	if (handle == LYA_MOTION_STEP_COUNTER)
		return IOMCU_TAG_STEP_COUNTER;
	if (handle == LYA_MOTION_STEP_DETECTOR)
		return IOMCU_TAG_STEP_DETECTOR;
	if (handle == LYA_MOTION_SIGNIFICANT)
		return IOMCU_TAG_SIGNIFICANT;
	return handle == LYA_MOTION_LIGHT ? IOMCU_TAG_ALS : handle;
}

static bool lya_motion_supported(struct lya_iomcu_boot *boot, u32 handle)
{
	return handle == LYA_MOTION_ACCEL || handle == LYA_MOTION_GYRO ||
	       (handle == LYA_MOTION_LIGHT && boot->light_enabled) ||
	       (handle == LYA_MOTION_PROXIMITY && boot->proximity_enabled) ||
	       (handle == LYA_MOTION_PRESSURE && boot->pressure_enabled) ||
	       (handle == LYA_MOTION_MAGNETOMETER && boot->magnetometer_enabled) ||
	       (boot->step_events_enabled && handle >= LYA_MOTION_STEP_COUNTER &&
		handle <= LYA_MOTION_SENSOR_COUNT);
}

static bool lya_motion_wakes(u32 sensor)
{
	return sensor == LYA_MOTION_PROXIMITY || sensor == LYA_MOTION_SIGNIFICANT;
}

static void lya_motion_report_steps(struct lya_iomcu_boot *boot, const u8 *payload, u16 length)
{
	struct lya_motion_event event = {
		.sensor = LYA_MOTION_STEP_COUNTER,
		.timestamp_ns = ktime_get_boottime_ns(),
	};

	/* Installed EMUI reads flags at byte 8 and the cumulative count at byte 12. */
	if (length < 8)
		return;
	event.xyz[0] = get_unaligned_le32(payload + 4);

	spin_lock(&boot->motion_lock);
	if (kfifo_avail(&boot->motion_events) > 16)
		kfifo_put(&boot->motion_events, event);
	if (get_unaligned_le16(payload) & BIT(0)) {
		event.flush = 1;
		kfifo_put(&boot->motion_events, event);
	}
	spin_unlock(&boot->motion_lock);
	wake_up_interruptible(&boot->motion_wait);
}

static void lya_motion_report(struct lya_iomcu_boot *boot, const u8 *payload, u16 length)
{
	struct lya_motion_event event = { .sensor = boot->motion_tag };
	bool wake_sensor = lya_motion_wakes(event.sensor);
	bool trigger = event.sensor == LYA_MOTION_SIGNIFICANT;
	bool detector = event.sensor == LYA_MOTION_STEP_DETECTOR;
	bool scalar = wake_sensor || detector ||
		event.sensor == LYA_MOTION_LIGHT || event.sensor == LYA_MOTION_PRESSURE;
	s32 default_accuracy = event.sensor == LYA_MOTION_MAGNETOMETER ? 0 : 3;
	bool wake = false;
	u16 flags, count, stride, interval, i;
	s64 now = ktime_get_boottime_ns(), end, step, *last;

	if (!READ_ONCE(boot->motion_period[event.sensor - 1]))
		return;
	if (event.sensor == LYA_MOTION_STEP_COUNTER) {
		lya_motion_report_steps(boot, payload, length);
		return;
	}
	if (length < 16)
		return;

	flags = get_unaligned_le16(payload);
	count = get_unaligned_le16(payload + 2);
	stride = get_unaligned_le16(payload + 4);
	interval = get_unaligned_le16(payload + 6);
	if (count && (stride < (scalar ? 4 : 12) || count > (length - 16) / stride))
		return;

	last = &boot->motion_time[event.sensor - 1];
	end = flags & BIT(1) ? get_unaligned_le64(payload + 8) : now;
	if (end <= 0 || end > now)
		end = now;
	step = interval * NSEC_PER_MSEC;

	spin_lock(&boot->motion_lock);
	/* Event batches can have a zero sample rate or overlap the preceding batch. */
	if (detector && count > 1)
		step = clamp_t(s64, step, 1, max_t(s64, 1, (end - *last) / count));
	event.timestamp_ns = end - (count ? count - 1 : 0) * step;
	for (i = 0; i < count; i++) {
		const u8 *sample = payload + 16 + i * stride;

		if (event.timestamp_ns > *last) {
			event.xyz[0] = get_unaligned_le32(sample);
			if (!scalar) {
				event.xyz[1] = get_unaligned_le32(sample + 4);
				event.xyz[2] = get_unaligned_le32(sample + 8);
				event.accuracy = stride >= 16 ? get_unaligned_le32(sample + 12) : default_accuracy;
			}
			/* Reserve room for flush markers when the reader falls behind. */
			if ((trigger || kfifo_avail(&boot->motion_events) > 16) &&
			    kfifo_put(&boot->motion_events, event))
				wake = wake_sensor;
			*last = event.timestamp_ns;
		}
		event.timestamp_ns += step;
	}
	if (!trigger && flags & BIT(0)) {
		event.flush = 1;
		if (kfifo_put(&boot->motion_events, event))
			wake = wake_sensor;
	}
	spin_unlock(&boot->motion_lock);
	if (wake)
		pm_wakeup_event(boot->client.dev, 1000);
	wake_up_interruptible(&boot->motion_wait);
}

static void lya_motion_ack(struct work_struct *work)
{
	struct lya_iomcu_boot *boot = container_of(work, struct lya_iomcu_boot, motion_ack_work);
	struct {
		__le32 sensor;
		__le32 size;
		__le32 reserved[4];
	} ack;
	unsigned long flags;

	guard(mutex)(&boot->lock);
	spin_lock_irqsave(&boot->motion_lock, flags);
	ack = (typeof(ack)) {
		.sensor = cpu_to_le32(boot->motion_ack_sensor),
		.size = cpu_to_le32(boot->motion_ack_size),
	};
	spin_unlock_irqrestore(&boot->motion_lock, flags);
	if (boot->tx)
		lya_iomcu_request(boot, boot->tx, IOMCU_TAG_SHMEM, IOMCU_SHMEM_ACK,
				  &ack, sizeof(ack), false);
}

static void lya_motion_shmem_receive(struct lya_iomcu_boot *boot, const u32 *frame)
{
	u32 sensor = frame[2], size = frame[3], offset = frame[4], mode = frame[5];
	u8 handle = lya_motion_handle(boot, sensor);
	u8 header[8];
	u32 checksum = 0, i;
	u16 length;

	if (!handle)
		return;
	if (frame[1] >> 16 != 24 || size < 8 || offset > boot->motion_shmem_size ||
	    size > boot->motion_shmem_size - offset || mode > 1) {
		dev_warn_once(boot->client.dev, "invalid sensor hub shared-memory descriptor\n");
		return;
	}

	/* Firmware can reuse the normal slot after the explicit acknowledgement. */
	if (!mode) {
		spin_lock(&boot->motion_lock);
		boot->motion_ack_sensor = sensor;
		boot->motion_ack_size = size;
		spin_unlock(&boot->motion_lock);
	}
	if (size - sizeof(header) <= sizeof(boot->motion_packet)) {
		memcpy_fromio(header, boot->motion_shmem + offset, sizeof(header));
		memcpy_fromio(boot->motion_packet, boot->motion_shmem + offset + sizeof(header),
			      size - sizeof(header));
		if (mode) {
			for (i = 0; i < sizeof(header); i++)
				checksum += header[i];
			for (i = 0; i < size - sizeof(header); i++)
				checksum += boot->motion_packet[i];
		}
		length = get_unaligned_le16(header + 6);
		if ((!mode || checksum == frame[6]) && header[0] == sensor &&
		    header[1] == IOMCU_MOTION_DATA && length <= size - sizeof(header)) {
			boot->motion_tag = handle;
			lya_motion_report(boot, boot->motion_packet, length);
		}
	}
	if (!mode)
		schedule_work(&boot->motion_ack_work);
}

static bool lya_motion_receive(struct lya_iomcu_boot *boot, const u32 *frame)
{
	const u8 *bytes = (const u8 *)frame;
	size_t transfer = LYA_IOMCU_MBOX_WORDS * sizeof(u32), n;

	if (bytes[0] == IOMCU_TAG_SHMEM && bytes[1] == IOMCU_SHMEM_RECEIVE) {
		boot->motion_length = 0;
		lya_motion_shmem_receive(boot, frame);
		return true;
	}

	if (bytes[0] == IOMCU_FRAGMENT) {
		if (!boot->motion_length || bytes[1] != ++boot->motion_sequence) {
			boot->motion_length = 0;
			return true;
		}
		n = min_t(size_t, transfer - 2, boot->motion_length - boot->motion_offset);
		memcpy(boot->motion_packet + boot->motion_offset, bytes + 2, n);
		boot->motion_offset += n;
	} else {
		u8 handle = lya_motion_handle(boot, bytes[0]);

		boot->motion_length = 0;
		if (!handle || bytes[1] != IOMCU_MOTION_DATA)
			return false;

		n = get_unaligned_le16(bytes + 6);
		if (!n || n > sizeof(boot->motion_packet))
			return true;
		boot->motion_tag = handle;
		boot->motion_sequence = bytes[3];
		boot->motion_length = n;
		boot->motion_offset = min_t(size_t, n, transfer - 8);
		memcpy(boot->motion_packet, bytes + 8, boot->motion_offset);
	}

	if (boot->motion_offset == boot->motion_length) {
		lya_motion_report(boot, boot->motion_packet, boot->motion_length);
		boot->motion_length = 0;
	}
	return true;
}

static int lya_motion_configure_steps(struct lya_iomcu_boot *boot, bool enable)
{
	/* The standard pedometer uses a 16-byte app config, with type zero at byte 1. */
	const u8 config[16] = { enable };

	return lya_iomcu_request(boot, boot->tx, IOMCU_TAG_STEP_COUNTER, IOMCU_CONFIG_REQ,
				 config, sizeof(config), false);
}

static void lya_motion_release_wake(struct lya_iomcu_boot *boot)
{
	/* Both sensors share the mailbox wake IRQ, so release it after the last user. */
	if (!boot->motion_period[LYA_MOTION_PROXIMITY - 1] &&
	    !boot->motion_period[LYA_MOTION_SIGNIFICANT - 1])
		lya_iomcu_mailbox_set_wake(boot->tx, false);
}

static int lya_motion_set_stream(struct lya_iomcu_boot *boot, u32 sensor, u32 period)
{
	const struct {
		__le32 period;
		__le32 count;
		u8 mode;
		u8 reserved[3];
	} interval = { .period = cpu_to_le32(period), .count = cpu_to_le32(1) };
	u32 *current_period = &boot->motion_period[sensor - 1];
	u32 previous = *current_period;
	bool wake_sensor = lya_motion_wakes(sensor);
	bool counter = sensor == LYA_MOTION_STEP_COUNTER;
	u8 tag = lya_motion_firmware_tag(sensor);
	int ret, config_ret = 0;

	if (previous == period)
		return 0;
	if (!period) {
		if (counter)
			config_ret = lya_motion_configure_steps(boot, false);
		ret = lya_iomcu_request(boot, boot->tx, tag, IOMCU_MOTION_CLOSE,
				       NULL, 0, false);
		if (!ret) {
			WRITE_ONCE(*current_period, 0);
			if (wake_sensor)
				lya_motion_release_wake(boot);
		}
		return ret ?: config_ret;
	}
	if (!previous) {
		/* The on-change initial state can arrive with the open reply. */
		if (wake_sensor) {
			ret = lya_iomcu_mailbox_set_wake(boot->tx, true);
			if (ret)
				return ret;
		}
		if (wake_sensor || sensor >= LYA_MOTION_STEP_COUNTER)
			WRITE_ONCE(*current_period, period);
		ret = lya_iomcu_request(boot, boot->tx, tag, IOMCU_MOTION_OPEN,
				       NULL, 0, false);
		if (ret) {
			WRITE_ONCE(*current_period, 0);
			if (wake_sensor)
				lya_motion_release_wake(boot);
			return ret;
		}
	}
	ret = lya_iomcu_request(boot, boot->tx, tag, IOMCU_MOTION_INTERVAL,
			       &interval, sizeof(interval), false);
	if (!ret && counter)
		ret = lya_motion_configure_steps(boot, true);
	if (!ret)
		WRITE_ONCE(*current_period, period);
	else if (!previous) {
		WRITE_ONCE(*current_period, 0);
		lya_iomcu_request(boot, boot->tx, tag, IOMCU_MOTION_CLOSE, NULL, 0, false);
		if (wake_sensor)
			lya_motion_release_wake(boot);
	}
	return ret;
}

static int lya_motion_open(struct inode *inode, struct file *file)
{
	struct lya_iomcu_boot *boot = container_of(file->private_data,
						 struct lya_iomcu_boot, motion);

	guard(mutex)(&boot->lock);
	if (boot->motion_opened)
		return -EBUSY;
	boot->motion_opened = true;
	file->private_data = boot;
	return stream_open(inode, file);
}

static int lya_motion_release(struct inode *inode, struct file *file)
{
	struct lya_iomcu_boot *boot = file->private_data;
	unsigned long flags;
	u32 sensor;

	guard(mutex)(&boot->lock);
	for (sensor = LYA_MOTION_ACCEL; sensor <= LYA_MOTION_SENSOR_COUNT; sensor++)
		lya_motion_set_stream(boot, sensor, 0);
	spin_lock_irqsave(&boot->motion_lock, flags);
	kfifo_reset(&boot->motion_events);
	spin_unlock_irqrestore(&boot->motion_lock, flags);
	boot->motion_opened = false;
	return 0;
}

static long lya_motion_ioctl(struct file *file, unsigned int cmd, unsigned long arg)
{
	struct lya_iomcu_boot *boot = file->private_data;
	const __le32 flush = cpu_to_le32(IOMCU_MOTION_FLUSH);
	struct lya_motion_stream stream;
	u32 sensor;
	int ret;

	guard(mutex)(&boot->lock);
	switch (cmd) {
	case LYA_MOTION_GET_LIGHT:
		return put_user((u32)boot->light_enabled, (u32 __user *)arg);
	case LYA_MOTION_GET_PROXIMITY:
		return put_user((u32)boot->proximity_enabled, (u32 __user *)arg);
	case LYA_MOTION_GET_PRESSURE:
		return put_user((u32)boot->pressure_enabled, (u32 __user *)arg);
	case LYA_MOTION_GET_MAGNETOMETER:
		return put_user((u32)boot->magnetometer_enabled, (u32 __user *)arg);
	case LYA_MOTION_GET_STEP_EVENTS:
		return put_user((u32)boot->step_events_enabled, (u32 __user *)arg);
	case LYA_MOTION_SET_STREAM:
		if (copy_from_user(&stream, (void __user *)arg, sizeof(stream)))
			return -EFAULT;
		if (!lya_motion_supported(boot, stream.sensor))
			return -EINVAL;
		if (stream.period_ms) {
			u32 minimum = stream.sensor == LYA_MOTION_LIGHT ? LYA_LIGHT_MIN_PERIOD_MS : 2;
			u32 maximum = stream.sensor == LYA_MOTION_LIGHT ? LYA_LIGHT_MAX_PERIOD_MS : 200;

			if (stream.sensor == LYA_MOTION_PROXIMITY) {
				minimum = LYA_PROXIMITY_MIN_PERIOD_MS;
				maximum = LYA_PROXIMITY_MAX_PERIOD_MS;
			}
			if (stream.sensor == LYA_MOTION_PRESSURE) {
				minimum = LYA_PRESSURE_MIN_PERIOD_MS;
				maximum = LYA_PRESSURE_MAX_PERIOD_MS;
			}
			if (stream.sensor == LYA_MOTION_MAGNETOMETER) {
				minimum = LYA_MAGNETOMETER_MIN_PERIOD_MS;
				maximum = LYA_MAGNETOMETER_MAX_PERIOD_MS;
			}
			if (stream.sensor == LYA_MOTION_STEP_COUNTER) {
				minimum = 1;
				maximum = LYA_STEP_COUNTER_MAX_PERIOD_MS;
			}
			if (stream.period_ms < minimum || stream.period_ms > maximum)
				return -EINVAL;
		}
		return lya_motion_set_stream(boot, stream.sensor, stream.period_ms);
	case LYA_MOTION_FLUSH:
		if (get_user(sensor, (u32 __user *)arg))
			return -EFAULT;
		if (!lya_motion_supported(boot, sensor) || sensor == LYA_MOTION_SIGNIFICANT ||
		    !boot->motion_period[sensor - 1])
			return -EINVAL;
		ret = lya_iomcu_request(boot, boot->tx, lya_motion_firmware_tag(sensor), IOMCU_CONFIG_REQ,
					&flush, sizeof(flush), false);
		return !ret && sensor == LYA_MOTION_STEP_COUNTER ?
			lya_motion_configure_steps(boot, true) : ret;
	default:
		return -ENOTTY;
	}
}

static ssize_t lya_motion_read(struct file *file, char __user *data,
			       size_t size, loff_t *pos)
{
	struct lya_iomcu_boot *boot = file->private_data;
	struct lya_motion_event event;
	int ret;

	if (!size)
		return 0;
	if (size < sizeof(event))
		return -EINVAL;
	while (!kfifo_out_spinlocked(&boot->motion_events, &event, 1, &boot->motion_lock)) {
		if (file->f_flags & O_NONBLOCK)
			return -EAGAIN;
		ret = wait_event_interruptible(boot->motion_wait,
			!kfifo_is_empty_spinlocked(&boot->motion_events, &boot->motion_lock));
		if (ret)
			return ret;
	}
	return copy_to_user(data, &event, sizeof(event)) ? -EFAULT : sizeof(event);
}

static const struct file_operations lya_motion_fops = {
	.owner = THIS_MODULE,
	.open = lya_motion_open,
	.release = lya_motion_release,
	.read = lya_motion_read,
	.unlocked_ioctl = lya_motion_ioctl,
	.compat_ioctl = compat_ptr_ioctl,
};
