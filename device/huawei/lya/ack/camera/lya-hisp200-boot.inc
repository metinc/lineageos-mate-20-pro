// SPDX-License-Identifier: GPL-2.0-only

#define HISP200_CORE_POWER BIT(24)
#define HISP200_ATF_NONSEC 0xc500ab26
#define HISP200_ATF_RELEASE 0xc500ab27
#define HISP200_CORE_CGR 0x20010
#define HISP200_SMMU_CLOCK BIT(22)
#define HISP200_CVDR_CLOCKS (BIT(18) | BIT(5))
#define HISP200_SUBCTRL_REMAP 0x1e3040
#define HISP200_REMAP_ENABLE BIT(31)
#define HISP200_MBOX_CRASH 0xffffff02
#define HISP200_FW_CHANNEL_TIMEOUT_MS 10000
#define HISP200_TRACE_RESET BIT(11)

/* EMUI 9 Kirin 980 QoS values for the ISP service target in VIVOBUS. */
static const struct {
	u16 offset, value;
} hisp200_noc_settings[] = {
	{ 0x00c, 1 }, { 0x018, 1 }, { 0x08c, 1 }, { 0x098, 1 },
	{ 0x118, 1 }, { 0x198, 1 }, { 0x20c, 1 }, { 0x218, 1 },
	{ 0x28c, 1 }, { 0x298, 1 }, { 0x108, 0x303 }, { 0x10c, 0 },
	{ 0x188, 0x303 }, { 0x18c, 0 }, { 0x010, 0x1000 }, { 0x014, 0x20 },
	{ 0x090, 0x1000 }, { 0x094, 0x20 }, { 0x110, 0x1000 }, { 0x114, 0x20 },
	{ 0x190, 0x1000 }, { 0x194, 0x20 }, { 0x210, 0x1000 }, { 0x214, 0x20 },
	{ 0x290, 0x1000 }, { 0x294, 0x20 },
};

/* Nonsecure SMMU/CVDR initialization of the installed LYA kernel. */
static const struct {
	u32 offset, value;
} hisp200_core_settings[] = {
	{ 0x22000, 0x0b0b4001 }, { 0x2e000, 0x0b132201 },
	{ 0x2200c, 0xf8765432 }, { 0x22010, 0xf8122334 },
	{ 0x2e00c, 0xd0765432 }, { 0x2e010, 0xd0122334 },
	{ 0x2ea30, 0x20000 }, { 0x2e0c8, 0x20000 }, { 0x2e0d8, 0x20000 },
	{ 0x2e1b8, 0 }, { 0x2ea10, 0x80060100 }, { 0x2ea18, 0x0f001111 },
	{ 0x183190, 0x00026e10 }, { 0x183194, 0x0000021f },
	{ 0x183198, 0x00027210 }, { 0x18319c, 0x0000024e },
};

enum hisp200_trial_mode {
	HISP200_TRIAL_BOOT,
	HISP200_TRIAL_ROUTE_VALIDATION,
	HISP200_TRIAL_REAR_SENSOR,
	HISP200_TRIAL_FRONT_SENSOR,
	HISP200_TRIAL_ACQUIRE,
	HISP200_TRIAL_CONFIGURE,
	HISP200_TRIAL_PREVIEW,
	HISP200_TRIAL_FRONT_PREVIEW,
	HISP200_TRIAL_WIDE_PREVIEW,
	HISP200_TRIAL_TELE_PREVIEW,
};

struct lya_camera_capture;

#ifdef LYA_HISP200_VIDEO
static int lya_camera_consumed_frame(struct lya_camera_capture *capture,
				     const u8 *source, u32 stride, u64 timestamp);
#endif

static enum lya_hisp200_camera_id hisp200_trial_camera(enum hisp200_trial_mode mode)
{
	switch (mode) {
	case HISP200_TRIAL_FRONT_SENSOR:
	case HISP200_TRIAL_FRONT_PREVIEW:
		return HISP200_IMX576;
	case HISP200_TRIAL_WIDE_PREVIEW:
		return HISP200_IMX350;
	case HISP200_TRIAL_TELE_PREVIEW:
		return HISP200_OV08A10;
	default:
		return HISP200_IMX600;
	}
}

