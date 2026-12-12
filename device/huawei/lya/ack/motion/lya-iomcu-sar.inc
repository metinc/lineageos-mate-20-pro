/* SPDX-License-Identifier: GPL-2.0-only */
#define IOMCU_TAG_CAP_PROX	0x1a
#define IOMCU_TAG_RPC		0x19
#define IOMCU_SX9323_FILE	0x3e
#define IOMCU_RPC_FILE		0x18
#define IOMCU_SHMEM_SEND		0x3d

/* EMUI 9 CAP_PROX parameters for LYA. The DT parser copies 12 register words. */
static const struct {
	__le32 subcommand;
	struct lya_iomcu_motion_bus bus;
	u8 irq_gpio[2];
	__le16 poll_interval;
	__le32 calibrate_type;
	__le16 threshold_to_ap;
	__le16 phone_type;
	__le16 threshold_to_modem[8];
	__le32 initial_registers[17];
	u8 phase;
	u8 reserved;
	__le16 calibration_thresholds[4];
	__le16 padding;
} lya_sx9323_config = {
	.subcommand = cpu_to_le32(IOMCU_SET_PARAMETERS),
	.bus = { .type = IOMCU_TAG_I2C, .address = cpu_to_le32(0x28) },
	.poll_interval = cpu_to_le16(200),
	.calibrate_type = cpu_to_le32(6),
	.threshold_to_ap = cpu_to_le16(200),
	.phone_type = cpu_to_le16(4),
	.threshold_to_modem = {
		cpu_to_le16(29900), cpu_to_le16(32767), cpu_to_le16(1000),
		cpu_to_le16(9200), cpu_to_le16(3500), cpu_to_le16(1300), 0, 0,
	},
	.initial_registers = {
		cpu_to_le32(0x00000014), cpu_to_le32(0x23012447), cpu_to_le32(0x281f2a37),
		cpu_to_le32(0x2b102c12), cpu_to_le32(0x2d0b301b), cpu_to_le32(0x340b3500),
		cpu_to_le32(0x36273708), cpu_to_le32(0x10164219), cpu_to_le32(0x43304462),
		cpu_to_le32(0x293d2600), cpu_to_le32(0x273f2080), 0,
	},
	.phase = 0x2f,
	.calibration_thresholds = {
		cpu_to_le16(8000), cpu_to_le16(13200), cpu_to_le16(6500), cpu_to_le16(18000),
	},
};

static_assert(sizeof(lya_sx9323_config) == 120);
static_assert(offsetof(typeof(lya_sx9323_config), initial_registers) == 40);
static_assert(offsetof(typeof(lya_sx9323_config), phase) == 108);

/* LYA's /sensorhub/rpc/rpc table, mask and defaults as sent by EMUI 9. */
static const struct {
	__le16 table[32];
	__le16 mask[32];
	__le16 default_value;
	__le16 mask_enable;
} lya_sar_rpc_config = {
	.table = {
		cpu_to_le16(0xffff), cpu_to_le16(0x217), cpu_to_le16(0x227), cpu_to_le16(0x207),
		cpu_to_le16(0x212), cpu_to_le16(0x214), cpu_to_le16(0x222), cpu_to_le16(0x224),
		cpu_to_le16(0x202), cpu_to_le16(0x204), cpu_to_le16(0x8002), cpu_to_le16(0x8005),
		cpu_to_le16(2), cpu_to_le16(3), cpu_to_le16(4), cpu_to_le16(5),
		cpu_to_le16(6), cpu_to_le16(7), cpu_to_le16(0x201), cpu_to_le16(1),
		[20 ... 28] = cpu_to_le16(0xffff),
		[30 ... 31] = cpu_to_le16(0xffff),
	},
	.mask = {
		cpu_to_le16(0xffff), [1 ... 3] = cpu_to_le16(0x63f),
		[4] = cpu_to_le16(0x63e), [5] = cpu_to_le16(0x63c),
		[6] = cpu_to_le16(0x63e), [7] = cpu_to_le16(0x63c),
		[8] = cpu_to_le16(0x63e), [9] = cpu_to_le16(0x63c),
		[10 ... 11] = cpu_to_le16(0xc20f), [12 ... 19] = cpu_to_le16(0x20f),
		[20 ... 28] = cpu_to_le16(0xffff), [29] = cpu_to_le16(0xf),
		[30 ... 31] = cpu_to_le16(0xffff),
	},
	.default_value = cpu_to_le16(0x1d),
};

static_assert(sizeof(lya_sar_rpc_config) == 132);

static int lya_iomcu_configure_sar(struct lya_iomcu_boot *boot, struct mbox_chan *tx)
{
	const struct {
		__le32 tag;
		__le32 size;
		__le32 reserved[4];
	} descriptor = {
		.tag = cpu_to_le32(IOMCU_TAG_RPC),
		.size = cpu_to_le32(sizeof(lya_sar_rpc_config)),
	};
	struct {
		__le32 command;
		u8 data[28];
	} offset = { .command = cpu_to_le32(IOMCU_MOTION_OFFSET) };
	struct device *dev = boot->client.dev;
	int ret;

	ret = lya_iomcu_read_calibration(boot, "huawei,sx9323-offset", 310, "Csensor",
				       offset.data, sizeof(offset.data));
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_CAP_PROX, IOMCU_CONFIG_REQ,
			       &lya_sx9323_config, sizeof(lya_sx9323_config), true);
	if (ret)
		return ret;
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_CAP_PROX, IOMCU_CONFIG_REQ,
			       &offset, sizeof(offset), true);
	if (ret)
		return ret;

	/* Publish the stock table before the mailbox notification for the shared slot. */
	reinit_completion(&boot->sar_rpc_ack);
	memcpy_toio(boot->sar_rpc_shmem, &lya_sar_rpc_config, sizeof(lya_sar_rpc_config));
	wmb();
	ret = lya_iomcu_request(boot, tx, IOMCU_TAG_SHMEM, IOMCU_SHMEM_SEND,
			       &descriptor, sizeof(descriptor), false);
	if (ret)
		return ret;
	if (!wait_for_completion_timeout(&boot->sar_rpc_ack, msecs_to_jiffies(IOMCU_READY_TIMEOUT_MS)))
		return -ETIMEDOUT;

	dev_info(dev, "sensor hub acknowledged SX9323 calibration and radio proximity table\n");
	return 0;
}