static bool hisp200_trial_uses_preview(enum hisp200_trial_mode mode)
{
	return mode == HISP200_TRIAL_PREVIEW || mode == HISP200_TRIAL_FRONT_PREVIEW ||
	       mode == HISP200_TRIAL_WIDE_PREVIEW || mode == HISP200_TRIAL_TELE_PREVIEW;
}

static bool hisp200_trial_uses_tuning(enum hisp200_trial_mode mode)
{
	return mode == HISP200_TRIAL_CONFIGURE || hisp200_trial_uses_preview(mode);
}

static bool hisp200_trial_uses_pools(enum hisp200_trial_mode mode)
{
	return mode == HISP200_TRIAL_ACQUIRE || hisp200_trial_uses_tuning(mode);
}

static bool hisp200_trial_uses_sensor(enum hisp200_trial_mode mode)
{
	return mode == HISP200_TRIAL_FRONT_SENSOR || mode == HISP200_TRIAL_REAR_SENSOR ||
	       hisp200_trial_uses_pools(mode);
}

struct hisp200_boot_trial {
	struct lya_hisp200_memory *memory;
	u32 noc_before[ARRAY_SIZE(hisp200_noc_settings)];
	bool noc_changed;
	bool release_attempted;
	bool i2c_clock_changed;
	u16 i2c_gate_before;
	u16 i2c_div_before;
	size_t preview_bytes;
	struct lya_camera_capture *capture;
	enum hisp200_trial_mode mode;
};

#define HISP200_I2C_CLOCK_AND	BIT(4)
#define HISP200_I2C_CLOCK_DIV	GENMASK(10, 7)
#define HISP200_I2C_CLOCK_LEAF	BIT(26)
#define HISP200_I2C_CLOCK_MUX	BIT(2)
#define HISP200_I2C_MEDIA_LEAF	BIT(9)

static int hisp200_sensor_i2c_clock_on(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	void __iomem *crg = p->pericrg;
	int ret;

	/* The shared PPLL0 / 5 branch is already used by the touch clocks. */
	if (!(readl(crg + 0x100) & BIT(0)) || !(readl(crg + 0x0f8) & BIT(10)) ||
	    hisp200_wait_gates(crg + 0x038, HISP200_I2C_CLOCK_LEAF, false))
		return -EBUSY;
	boot->i2c_gate_before = readl(crg + 0x0f8) & HISP200_I2C_CLOCK_AND;
	boot->i2c_div_before = readl(crg + 0x0b8) & HISP200_I2C_CLOCK_DIV;
	boot->i2c_clock_changed = true;
	/* 332 MHz / 3, the 110.667 MHz parent used during stock preview. */
	writel((HISP200_I2C_CLOCK_DIV << 16) | (2 << 7), crg + 0x0b8);
	writel((HISP200_I2C_CLOCK_AND << 16) | HISP200_I2C_CLOCK_AND, crg + 0x0f8);
	writel(HISP200_I2C_CLOCK_LEAF, crg + 0x030);
	ret = hisp200_wait_gates(crg + 0x038, HISP200_I2C_CLOCK_LEAF, true);
	if (ret)
		return ret;
	writel((HISP200_I2C_CLOCK_MUX << 16) | HISP200_I2C_CLOCK_MUX, p->media + 0x078);
	if ((readl(crg + 0x0b8) & HISP200_I2C_CLOCK_DIV) != (2 << 7) ||
	    !(readl(crg + 0x0f8) & HISP200_I2C_CLOCK_AND) ||
	    !(readl(p->media + 0x078) & HISP200_I2C_CLOCK_MUX))
		return -EIO;
	return 0;
}

static int hisp200_sensor_i2c_clock_restore(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	void __iomem *crg = p->pericrg;
	u32 media_before;
	int ret;

	if (!boot->i2c_clock_changed)
		return 0;
	media_before = readl(p->media + 0x00c);
	/* Settle the MEDIA1 leaf on its idle TCXO path before removing the parent. */
	writel(HISP200_I2C_CLOCK_MUX << 16, p->media + 0x078);
	if (readl(p->media + 0x078) & HISP200_I2C_CLOCK_MUX)
		return -EIO;
	writel(HISP200_I2C_MEDIA_LEAF, p->media + 0x004);
	ret = hisp200_wait_gates(p->media + 0x008, HISP200_I2C_MEDIA_LEAF, false);
	dev_info(p->dev, "HISP200 sensor I2C leaf before=%08x after=%08x ret=%d\n",
		 media_before, readl(p->media + 0x00c), ret);
	if (ret)
		return ret;
	writel(HISP200_I2C_CLOCK_LEAF, crg + 0x034);
	ret = hisp200_wait_gates(crg + 0x038, HISP200_I2C_CLOCK_LEAF, false);
	if (ret)
		return ret;
	writel((HISP200_I2C_CLOCK_AND << 16) | boot->i2c_gate_before, crg + 0x0f8);
	writel((HISP200_I2C_CLOCK_DIV << 16) | boot->i2c_div_before, crg + 0x0b8);
	if ((readl(crg + 0x0f8) & HISP200_I2C_CLOCK_AND) != boot->i2c_gate_before ||
	    (readl(crg + 0x0b8) & HISP200_I2C_CLOCK_DIV) != boot->i2c_div_before ||
	    (readl(p->media + 0x078) & HISP200_I2C_CLOCK_MUX))
		return -EIO;
	return 0;
}

static void hisp200_free_boot_log(void *buf)
{
	vfree(buf);
}

static int hisp200_alloc_boot_log(struct lya_dss_power *p)
{
	void *buf = vzalloc(HISP200_RDR_BYTES);
	int ret;

	if (!buf)
		return -ENOMEM;
	ret = devm_add_action_or_reset(p->dev, hisp200_free_boot_log, buf);
	if (!ret)
		p->isp_boot_log = buf;
	return ret;
}

static void hisp200_snapshot_boot_log(struct lya_dss_power *p, struct lya_hisp200_memory *mem)
{
	const u8 *params = mem->regions[HISP200_REMAP].cpu + HISP200_BOOTWARE_BYTES;

	dma_rmb();
	memcpy(p->isp_boot_log, mem->regions[HISP200_RDR].cpu, HISP200_RDR_BYTES);
	p->isp_boot_log_valid = true;
	dev_info(p->dev, "HISP200 firmware log flush=%u header=%u write=%u exception=%#x\n",
		 get_unaligned_le32(params + 84), get_unaligned_le32(params + 88),
		 get_unaligned_le32(params + 92), get_unaligned_le32(params + 164));
}

static int hisp200_firmware_release(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	const u32 required = HISP200_CORE_POWER | HISP200_TOP_POWER | HISP200_MEDIA1_POWER;
	struct lya_hisp200_memory *mem = boot->memory;
	u32 remap, cgr, actual;
	unsigned int i;
	int ret;

	if ((readl(p->pericrg + 0x158) & required) != required)
		return -EIO;
	for (i = 0; i < ARRAY_SIZE(hisp200_noc_settings); i++) {
		void __iomem *reg = p->isp_noc + hisp200_noc_settings[i].offset;

		boot->noc_before[i] = readl(reg);
		writel(hisp200_noc_settings[i].value, reg);
	}
	boot->noc_changed = true;
	ret = hisp200_atf(p, HISP200_ATF_NONSEC, 0, false);
	if (ret)
		return ret;
	/* Both Huawei drivers use the CGR RMW value to issue commands. Their
	 * startup sequences proceed without a clock-gate mirror check.
	 */
	cgr = readl(p->isp_core + HISP200_CORE_CGR);
	writel(cgr | HISP200_SMMU_CLOCK, p->isp_core + HISP200_CORE_CGR);
	writel(0xf, p->isp_core + 0x2ece4);
	writel(0xf, p->isp_core + 0x2ec44);
	cgr = readl(p->isp_core + HISP200_CORE_CGR);
	writel(cgr | HISP200_CVDR_CLOCKS, p->isp_core + HISP200_CORE_CGR);
	dev_info(p->dev, "HISP200 firmware clock commands issued read=%#x\n",
		 readl(p->isp_core + HISP200_CORE_CGR));
	for (i = 0; i < ARRAY_SIZE(hisp200_core_settings); i++)
		writel(hisp200_core_settings[i].value, p->isp_core + hisp200_core_settings[i].offset);
	remap = HISP200_REMAP_ENABLE | (mem->regions[HISP200_REMAP].dma >> 16);
	writel(remap, p->isp_core + HISP200_SUBCTRL_REMAP);
	actual = readl(p->isp_core + HISP200_SUBCTRL_REMAP);
	if (actual != remap) {
		dev_err(p->dev, "HISP200 firmware remap write=%#x read=%#x\n", remap, actual);
		return -EIO;
	}
	dma_wmb();
	mem->table->published = true;
	boot->release_attempted = true;
	ret = hisp200_atf(p, HISP200_ATF_RELEASE, 0, false);
	dev_info(p->dev, "HISP200 firmware reset release ret=%d remap=%#x\n", ret, remap);
	return ret;
}

static int hisp200_firmware_wait(struct lya_dss_power *p, struct hisp200_boot_trial *boot,
				struct lya_hisp200_probe_result *probe,
				enum lya_hisp200_camera_command command,
				u32 subcommand,
				struct lya_hisp200_preview_result *preview)
{
	const u8 *params = boot->memory->regions[HISP200_REMAP].cpu + HISP200_BOOTWARE_BYTES;
	unsigned int timeout = (probe || preview) ? 1000 : HISP200_FW_CHANNEL_TIMEOUT_MS;
	unsigned long deadline;
	u32 message = 0;
	unsigned int received = 0;
	int ret;

	/* A cold calibrated acquire can read the 16 KiB module EEPROM one byte at a time. */
	if (command == HISP200_CAMERA_ACQUIRE && hisp200_trial_uses_tuning(boot->mode))
		timeout = 9000;
	deadline = jiffies + msecs_to_jiffies(timeout);

	do {
		ret = lya_hisp200_mailbox_receive(p->ipc, &message);
		if (!ret) {
			received++;
			if (message == HISP200_MBOX_CRASH) {
				ret = -EIO;
				break;
			}
		} else if (ret != -EAGAIN) {
			break;
		}
		if (preview && command == HISP200_CAMERA_STREAM_ON)
			ret = lya_hisp200_memory_poll_hotplug(boot->memory, preview, probe);
		else if (preview)
			ret = lya_hisp200_memory_poll_preview(boot->memory, preview);
		else if (command)
			ret = lya_hisp200_memory_poll_camera_reply(boot->memory, command, subcommand, probe);
		else if (probe)
			ret = lya_hisp200_memory_poll_capability_probe(boot->memory, probe);
		else
			ret = lya_hisp200_memory_poll_ready(boot->memory);
		if (ret != -EAGAIN)
			break;
		usleep_range(1000, 2000);
	} while (time_before(jiffies, deadline));

	if (ret == -EAGAIN)
		ret = -ETIMEDOUT;
	dma_rmb();
	if (preview) {
		if (!preview->frame_number || ret)
			dev_info(p->dev, "HISP200 preview wait ret=%d on=%u/%d frame=%u/%d mailbox_count=%u source=%u\n",
				 ret, preview->have_stream, preview->stream.status, preview->have_frame,
				 preview->status, received, preview->stream.endpoint);
	} else if (command)
		dev_info(p->dev,
			 "HISP200 camera command=%#x reply ret=%d status=%d name=%s mailbox_count=%u source=%u\n",
			 command, ret, probe->status, probe->sensor, received, probe->endpoint);
	else if (probe)
		dev_info(p->dev,
			 "HISP200 firmware capability wait ret=%d status=%d mailbox_count=%u last=%#x source=%u\n",
			 ret, probe->status, received, message, probe->endpoint);
	else
		dev_info(p->dev, "HISP200 firmware wait ret=%d bw=%#x fw=%#x mailbox_count=%u last=%#x\n",
			 ret, get_unaligned_le32(params + 96), get_unaligned_le32(params + 100),
			 received, message);
	return ret;
}

static int hisp200_firmware_camera_command(struct lya_dss_power *p, struct hisp200_boot_trial *boot,
					   enum lya_hisp200_camera_command command,
					   const char *sensor, struct lya_hisp200_probe_result *reply)
{
	int ret;

	ret = lya_hisp200_memory_send_camera_command(boot->memory, command, sensor);
	if (!ret)
		ret = lya_hisp200_mailbox_kick_tx(p->ipc);
	if (!ret)
		ret = hisp200_firmware_wait(p, boot, reply, command, HISP200_USECASE_INITIAL, NULL);
	return ret ?: (reply->status ? -EREMOTEIO : 0);
}

/* Only the paired wide session dispatches commands to a second camera ID. */
static int hisp200_firmware_primary_command(struct lya_dss_power *p, struct hisp200_boot_trial *boot,
					   enum lya_hisp200_camera_command command,
					   const char *sensor, struct lya_hisp200_probe_result *reply)
{
	struct lya_hisp200_memory *mem = boot->memory;
	u32 camera = mem->camera_id;
	int ret;

	mem->camera_id = HISP200_IMX600;
	ret = hisp200_firmware_camera_command(p, boot, command, sensor, reply);
	mem->camera_id = camera;
	return ret;
}

static int hisp200_firmware_select_preview(struct lya_dss_power *p,
					   struct hisp200_boot_trial *boot, u32 camera)
{
	struct lya_hisp200_probe_result reply = {};
	int ret = lya_hisp200_memory_select_preview(boot->memory, camera);

	if (!ret)
		ret = lya_hisp200_mailbox_kick_tx(p->ipc);
	if (!ret)
		ret = hisp200_firmware_wait(p, boot, &reply, HISP200_CAMERA_EXTEND_SET,
					   HISP200_SELECT_PREVIEW, NULL);
	return ret ?: (reply.status ? -EREMOTEIO : 0);
}

static int hisp200_firmware_request_primary(struct lya_hisp200_memory *mem, u32 frame_number,
					  bool stats_only)
{
	u32 camera = mem->camera_id;
	int ret;

	mem->camera_id = HISP200_IMX600;
	ret = lya_hisp200_memory_request_preview(mem, frame_number, stats_only);
	mem->camera_id = camera;
	return ret;
}

static int hisp200_firmware_next_frame(struct lya_dss_power *p, struct hisp200_boot_trial *boot,
				       struct lya_hisp200_preview_result *frame)
{
	int ret;

	frame->frame_number++;
	frame->have_frame = false;
	ret = 0;
	if (boot->memory->wide_pair)
		ret = hisp200_firmware_request_primary(boot->memory, frame->frame_number, true);
	if (!ret)
		ret = lya_hisp200_memory_request_preview(boot->memory, frame->frame_number, false);
	if (!ret)
		ret = lya_hisp200_mailbox_kick_tx(p->ipc);
	if (!ret)
		ret = hisp200_firmware_wait(p, boot, NULL, 0, 0, frame);
	return ret;
}

enum { HISP200_SETTLING_FRAMES = 7 };

static int hisp200_firmware_prime_primary(struct lya_dss_power *p,
					  struct hisp200_boot_trial *boot)
{
	struct lya_hisp200_memory *mem = boot->memory;
	struct lya_hisp200_preview_result frame = {};
	u32 camera = mem->camera_id;
	int ret;

	/* Start ordinary main preview before attaching the linked ultra-wide sensor. */
	mem->camera_id = HISP200_IMX600;
	ret = lya_hisp200_memory_send_preview(mem);
	while (!ret) {
		ret = lya_hisp200_mailbox_kick_tx(p->ipc);
		if (!ret)
			ret = hisp200_firmware_wait(p, boot, NULL, 0, 0, &frame);
		if (ret || frame.frame_number == HISP200_SETTLING_FRAMES)
			break;
		frame.frame_number++;
		frame.have_frame = false;
		ret = lya_hisp200_memory_request_preview(mem, frame.frame_number, false);
	}
	mem->camera_id = camera;
	if (ret)
		return ret;
	ret = lya_hisp200_preview_size(&frame);
	dev_info(p->dev, "HISP200 paired primary preview frame=%u status=%d bytes=%d\n",
		 frame.frame_number, frame.status, ret);
	return ret < 0 ? ret : 0;
}

static int hisp200_firmware_configure(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	struct lya_hisp200_probe_result reply = {};
	enum lya_hisp200_camera_id camera = hisp200_trial_camera(boot->mode);
	int ret;

	if (boot->memory->wide_pair) {
		/* First initialize and stream the stock single-master use case. */
		ret = hisp200_firmware_primary_command(p, boot, HISP200_CAMERA_EXTEND_SET,
						      NULL, &reply);
		if (!ret)
			ret = hisp200_firmware_primary_command(p, boot, HISP200_CAMERA_CONNECT,
							      NULL, &reply);
		if (!ret)
			ret = hisp200_firmware_select_preview(p, boot, HISP200_IMX600);
		if (!ret)
			ret = hisp200_firmware_primary_command(p, boot, HISP200_CAMERA_USECASE,
							      NULL, &reply);
		if (ret || reply.width != 3648 || reply.height != 2736)
			return ret ?: -EPROTO;
		ret = hisp200_firmware_prime_primary(p, boot);
		if (ret)
			return ret;
	}
	ret = hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_EXTEND_SET, NULL, &reply);
	if (ret)
		return ret;
	if (hisp200_trial_uses_preview(boot->mode)) {
		ret = hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_CONNECT, NULL, &reply);
		if (!ret && !boot->memory->wide_pair)
			ret = hisp200_firmware_select_preview(p, boot, boot->memory->camera_id);
		if (ret)
			return ret;
	}
	ret = hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_USECASE, NULL, &reply);
	if (ret)
		return ret;
	dev_info(p->dev, "HISP200 camera %u usecase sensor output=%ux%u\n",
		 camera, reply.width, reply.height);
	switch (camera) {
	case HISP200_IMX576:
		return reply.width == 2816 && reply.height == 2112 ? 0 : -EPROTO;
	case HISP200_IMX350:
		return reply.width == 5120 && reply.height == 3840 ? 0 : -EPROTO;
	case HISP200_OV08A10:
		return reply.width == 3264 && reply.height == 2448 ? 0 : -EPROTO;
	default:
		return reply.width == 3648 && reply.height == 2736 ? 0 : -EPROTO;
	}
}

static int hisp200_firmware_start_wide(struct lya_dss_power *p, struct hisp200_boot_trial *boot,
				       struct lya_hisp200_preview_result *wide)
{
	struct lya_hisp200_memory *mem = boot->memory;
	struct lya_hisp200_preview_result primary = {
		.camera_id = HISP200_IMX600,
		.frame_number = HISP200_SETTLING_FRAMES + 1,
		.have_stream = true,
	};
	unsigned long deadline = jiffies + msecs_to_jiffies(1000);
	int ret;

	ret = lya_hisp200_memory_send_camera_command(mem, HISP200_CAMERA_STREAM_ON, NULL);
	if (!ret)
		ret = hisp200_firmware_request_primary(mem, primary.frame_number, false);
	if (!ret)
		ret = lya_hisp200_mailbox_kick_tx(p->ipc);
	while (!ret && time_before(jiffies, deadline)) {
		/* The firmware switches the sensors at a main preview frame boundary. */
		ret = hisp200_firmware_wait(p, boot, &wide->stream, HISP200_CAMERA_STREAM_ON,
					   0, &primary);
		if (ret)
			return ret;
		if (wide->stream.status)
			return -EREMOTEIO;
		if (!primary.have_frame)
			continue;
		if (wide->stream.endpoint) {
			/* Only one sensor writes the shared preview buffer at a time. */
			wide->frame_number = primary.frame_number + 1;
			wide->have_stream = true;
			dev_info(p->dev, "HISP200 wide stream-on after primary frame %u\n",
				 primary.frame_number);
			return 0;
		}
		primary.frame_number++;
		primary.have_frame = false;
		ret = hisp200_firmware_request_primary(mem, primary.frame_number, false);
		if (!ret)
			ret = lya_hisp200_mailbox_kick_tx(p->ipc);
	}
	return ret ?: -ETIMEDOUT;
}

static int hisp200_firmware_preview(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	struct lya_hisp200_preview_result frame = {};
	struct lya_hisp200_probe_result stop = {};
	u32 first_frame;
	int ret, bytes = 0;

	if (boot->memory->wide_pair) {
		ret = hisp200_firmware_start_wide(p, boot, &frame);
		if (!ret)
			ret = hisp200_firmware_select_preview(p, boot, HISP200_IMX350);
		if (!ret)
			ret = hisp200_firmware_request_primary(boot->memory, frame.frame_number, true);
		if (!ret)
			ret = lya_hisp200_memory_request_preview(boot->memory, frame.frame_number, false);
	} else {
		ret = lya_hisp200_memory_send_preview(boot->memory);
	}
	first_frame = frame.frame_number;
	if (!ret)
		ret = lya_hisp200_mailbox_kick_tx(p->ipc);
	if (ret)
		return -EIO;
	ret = hisp200_firmware_wait(p, boot, NULL, 0, 0, &frame);
	if (ret == -EIO || !frame.have_stream)
		return ret ?: -EIO;
	if (frame.stream.status)
		return -EIO;
	/* Settle optical exposure before passing any frames to the capture queue. */
	if (boot->mode == HISP200_TRIAL_WIDE_PREVIEW ||
	    boot->mode == HISP200_TRIAL_TELE_PREVIEW ||
	    (!boot->capture && boot->mode == HISP200_TRIAL_FRONT_PREVIEW)) {
		while (!ret && frame.frame_number < first_frame + HISP200_SETTLING_FRAMES)
			ret = hisp200_firmware_next_frame(p, boot, &frame);
	}
#ifdef LYA_HISP200_VIDEO
	while (!ret && boot->capture) {
		const u8 *data = boot->memory->regions[HISP200_PREVIEW].cpu;

		bytes = lya_hisp200_preview_size(&frame);
		if (bytes < 0) {
			ret = bytes;
			break;
		}
		dma_rmb();
		ret = lya_camera_consumed_frame(boot->capture, data,
					       frame.stride ?: frame.width, ktime_get_ns());
		if (ret)
			break;
		ret = hisp200_firmware_next_frame(p, boot, &frame);
	}
#endif
	if (hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_STREAM_OFF, NULL, &stop))
		return -EIO;
	if (boot->memory->wide_pair &&
	    hisp200_firmware_primary_command(p, boot, HISP200_CAMERA_STREAM_OFF, NULL, &stop))
		return -EIO;

	dev_info(p->dev, "HISP200 preview layout address=%#x dimensions=%ux%u stride=%u format=%u valid=%u\n",
		 frame.address, frame.width, frame.height, frame.stride, frame.format, frame.valid);
	if (ret)
		return ret;
	bytes = lya_hisp200_preview_size(&frame);
	if (bytes < 0)
		return bytes;
	boot->preview_bytes = bytes;
	return 0;
}

static int hisp200_firmware_acquire_release(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	/* The capability command opens the sensor and belongs to a separate trial. */
	static const char *const sensors[HISP200_CAMERA_COUNT] = {
		[HISP200_IMX600] = "IMX600DUALHYBRID_LITEON",
		[HISP200_IMX576] = "IMX576_LITEON",
		[HISP200_IMX350] = "IMX600DUALHYBRID_LITEON",
		[HISP200_OV08A10] = "OV08A10_LITEON",
	};
	const char *sensor = sensors[hisp200_trial_camera(boot->mode)];
	struct lya_hisp200_probe_result reply = {};
	int ret, release;

	ret = hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_POOL_INIT, NULL, &reply);
	if (ret)
		return ret;
	ret = hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_MAP, NULL, &reply);
	if (ret)
		return ret;
	if (boot->memory->wide_pair) {
		ret = hisp200_firmware_primary_command(p, boot, HISP200_CAMERA_ACQUIRE,
						      sensors[HISP200_IMX600], &reply);
		if (ret)
			return ret;
		if (strcmp(sensors[HISP200_IMX600], reply.sensor))
			return -EIO;
	}
	ret = hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_ACQUIRE, sensor, &reply);
	if (ret)
		return ret;
	if (strcmp(sensor, reply.sensor))
		ret = -ENODEV;
	else if (hisp200_trial_uses_tuning(boot->mode))
		ret = hisp200_firmware_configure(p, boot);
	if (!ret && hisp200_trial_uses_preview(boot->mode))
		ret = hisp200_firmware_preview(p, boot);
	if (ret == -ETIMEDOUT || ret == -EIO)
		return ret;

	memset(&reply, 0, sizeof(reply));
	/* Both diagnostics retire mappings after a guarded reset. */
	release = hisp200_firmware_camera_command(p, boot, HISP200_CAMERA_RELEASE, NULL, &reply);
	if (!release && boot->memory->wide_pair)
		release = hisp200_firmware_primary_command(p, boot, HISP200_CAMERA_RELEASE, NULL, &reply);
	return ret ?: release;
}

static int hisp200_firmware_probe_capability(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	struct lya_hisp200_probe_result probe = {};
	enum lya_hisp200_sensor_probe sensor = HISP200_VALIDATE_ROUTE;
	const char *name = NULL;
	int ret;

	if (boot->mode == HISP200_TRIAL_FRONT_SENSOR) {
		sensor = HISP200_PROBE_IMX576;
		name = "IMX576";
	} else if (boot->mode == HISP200_TRIAL_REAR_SENSOR) {
		sensor = HISP200_PROBE_IMX600;
		name = "IMX600";
	}
	ret = lya_hisp200_memory_send_capability_probe(boot->memory, sensor);
	if (ret)
		return ret;
	ret = lya_hisp200_mailbox_kick_tx(p->ipc);
	dev_info(p->dev, "HISP200 firmware capability kick ret=%d\n", ret);
	if (ret)
		return ret;
	ret = hisp200_firmware_wait(p, boot, &probe, 0, 0, NULL);
	if (ret)
		return ret;
	if (name) {
		dev_info(p->dev, "HISP200 %s sensor status=%d name=%s version=%#x\n",
			 sensor == HISP200_PROBE_IMX576 ? "front" : "rear",
			 probe.status, probe.sensor, probe.version);
		if (probe.status || strncmp(probe.sensor, name, strlen(name)))
			return -ENODEV;
		return 0;
	}
	/* Installed firmware returns -3 for an invalid I2C index. */
	return probe.status == -3 ? 0 : -EPROTO;
}

static int hisp200_firmware_run_camera_trial(struct lya_dss_power *p,
					    struct hisp200_boot_trial *boot)
{
	int ret;

	if (boot->mode == HISP200_TRIAL_BOOT)
		return 0;
	if (!hisp200_trial_uses_pools(boot->mode))
		return hisp200_firmware_probe_capability(p, boot);

	ret = hisp200_firmware_acquire_release(p, boot);
	/* The ISP flushes its RDR log asynchronously after replying. */
	if (ret != -EIO && ret != -ETIMEDOUT)
		usleep_range(50000, 55000);
	return ret;
}

/* The NoC service target is accessible only while the ISP is powered. */
static int hisp200_restore_noc(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	const u32 required = HISP200_CORE_POWER | HISP200_TOP_POWER | HISP200_MEDIA1_POWER;
	unsigned int i;
	int ret = 0;

	if (!boot->noc_changed)
		return 0;
	if ((readl(p->pericrg + 0x158) & required) != required)
		return -EIO;
	for (i = 0; i < ARRAY_SIZE(hisp200_noc_settings); i++) {
		void __iomem *reg = p->isp_noc + hisp200_noc_settings[i].offset;

		writel(boot->noc_before[i], reg);
		if (readl(reg) != boot->noc_before[i])
			ret = -EIO;
	}
	return ret;
}

/* Reset release can leave MEDIA1 trace out of reset after the ISP is off. */
static int hisp200_restore_firmware_reset(struct lya_dss_power *p, u32 reset0, u32 reset1)
{
	u32 current0 = readl(p->media + 0x038);
	u32 current1 = readl(p->media + 0x044);
	u32 after;

	if (current1 != reset1)
		return -EIO;
	if (current0 == reset0)
		return 0;
	if (!(reset0 & HISP200_TRACE_RESET) || (current0 ^ reset0) != HISP200_TRACE_RESET)
		return -EIO;

	writel(HISP200_TRACE_RESET, p->media + 0x030);
	after = readl(p->media + 0x038);
	dev_info(p->dev, "HISP200 firmware trace reset before=%08x after=%08x expected=%08x\n",
		 current0, after, reset0);
	return after == reset0 && readl(p->media + 0x044) == reset1 ? 0 : -EIO;
}
