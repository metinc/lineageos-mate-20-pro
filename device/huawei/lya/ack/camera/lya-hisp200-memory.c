// SPDX-License-Identifier: GPL-2.0-only
/* Huawei LYA HISP200 raw firmware mappings for nonsecure ISP boot. */
#include <crypto/sha2.h>
#include <linux/dma-direct.h>
#include <linux/err.h>
#include <linux/firmware.h>
#include <linux/mm.h>
#include <linux/rpmsg/ns.h>
#include <linux/sizes.h>
#include <linux/slab.h>
#include <linux/unaligned.h>
#include <uapi/linux/virtio_ring.h>

#include <asm/cacheflush.h>

#include "lya-hisp200-memory.h"

static const u8 installed_firmware_sha[SHA256_DIGEST_SIZE] = {
	0x59, 0x6a, 0xe1, 0xc9, 0xdc, 0x09, 0xab, 0xc5,
	0x32, 0xfc, 0x52, 0xeb, 0x81, 0x87, 0xfa, 0x7d,
	0x9a, 0x62, 0xb8, 0x02, 0x1f, 0x0b, 0xaa, 0xbc,
	0x59, 0xf6, 0x14, 0xd3, 0x13, 0xa0, 0x48, 0xb3,
};

static const u8 imx600_liteon_tuning_sha[SHA256_DIGEST_SIZE] = {
	0x45, 0x58, 0x39, 0xda, 0x26, 0xdb, 0xad, 0x76,
	0x50, 0x90, 0x8c, 0x09, 0x29, 0xaa, 0x19, 0x46,
	0x59, 0xfd, 0xc6, 0x6b, 0xb4, 0xd4, 0xab, 0x21,
	0xc5, 0x50, 0xbf, 0xc8, 0x49, 0x20, 0xa3, 0x4d,
};

static const u8 imx576_liteon_tuning_sha[SHA256_DIGEST_SIZE] = {
	0xf5, 0x5b, 0x86, 0x60, 0x2a, 0x62, 0x05, 0x89,
	0xb0, 0x2e, 0xf3, 0x48, 0x22, 0xc2, 0x3a, 0xf5,
	0x06, 0x25, 0x3b, 0x0d, 0xd6, 0xe7, 0x8f, 0xf0,
	0xc3, 0x91, 0x06, 0x0c, 0x49, 0x15, 0xb2, 0xc9,
};

static const u8 imx350_liteon_tuning_sha[SHA256_DIGEST_SIZE] = {
	0x8f, 0xdf, 0xbe, 0xe8, 0x7a, 0x69, 0x53, 0x75,
	0xde, 0x40, 0xcf, 0x21, 0x1a, 0xa9, 0xd8, 0x05,
	0xb9, 0x5d, 0x52, 0x63, 0x51, 0xaf, 0xb2, 0x31,
	0xa0, 0x7d, 0x5e, 0x44, 0x7b, 0x20, 0x13, 0x3c,
};

static const u8 ov08a10_liteon_tuning_sha[SHA256_DIGEST_SIZE] = {
	0xe1, 0xda, 0x27, 0xd8, 0x77, 0x5b, 0xc0, 0xb5,
	0xa3, 0x54, 0xf7, 0x92, 0xe1, 0xc7, 0x1d, 0x0c,
	0x2a, 0x29, 0xc1, 0x2a, 0x30, 0xa0, 0x26, 0xd2,
	0x10, 0xb8, 0xe1, 0x17, 0x6a, 0xf4, 0x7f, 0x35,
};

static const u8 *const hisp200_tuning_sha[HISP200_CAMERA_COUNT] = {
	[HISP200_IMX600] = imx600_liteon_tuning_sha,
	[HISP200_IMX576] = imx576_liteon_tuning_sha,
	[HISP200_IMX350] = imx350_liteon_tuning_sha,
	[HISP200_OV08A10] = ov08a10_liteon_tuning_sha,
};

#define HISP200_PREVIEW_DA 0x008d8000U
#define HISP200_PREVIEW_TINY_DA 0x003d0000U
#define HISP200_PREVIEW_AF_DA 0x1d048000U
#define HISP200_PREVIEW_METADATA_DA 0x1c3a0000U
#define HISP200_PREVIEW_METADATA_BYTES 0xd8000U
#define HISP200_PREVIEW_METADATA_SLOTS 12U
#define HISP200_PREVIEW_METADATA_END (HISP200_PREVIEW_METADATA_DA + \
				     HISP200_PREVIEW_METADATA_BYTES * HISP200_PREVIEW_METADATA_SLOTS)

/* Private master-camera buffers used while the IMX350 supplies preview. */
#define HISP200_PAIR_AF_DA 0x1b700000U
#define HISP200_PAIR_METADATA_DA (HISP200_PAIR_AF_DA + SZ_1M)
#define HISP200_PAIR_METADATA_END (HISP200_PAIR_METADATA_DA + \
				   HISP200_PREVIEW_METADATA_BYTES * HISP200_PREVIEW_METADATA_SLOTS)
#define HISP200_PAIR_TUNING_DA (HISP200_CAMERA_TUNING_DA + PAGE_ALIGN(HISP200_CAMERA_TUNING_BYTES))
#define HISP200_PAIR_TUNING_END (HISP200_PAIR_TUNING_DA + PAGE_ALIGN(HISP200_CAMERA_TUNING_BYTES))

static const struct {
	u32 da;
	size_t bytes;
	u64 attrs;
} hisp200_regions[] = {
	[HISP200_REMAP] = { HISP200_BOOTWARE_DA, HISP200_REMAP_BYTES, HISP200_RO_EXEC },
	[HISP200_MDH] = { HISP200_MDH_DA, HISP200_MDH_BYTES, HISP200_RW_CACHE },
	[HISP200_RDR] = { HISP200_RDR_DA, HISP200_RDR_BYTES, HISP200_RW_CACHE },
	[HISP200_IPC] = { HISP200_IPC_DA, HISP200_IPC_BYTES, HISP200_RW_NC },
	[HISP200_VRING_RX] = { HISP200_VRING_RX_DA, HISP200_VRING_BYTES, HISP200_RW_NC },
	[HISP200_VRING_TX] = { HISP200_VRING_TX_DA, HISP200_VRING_BYTES, HISP200_RW_NC },
	[HISP200_PREVIEW] = { HISP200_PREVIEW_DA, HISP200_PREVIEW_BYTES, HISP200_RW_NC },
	[HISP200_PREVIEW_TINY] = { HISP200_PREVIEW_TINY_DA, SZ_1M, HISP200_RW_NC },
	[HISP200_PREVIEW_AF] = { HISP200_PREVIEW_AF_DA, SZ_1M, HISP200_RW_NC },
	[HISP200_PREVIEW_METADATA] = { HISP200_PREVIEW_METADATA_DA, HISP200_PREVIEW_METADATA_BYTES,
				      HISP200_RW_NC },
};

enum hisp200_fw_param {
	HISP200_PARAM_TIMER = 4,
	HISP200_PARAM_RDR_ENABLE = 12,
	HISP200_PARAM_RDR_FLAGS = 16,
	HISP200_PARAM_LOG_SWITCH = 104,
	HISP200_PARAM_BOOTWARE = 112,
	HISP200_PARAM_PGTABLE = 120,
	HISP200_PARAM_MDH = 168,
	HISP200_PARAM_CLOCKS = 212,
};

struct hisp200_rpmsg_header {
	__le32 source;
	__le32 destination;
	__le32 reserved;
	__le16 length;
	__le16 flags;
} __packed;

enum {
	HISP200_AP_ENDPOINT = 1024,
	HISP200_CAMERA_ENDPOINT = 60,
	HISP200_CAPABILITY_REQUEST = 0x1000,
	HISP200_CAPABILITY_RESPONSE = 0x2000,
	HISP200_CAPABILITY_ID = 1,
	HISP200_MESSAGE_BYTES = 472,
	HISP200_STREAM_PORTS = 14,
	HISP200_PORT_PREVIEW = 2,
	HISP200_PORT_TINY = 5,
	HISP200_PORT_AF = 9,
	HISP200_PORT_METADATA = 14,
	HISP200_FORMAT_UYVY = 4,
	HISP200_FORMAT_NV21 = 6,
	HISP200_PREVIEW_TARGETS = BIT(HISP200_PORT_PREVIEW) | BIT(HISP200_PORT_TINY) |
				 BIT(HISP200_PORT_AF) | BIT(HISP200_PORT_METADATA),
};

struct hisp200_msg_header {
	__le32 size;
	__le32 api;
	__le32 id;
	__le32 hash;
};

struct hisp200_capability_request {
	__le32 camera_id;
	__le32 csi_index;
	__le32 i2c_index;
	char product[HISP200_NAME_BYTES];
	char sensor[HISP200_NAME_BYTES];
	__le32 input_settings;
};

struct hisp200_acquire_request {
	__le32 camera_id;
	__le32 csi_index;
	__le32 i2c_index;
	__le32 is_master_sensor;
	__le32 phy_id;
	__le32 phy_mode;
	__le32 phy_freq_mode;
	__le32 phy_freq;
	__le32 phy_work_mode;
	char sensor[HISP200_NAME_BYTES];
	char product[HISP200_NAME_BYTES];
	char extend_name[HISP200_NAME_BYTES];
	__le32 otp;
	__le32 calibration;
	__le32 calibration_bytes;
};

struct hisp200_camera_reply {
	struct hisp200_msg_header header;
	__le32 camera_id;
	union {
		char sensor[HISP200_NAME_BYTES];
		__le32 status;
		struct {
			__le32 status;
			__le32 width;
			__le32 height;
		} usecase;
	};
};

struct hisp200_stream_config {
	__le32 type;
	__le32 width;
	__le32 height;
	__le32 stride;
	__le32 format;
	__le32 secure;
};

struct hisp200_usecase_request {
	__le32 camera_id;
	__le32 extension;
	__le32 stream_count;
	struct hisp200_stream_config streams[HISP200_STREAM_PORTS];
};

struct hisp200_usecase_initial_request {
	__le32 subcommand;
	__le32 camera_count;
	__le32 camera_ids[2];
	__le32 sensor_multi_camera_modes[3];
	__le32 sensor_master_ids[3];
	__le32 sensor_slave_ids[3][2];
	__le32 sensor_slave_counts[3];
	__le32 sensor_master_count;
	__le32 algorithm_multi_camera_modes[3];
	__le32 algorithm_master_ids[3];
	__le32 algorithm_slave_ids[3][2];
	__le32 algorithm_slave_counts[3];
	__le32 algorithm_master_count;
	__le32 supports_hotplug;
	__le32 reserved_before_hotplug[3];
	__le32 hotplug;
	__le32 reserved_after_hotplug[3];
};

struct hisp200_frame_request {
	__le32 camera_id;
	__le32 target_count;
	__le32 target_map;
	__le32 frame_number;
	__le32 buffers[HISP200_STREAM_PORTS];
	__le32 settings;
	__le32 metadata;
	__le32 capability;
};

struct hisp200_frame_reply {
	struct hisp200_msg_header header;
	__le32 camera_id;
	__le32 target_count;
	__le32 target_map;
	__le32 frame_number;
	struct {
		__le32 address;
		__le32 width;
		__le32 height;
		__le32 stride;
		__le32 format;
		__le32 valid;
		__le32 frame_number;
	} ports[HISP200_STREAM_PORTS];
	__le32 settings;
	__le32 metadata;
	__le32 timestamp_low;
	__le32 timestamp_high;
	__le32 status;
	__le32 capability;
};

/* Pool usage indices 0, 1 and 2 in the installed nonsecure MAP_BUFFER ABI. */
static const struct {
	u32 da;
	u32 bytes;
} hisp200_camera_pools[] = {
	{ HISP200_POOL_FW_DA, HISP200_POOL_FW_BYTES },
	{ HISP200_POOL_ISP_FW_DA, HISP200_POOL_ISP_FW_BYTES },
	{ HISP200_POOL_ISP_DA, HISP200_POOL_ISP_BYTES },
};

struct hisp200_map_request {
	__le32 camera_id;
	__le32 pool_count;
	struct {
		__le32 address;
		__le32 ion_iova;
		__le32 size;
		__le32 usage;
	} pools[ARRAY_SIZE(hisp200_camera_pools) + 1]; /* Includes the fixed MDC window. */
};

struct hisp200_pool_request {
	__le32 address;
	__le32 size;
	__le32 protection;
};

struct hisp200_capability_response {
	struct hisp200_msg_header header;
	__le32 camera_id;
	char product[HISP200_NAME_BYTES];
	char sensor[HISP200_NAME_BYTES];
	__le32 metadata;
	__le32 status;
	__le32 version;
};

static void hisp200_clean(const void *addr, size_t bytes)
{
	unsigned long start = (unsigned long)addr;

	dcache_clean_poc(start, start + bytes);
}

static int hisp200_map_image(struct lya_hisp200_memory *mem, u32 da,
			     const u8 *data, size_t initialized, size_t bytes,
			     u64 attrs)
{
	size_t offset;

	for (offset = 0; offset < bytes; offset += PAGE_SIZE) {
		struct page *page;
		void *addr;
		int ret;

		page = alloc_page(GFP_KERNEL | GFP_DMA32 | __GFP_ZERO);
		if (!page)
			return -ENOMEM;
		list_add_tail(&page->lru, &mem->image_pages);
		addr = page_address(page);
		if (offset < initialized)
			memcpy(addr, data + offset, min_t(size_t, PAGE_SIZE, initialized - offset));
		hisp200_clean(addr, PAGE_SIZE);
		ret = lya_lpae_table_map(mem->table, da + offset, page_to_phys(page), PAGE_SIZE,
					 attrs);
		if (ret)
			return ret;
	}

	return 0;
}

static int hisp200_map_regions(struct lya_hisp200_memory *mem, bool preview)
{
	unsigned int count = preview ? ARRAY_SIZE(hisp200_regions) : HISP200_PREVIEW;
	unsigned int i;

	for (i = 0; i < count; i++) {
		struct lya_hisp200_region *region = &mem->regions[i];
		size_t bytes = hisp200_regions[i].bytes;
		phys_addr_t phys;
		int ret;

		region->cpu = dma_alloc_coherent(mem->dev, bytes, &region->dma, GFP_KERNEL);
		if (!region->cpu)
			return -ENOMEM;
		/* The ISP table and physical boot parameters require identity DMA. */
		phys = dma_to_phys(mem->dev, region->dma);
		if (!phys || phys != region->dma || phys > U32_MAX - (bytes - 1) ||
		    !IS_ALIGNED(phys, i == HISP200_REMAP ? HISP200_REMAP_BYTES : PAGE_SIZE))
			return -ERANGE;
		if (i == HISP200_REMAP)
			bytes = HISP200_BOOTWARE_BYTES;
		ret = lya_lpae_table_map(mem->table, hisp200_regions[i].da, phys, bytes,
					 hisp200_regions[i].attrs);
		if (ret)
			return ret;
	}

	/* The last 4 KiB of the reset window is the shared parameter page. */
	return lya_lpae_table_map(mem->table, HISP200_SHARED_DA,
				  mem->regions[HISP200_REMAP].dma + HISP200_BOOTWARE_BYTES,
				  PAGE_SIZE, HISP200_RW_NC);
}

static int hisp200_map_preview_scratch(struct lya_hisp200_memory *mem)
{
	static const struct {
		u32 start, end;
	} gaps[] = {
		{ HISP200_POOL_ISP_FW_DA + HISP200_POOL_ISP_FW_BYTES, HISP200_CAMERA_TUNING_DA },
		{ HISP200_CAMERA_TUNING_DA + PAGE_ALIGN(HISP200_CAMERA_TUNING_BYTES),
		  HISP200_PREVIEW_METADATA_DA },
		{ HISP200_PREVIEW_METADATA_END, HISP200_PREVIEW_AF_DA },
		{ HISP200_PREVIEW_AF_DA + SZ_1M, HISP200_POOL_FW_DA + HISP200_POOL_MPU_BYTES },
	};
	unsigned int i;
	int ret;

	/* Stock locks the entire MPU window. During sustained preview, AF
	 * hardware can access scratch ranges beyond the three declared pools.
	 * Back those ranges with private pages, excluding the tuned input and
	 * coherent output buffers already mapped above.
	 */
	for (i = 0; i < ARRAY_SIZE(gaps); i++) {
		u32 start = gaps[i].start;

		if (mem->wide_pair && start == HISP200_PAIR_TUNING_DA) {
			ret = hisp200_map_image(mem, HISP200_PAIR_TUNING_END, NULL, 0,
					       HISP200_PAIR_AF_DA - HISP200_PAIR_TUNING_END,
					       HISP200_RW_CACHE);
			if (ret)
				return ret;
			start = HISP200_PAIR_METADATA_END;
		}
		ret = hisp200_map_image(mem, start, NULL, 0, gaps[i].end - start, HISP200_RW_CACHE);
		if (ret)
			return ret;
	}
	return 0;
}

static void hisp200_init_shared(struct lya_hisp200_memory *mem, const u8 *data)
{
	/* Installed nonsecure ABI order: CPU, FUNC, I2C, FUNC2/3/4, SYS.
	 * The diagnostic power sequence uses the stock idle rates. Stock
	 * enables the fixed SYS clock without writing its rate to this array.
	 */
	static const u32 rates[] = {
		300000000, 166000000, 19200000, 166000000, 166000000, 166000000, 0,
	};
	const struct lya_hisp200_region *remap = &mem->regions[HISP200_REMAP];
	u8 *params = remap->cpu + HISP200_BOOTWARE_BYTES;
	struct vring rx, tx;
	unsigned int i;

	memcpy(remap->cpu, data, HISP200_BOOTWARE_BYTES);
	/* Offsets in EMUI 9's AArch64 rproc_shared_para. */
	put_unaligned_le32(19200000, params + HISP200_PARAM_TIMER);
	put_unaligned_le32(1, params + HISP200_PARAM_RDR_ENABLE);
	put_unaligned_le32(BIT(31) | 3, params + HISP200_PARAM_RDR_FLAGS);
	/* AP-controlled error, warning and informational records in the RDR buffer. */
	put_unaligned_le32(BIT(31) | GENMASK(2, 0), params + HISP200_PARAM_LOG_SWITCH);
	put_unaligned_le64(remap->dma, params + HISP200_PARAM_BOOTWARE);
	put_unaligned_le64(mem->table->root.phys, params + HISP200_PARAM_PGTABLE);
	put_unaligned_le64(mem->regions[HISP200_MDH].dma, params + HISP200_PARAM_MDH);
	for (i = 0; i < ARRAY_SIZE(rates); i++)
		put_unaligned_le32(rates[i], params + HISP200_PARAM_CLOCKS + i * sizeof(u32));

	vring_init(&rx, HISP200_VRING_ENTRIES, mem->regions[HISP200_VRING_RX].cpu, PAGE_SIZE);
	vring_init(&tx, HISP200_VRING_ENTRIES, mem->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	for (i = 0; i < HISP200_VRING_ENTRIES; i++) {
		/* Huawei's virtio ring stores addresses in the ISP IPC aperture. */
		u32 da = HISP200_IPC_DA + i * HISP200_RPMSG_BUF_BYTES;

		rx.desc[i].addr = cpu_to_le64(da);
		rx.desc[i].len = cpu_to_le32(HISP200_RPMSG_BUF_BYTES);
		rx.desc[i].flags = cpu_to_le16(VRING_DESC_F_WRITE);
		rx.avail->ring[i] = cpu_to_le16(i);
	}
	tx.avail->flags = cpu_to_le16(VRING_AVAIL_F_NO_INTERRUPT);
	dma_wmb();
	WRITE_ONCE(rx.avail->idx, cpu_to_le16(HISP200_VRING_ENTRIES));
	dma_wmb();
}

static bool hisp200_is_announcement(const struct hisp200_rpmsg_header *hdr,
				    u32 bytes, void *data)
{
	const struct rpmsg_ns_msg *ns = (const void *)(hdr + 1);
	static const char name[] = "rpmsg-hisi";

	return bytes >= sizeof(*hdr) + sizeof(*ns) &&
	       get_unaligned_le16(&hdr->length) == sizeof(*ns) &&
	       get_unaligned_le32(&hdr->destination) == RPMSG_NS_ADDR &&
	       get_unaligned_le32(&ns->addr) == HISP200_CAMERA_ENDPOINT &&
	       get_unaligned_le32(&ns->flags) == RPMSG_NS_CREATE &&
	       !memcmp(ns->name, name, sizeof(name));
}

/* Poll for an expected packet after the firmware has access to the rings.
 * One caller owns receive consumption. Malformed completions require shutdown.
 */
static int hisp200_memory_poll(struct lya_hisp200_memory *mem,
			       bool (*matches)(const struct hisp200_rpmsg_header *, u32, void *),
			       void *data)
{
	const void *buffers = mem->regions[HISP200_IPC].cpu;
	struct vring rx;
	u16 pending, head;

	vring_init(&rx, HISP200_VRING_ENTRIES, mem->regions[HISP200_VRING_RX].cpu, PAGE_SIZE);
	head = le16_to_cpu(READ_ONCE(rx.used->idx));
	pending = head - mem->rx_consumed;
	if (pending > HISP200_VRING_ENTRIES)
		return -EPROTO;
	dma_rmb();
	while (mem->rx_consumed != head) {
		unsigned int slot = mem->rx_consumed % HISP200_VRING_ENTRIES;
		u32 id = le32_to_cpu(READ_ONCE(rx.used->ring[slot].id));
		u32 bytes = le32_to_cpu(READ_ONCE(rx.used->ring[slot].len));
		u16 avail = le16_to_cpu(READ_ONCE(rx.avail->idx));
		bool ready;

		if (id >= HISP200_VRING_ENTRIES || bytes < sizeof(struct hisp200_rpmsg_header) ||
		    bytes > HISP200_RPMSG_BUF_BYTES)
			return -EPROTO;
		ready = matches(buffers + id * HISP200_RPMSG_BUF_BYTES, bytes, data);
		mem->rx_consumed++;
		WRITE_ONCE(rx.avail->ring[avail % HISP200_VRING_ENTRIES], cpu_to_le16(id));
		dma_wmb();
		WRITE_ONCE(rx.avail->idx, cpu_to_le16(avail + 1));
		if (ready)
			return 0;
	}
	return -EAGAIN;
}

int lya_hisp200_memory_poll_ready(struct lya_hisp200_memory *mem)
{
	return hisp200_memory_poll(mem, hisp200_is_announcement, NULL);
}

static int hisp200_memory_send(struct lya_hisp200_memory *mem, u32 api, u32 id,
				const void *payload, size_t size)
{
	struct hisp200_rpmsg_header *packet;
	struct hisp200_msg_header *header;
	u16 next, used, slot;
	u32 offset;
	struct vring tx;

	BUILD_BUG_ON(sizeof(*packet) + HISP200_MESSAGE_BYTES > HISP200_RPMSG_BUF_BYTES);
	if (size > HISP200_MESSAGE_BYTES - sizeof(*header))
		return -EINVAL;
	vring_init(&tx, HISP200_VRING_ENTRIES, mem->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	next = le16_to_cpu(READ_ONCE(tx.avail->idx));
	used = le16_to_cpu(READ_ONCE(tx.used->idx));
	if ((u16)(next - used) >= HISP200_VRING_ENTRIES)
		return -EBUSY;
	dma_rmb();
	slot = next % HISP200_VRING_ENTRIES;
	offset = (HISP200_VRING_ENTRIES + slot) * HISP200_RPMSG_BUF_BYTES;
	packet = mem->regions[HISP200_IPC].cpu + offset;
	header = (void *)(packet + 1);
	*packet = (struct hisp200_rpmsg_header) {
		.source = cpu_to_le32(HISP200_AP_ENDPOINT),
		.destination = cpu_to_le32(HISP200_CAMERA_ENDPOINT),
		.length = cpu_to_le16(HISP200_MESSAGE_BYTES),
	};
	memset(header, 0, HISP200_MESSAGE_BYTES);
	header->size = cpu_to_le32(HISP200_MESSAGE_BYTES);
	header->api = cpu_to_le32(api);
	header->id = cpu_to_le32(id);
	memcpy(header + 1, payload, size);
	tx.desc[slot].addr = cpu_to_le64(HISP200_IPC_DA + offset);
	tx.desc[slot].len = cpu_to_le32(sizeof(*packet) + HISP200_MESSAGE_BYTES);
	tx.avail->ring[slot] = cpu_to_le16(slot);
	dma_wmb();
	WRITE_ONCE(tx.avail->idx, cpu_to_le16(next + 1));
	dma_wmb();
	return 0;
}

int lya_hisp200_memory_send_capability_probe(struct lya_hisp200_memory *mem,
					    enum lya_hisp200_sensor_probe sensor)
{
	struct hisp200_capability_request request = {};
	int ret;

	strscpy(request.product, "LYA", sizeof(request.product));
	switch (sensor) {
	case HISP200_PROBE_IMX600:
		strscpy(request.sensor, "IMX600HYBRID", sizeof(request.sensor));
		break;
	case HISP200_PROBE_IMX576:
		/* Camera 1 on ISP I²C 1. Its logical CSI index is 0. */
		request.camera_id = cpu_to_le32(1);
		request.i2c_index = cpu_to_le32(1);
		strscpy(request.sensor, "IMX576", sizeof(request.sensor));
		break;
	case HISP200_VALIDATE_ROUTE:
		/* Exercise route validation before any sensor access. */
		memset(request.product, 0, sizeof(request.product));
		request.i2c_index = cpu_to_le32(U32_MAX);
		break;
	default:
		return -EINVAL;
	}
	ret = hisp200_memory_send(mem, HISP200_CAPABILITY_REQUEST, HISP200_CAPABILITY_ID,
				  &request, sizeof(request));
	if (!ret)
		mem->probe_camera_id = le32_to_cpu(request.camera_id);
	return ret;
}

struct hisp200_capability_match {
	const struct lya_hisp200_memory *mem;
	struct lya_hisp200_probe_result *result;
};

static bool hisp200_is_capability_reply(const struct hisp200_rpmsg_header *hdr,
					u32 bytes, void *data)
{
	const struct hisp200_capability_response *response = (const void *)(hdr + 1);
	const struct hisp200_capability_match *match = data;
	struct lya_hisp200_probe_result *result = match->result;
	u16 payload = get_unaligned_le16(&hdr->length);

	if (payload != HISP200_MESSAGE_BYTES || payload > bytes - sizeof(*hdr) ||
	    get_unaligned_le32(&hdr->destination) != HISP200_AP_ENDPOINT ||
	    get_unaligned_le32(&response->header.api) != HISP200_CAPABILITY_RESPONSE ||
	    get_unaligned_le32(&response->header.id) != HISP200_CAPABILITY_ID ||
	    get_unaligned_le32(&response->camera_id) != match->mem->probe_camera_id)
		return false;
	result->status = get_unaligned_le32(&response->status);
	result->version = get_unaligned_le32(&response->version);
	result->endpoint = get_unaligned_le32(&hdr->source);
	memcpy(result->sensor, response->sensor, HISP200_NAME_BYTES);
	result->sensor[HISP200_NAME_BYTES] = '\0';
	return true;
}

int lya_hisp200_memory_poll_capability_probe(struct lya_hisp200_memory *mem,
					     struct lya_hisp200_probe_result *result)
{
	struct hisp200_capability_match match = { .mem = mem, .result = result };

	return hisp200_memory_poll(mem, hisp200_is_capability_reply, &match);
}

static u32 hisp200_camera_command_id(enum lya_hisp200_camera_command command)
{
	return command - HISP200_CAPABILITY_REQUEST + HISP200_CAPABILITY_ID;
}

static int hisp200_send_pool_command(struct lya_hisp200_memory *mem,
				    enum lya_hisp200_camera_command command)
{
	const struct hisp200_pool_request pool = {
		.address = cpu_to_le32(HISP200_POOL_FW_DA),
		.size = cpu_to_le32(HISP200_POOL_MPU_BYTES),
		.protection = cpu_to_le32(7), /* Read, write and cacheable. */
	};
	struct hisp200_map_request map = {
		.camera_id = cpu_to_le32(mem->camera_id),
		.pool_count = cpu_to_le32(ARRAY_SIZE(hisp200_camera_pools) + 1),
	};
	u32 id = hisp200_camera_command_id(command);
	unsigned int i;

	switch (command) {
	case HISP200_CAMERA_POOL_INIT:
		return hisp200_memory_send(mem, command, id, &pool, sizeof(pool));
	case HISP200_CAMERA_MAP:
		for (i = 0; i < ARRAY_SIZE(hisp200_camera_pools); i++) {
			u32 da = hisp200_camera_pools[i].da;

			map.pools[i].address = cpu_to_le32(da);
			map.pools[i].ion_iova = cpu_to_le32(da);
			map.pools[i].size = cpu_to_le32(hisp200_camera_pools[i].bytes);
			map.pools[i].usage = cpu_to_le32(i);
		}
		/* Firmware initializes MDC from the fourth descriptor. */
		map.pools[i].address = cpu_to_le32(HISP200_MDH_DA);
		map.pools[i].ion_iova = cpu_to_le32(HISP200_MDH_DA);
		map.pools[i].size = cpu_to_le32(HISP200_MDH_BYTES);
		map.pools[i].usage = cpu_to_le32(i);
		return hisp200_memory_send(mem, command, id, &map, sizeof(map));
	default:
		return -EINVAL;
	}
}

static int hisp200_send_usecase_command(struct lya_hisp200_memory *mem,
					enum lya_hisp200_camera_command command)
{
	struct hisp200_usecase_initial_request initial = {
		.camera_ids = { cpu_to_le32(mem->camera_id) },
		.subcommand = cpu_to_le32(HISP200_USECASE_INITIAL),
		.camera_count = cpu_to_le32(1),
		.sensor_master_ids = { cpu_to_le32(mem->camera_id) },
		.sensor_master_count = cpu_to_le32(1),
		.algorithm_master_ids = { cpu_to_le32(mem->camera_id) },
		.algorithm_master_count = cpu_to_le32(1),
	};
	/* EMUI 9 rear preview uses sparse firmware port indices. */
	enum {
		RAW_INPUT = 1, STILL_YUV = 4, STILL_RAW = 6,
		RAW10 = 0, NV12 = 5, AF_STATS = 778,
	};
	struct hisp200_usecase_request usecase = {
		.camera_id = cpu_to_le32(mem->camera_id),
		.extension = cpu_to_le32(BIT(13)),
		.stream_count = cpu_to_le32(6),
		.streams = {
			[RAW_INPUT] = { .width = cpu_to_le32(7296),
					.height = cpu_to_le32(5472), .format = cpu_to_le32(RAW10) },
			[HISP200_PORT_PREVIEW] = {
				.type = cpu_to_le32(1), .width = cpu_to_le32(HISP200_PREVIEW_WIDTH),
				.height = cpu_to_le32(HISP200_PREVIEW_HEIGHT),
				.format = cpu_to_le32(HISP200_FORMAT_NV21),
			},
			[STILL_YUV] = { .type = cpu_to_le32(1), .width = cpu_to_le32(3648),
					.height = cpu_to_le32(2736), .stride = cpu_to_le32(3712),
					.format = cpu_to_le32(NV12) },
			[HISP200_PORT_TINY] = {
				.type = cpu_to_le32(1), .width = cpu_to_le32(768),
				.height = cpu_to_le32(576), .format = cpu_to_le32(HISP200_FORMAT_NV21),
			},
			[STILL_RAW] = { .type = cpu_to_le32(1), .width = cpu_to_le32(3648),
					.height = cpu_to_le32(2736), .format = cpu_to_le32(RAW10) },
			[HISP200_PORT_AF] = {
				.type = cpu_to_le32(1), .width = cpu_to_le32(233984),
				.height = cpu_to_le32(4), .format = cpu_to_le32(AF_STATS),
			},
		},
	};
	u32 id = hisp200_camera_command_id(command);

	BUILD_BUG_ON(offsetof(struct hisp200_usecase_initial_request, sensor_master_count) != 0x4c);
	BUILD_BUG_ON(offsetof(struct hisp200_usecase_initial_request, algorithm_master_count) != 0x8c);
	BUILD_BUG_ON(offsetof(struct hisp200_usecase_initial_request, sensor_master_ids) != 0x1c);
	BUILD_BUG_ON(offsetof(struct hisp200_usecase_initial_request, algorithm_master_ids) != 0x5c);
	BUILD_BUG_ON(offsetof(struct hisp200_usecase_initial_request, supports_hotplug) != 0x90);
	BUILD_BUG_ON(offsetof(struct hisp200_usecase_initial_request, hotplug) != 0xa0);
	if (!mem->camera_tuning)
		return -ENOENT;
	if (command == HISP200_CAMERA_EXTEND_SET) {
		if (mem->wide_pair)
			initial.supports_hotplug = cpu_to_le32(1);
		if (mem->wide_pair && mem->camera_id == HISP200_IMX350) {
			initial.hotplug = cpu_to_le32(1);
			initial.camera_ids[0] = cpu_to_le32(HISP200_IMX600);
			initial.sensor_master_ids[0] = cpu_to_le32(HISP200_IMX600);
			initial.algorithm_master_ids[0] = cpu_to_le32(HISP200_IMX600);
			initial.sensor_multi_camera_modes[0] = cpu_to_le32(1);
			initial.algorithm_multi_camera_modes[0] = cpu_to_le32(1);
			initial.sensor_slave_ids[0][0] = cpu_to_le32(HISP200_IMX350);
			initial.algorithm_slave_ids[0][0] = cpu_to_le32(HISP200_IMX350);
			initial.sensor_slave_counts[0] = cpu_to_le32(1);
			initial.algorithm_slave_counts[0] = cpu_to_le32(1);
		}
		return hisp200_memory_send(mem, command, id, &initial, sizeof(initial));
	}
	if (mem->camera_id == HISP200_IMX576) {
		/* EMUI 9 IMX576 binned preview uses five ports without AF statistics. */
		usecase.extension = 0;
		usecase.stream_count = cpu_to_le32(5);
		usecase.streams[RAW_INPUT].width = cpu_to_le32(2816);
		usecase.streams[RAW_INPUT].height = cpu_to_le32(2112);
		usecase.streams[HISP200_PORT_PREVIEW].width = cpu_to_le32(HISP200_FRONT_PREVIEW_WIDTH);
		usecase.streams[HISP200_PORT_PREVIEW].height = cpu_to_le32(HISP200_FRONT_PREVIEW_HEIGHT);
		usecase.streams[STILL_YUV].width = cpu_to_le32(2816);
		usecase.streams[STILL_YUV].height = cpu_to_le32(2112);
		usecase.streams[STILL_YUV].stride = cpu_to_le32(2816);
		usecase.streams[STILL_RAW].width = cpu_to_le32(2816);
		usecase.streams[STILL_RAW].height = cpu_to_le32(2112);
		usecase.streams[HISP200_PORT_AF] = (struct hisp200_stream_config) {};
	}
	if (mem->camera_id == HISP200_IMX350) {
		usecase.streams[RAW_INPUT].width = cpu_to_le32(5120);
		usecase.streams[RAW_INPUT].height = cpu_to_le32(3840);
		usecase.streams[HISP200_PORT_PREVIEW].stride = cpu_to_le32(HISP200_WIDE_PREVIEW_STRIDE);
		usecase.streams[HISP200_PORT_PREVIEW].format = cpu_to_le32(HISP200_FORMAT_UYVY);
	} else if (mem->camera_id == HISP200_OV08A10) {
		usecase.streams[RAW_INPUT].width = cpu_to_le32(3264);
		usecase.streams[RAW_INPUT].height = cpu_to_le32(2448);
		usecase.streams[STILL_YUV].width = cpu_to_le32(3264);
		usecase.streams[STILL_YUV].height = cpu_to_le32(2448);
		usecase.streams[STILL_YUV].stride = cpu_to_le32(3328);
		usecase.streams[STILL_RAW].width = cpu_to_le32(3264);
		usecase.streams[STILL_RAW].height = cpu_to_le32(2448);
	}
	return hisp200_memory_send(mem, command, id, &usecase, sizeof(usecase));
}

int lya_hisp200_memory_send_camera_command(struct lya_hisp200_memory *mem,
					    enum lya_hisp200_camera_command command,
					    const char *sensor)
{
	struct hisp200_acquire_request request = {
		.camera_id = cpu_to_le32(mem->camera_id),
		.is_master_sensor = cpu_to_le32(1),
		.phy_mode = cpu_to_le32(1),      /* C-PHY */
		.phy_freq_mode = cpu_to_le32(1), /* Manual */
		.phy_freq = cpu_to_le32(80000000),
	};
	size_t bytes;

	BUILD_BUG_ON(offsetof(struct hisp200_acquire_request, calibration) != 0x88);
	if (!mem->camera_pools)
		return -EOPNOTSUPP;
	if (mem->camera_id == HISP200_IMX576) {
		request.i2c_index = cpu_to_le32(1);
		request.phy_id = cpu_to_le32(1);
		request.phy_mode = 0;
		request.phy_freq_mode = 0;
	} else if (mem->camera_id == HISP200_IMX350) {
		request.csi_index = cpu_to_le32(2);
		request.i2c_index = cpu_to_le32(2);
		request.is_master_sensor = 0;
		request.phy_id = cpu_to_le32(2);
		request.phy_mode = 0;
		request.phy_freq_mode = 0;
	} else if (mem->camera_id == HISP200_OV08A10) {
		request.csi_index = cpu_to_le32(1);
		request.i2c_index = cpu_to_le32(2);
		request.phy_id = cpu_to_le32(3);
		request.phy_mode = 0;
		request.phy_freq_mode = 0;
		request.phy_work_mode = cpu_to_le32(2);
	}
	switch (command) {
	case HISP200_CAMERA_ACQUIRE:
		if (!sensor || strscpy(request.sensor, sensor, sizeof(request.sensor)) < 0)
			return -EINVAL;
		strscpy(request.product, mem->camera_id == HISP200_IMX576 ? "LAYA" : "LYA",
			sizeof(request.product));
		if (mem->camera_tuning) {
			u32 da = mem->wide_pair && mem->camera_id == HISP200_IMX600 ?
				 HISP200_PAIR_TUNING_DA : HISP200_CAMERA_TUNING_DA;

			request.calibration = cpu_to_le32(da);
			request.calibration_bytes = cpu_to_le32(HISP200_CAMERA_TUNING_BYTES);
		}
		bytes = sizeof(request);
		break;
	case HISP200_CAMERA_RELEASE:
	case HISP200_CAMERA_STREAM_ON:
		bytes = sizeof(request.camera_id);
		break;
	case HISP200_CAMERA_CONNECT:
		/* CONNECT_CAMERA uses only the camera, CSI, I²C and PHY fields. */
		bytes = offsetof(struct hisp200_acquire_request, sensor);
		break;
	case HISP200_CAMERA_STREAM_OFF: {
		const __le32 stop[2] = { cpu_to_le32(mem->camera_id), 0 };

		return hisp200_memory_send(mem, command, hisp200_camera_command_id(command),
					   stop, sizeof(stop));
	}
	case HISP200_CAMERA_EXTEND_SET:
	case HISP200_CAMERA_USECASE:
		return hisp200_send_usecase_command(mem, command);
	default:
		return hisp200_send_pool_command(mem, command);
	}
	return hisp200_memory_send(mem, command, hisp200_camera_command_id(command), &request, bytes);
}

struct hisp200_camera_reply_match {
	u32 camera_id;
	enum lya_hisp200_camera_command command;
	u32 subcommand;
	struct lya_hisp200_probe_result *result;
	struct device *dev;
};

static bool hisp200_is_camera_reply(const struct hisp200_rpmsg_header *hdr,
				    u32 bytes, void *data)
{
	const struct hisp200_camera_reply *response = (const void *)(hdr + 1);
	struct hisp200_camera_reply_match *match = data;
	u16 payload = get_unaligned_le16(&hdr->length);

	if (payload < sizeof(response->header) || payload > bytes - sizeof(*hdr))
		return false;
	/* The installed firmware replies from its service endpoint (2048),
	 * separate from the advertised address used for requests (60).
	 */
	if (payload != HISP200_MESSAGE_BYTES ||
	    get_unaligned_le32(&hdr->destination) != HISP200_AP_ENDPOINT ||
	    get_unaligned_le32(&response->header.size) != HISP200_MESSAGE_BYTES ||
	    get_unaligned_le32(&response->header.api) != match->command + 0x1000 ||
	    get_unaligned_le32(&response->header.id) != hisp200_camera_command_id(match->command)) {
		dev_dbg(match->dev, "HISP200 unmatched reply from %u to %u len=%u api=%#x id=%#x\n",
			get_unaligned_le32(&hdr->source), get_unaligned_le32(&hdr->destination),
			payload, get_unaligned_le32(&response->header.api),
			get_unaligned_le32(&response->header.id));
		return false;
	}

	switch (match->command) {
	case HISP200_CAMERA_POOL_INIT:
		/* The pool initialization reply starts with status. */
		match->result->status = get_unaligned_le32(&response->camera_id);
		break;
	case HISP200_CAMERA_MAP:
	case HISP200_CAMERA_CONNECT:
	case HISP200_CAMERA_STREAM_ON:
	case HISP200_CAMERA_STREAM_OFF:
		if (get_unaligned_le32(&response->camera_id) != match->camera_id)
			return false;
		match->result->status = get_unaligned_le32(&response->status);
		break;
	case HISP200_CAMERA_EXTEND_SET:
		/* EXTEND_SET acknowledges the subcommand in the first payload word. */
		if (get_unaligned_le32(&response->camera_id) != match->subcommand)
			return false;
		match->result->status = get_unaligned_le32(&response->status);
		break;
	case HISP200_CAMERA_USECASE:
		if (get_unaligned_le32(&response->camera_id) != match->camera_id)
			return false;
		match->result->status = get_unaligned_le32(&response->usecase.status);
		match->result->width = get_unaligned_le32(&response->usecase.width);
		match->result->height = get_unaligned_le32(&response->usecase.height);
		break;
	case HISP200_CAMERA_ACQUIRE:
		if (get_unaligned_le32(&response->camera_id) != match->camera_id)
			return false;
		memcpy(match->result->sensor, response->sensor, HISP200_NAME_BYTES);
		match->result->sensor[HISP200_NAME_BYTES] = '\0';
		break;
	case HISP200_CAMERA_RELEASE:
		if (get_unaligned_le32(&response->camera_id) != match->camera_id)
			return false;
		break;
	default:
		return false;
	}
	match->result->endpoint = get_unaligned_le32(&hdr->source);
	return true;
}

int lya_hisp200_memory_poll_camera_reply(struct lya_hisp200_memory *mem,
					 enum lya_hisp200_camera_command command,
					 u32 subcommand,
					 struct lya_hisp200_probe_result *result)
{
	struct hisp200_camera_reply_match match = {
		.camera_id = mem->camera_id,
		.command = command, .subcommand = subcommand, .result = result, .dev = mem->dev,
	};

	return hisp200_memory_poll(mem, hisp200_is_camera_reply, &match);
}

int lya_hisp200_memory_select_preview(struct lya_hisp200_memory *mem, u32 camera)
{
	/* Extended commands carry two camera slots before their parameters. */
	const __le32 command[] = {
		cpu_to_le32(HISP200_SELECT_PREVIEW), cpu_to_le32(1),
			cpu_to_le32(mem->wide_pair ? HISP200_IMX600 : mem->camera_id), 0,
		cpu_to_le32(camera),
	};

	if (!mem->regions[HISP200_PREVIEW].cpu)
		return -EOPNOTSUPP;
	return hisp200_memory_send(mem, HISP200_CAMERA_EXTEND_SET,
				   hisp200_camera_command_id(HISP200_CAMERA_EXTEND_SET),
				   command, sizeof(command));
}

static u32 hisp200_preview_request_id(u32 frame_number)
{
	return frame_number ? frame_number + 0x100 : hisp200_camera_command_id(HISP200_CAMERA_REQUEST);
}

int lya_hisp200_memory_request_preview(struct lya_hisp200_memory *mem, u32 frame_number,
				       bool stats_only)
{
	/* The firmware's 3A pipeline keeps recent metadata past preview completion. */
	u32 metadata = HISP200_PREVIEW_METADATA_DA +
		(frame_number % HISP200_PREVIEW_METADATA_SLOTS) * HISP200_PREVIEW_METADATA_BYTES;
	bool front = mem->camera_id == HISP200_IMX576;
	struct hisp200_frame_request request = {
		.camera_id = cpu_to_le32(mem->camera_id),
		.target_count = cpu_to_le32(front ? 2 : 3),
		.target_map = cpu_to_le32(front ? HISP200_PREVIEW_TARGETS & ~BIT(HISP200_PORT_AF) :
					HISP200_PREVIEW_TARGETS),
		.frame_number = cpu_to_le32(frame_number),
		.buffers = {
			[HISP200_PORT_PREVIEW] = cpu_to_le32(HISP200_PREVIEW_DA),
			[HISP200_PORT_TINY] = cpu_to_le32(HISP200_PREVIEW_TINY_DA),
			[HISP200_PORT_AF] = cpu_to_le32(front ? 0 : HISP200_PREVIEW_AF_DA),
		},
		.metadata = cpu_to_le32(metadata),
	};

	/* The synced master supplies AF/metadata using independent backing pages. */
	if (stats_only) {
		request.target_count = cpu_to_le32(1);
		request.target_map = cpu_to_le32(BIT(HISP200_PORT_AF) | BIT(HISP200_PORT_METADATA));
		request.buffers[HISP200_PORT_PREVIEW] = 0;
		request.buffers[HISP200_PORT_TINY] = 0;
		request.buffers[HISP200_PORT_AF] = cpu_to_le32(HISP200_PAIR_AF_DA);
		request.metadata = cpu_to_le32(HISP200_PAIR_METADATA_DA +
			(frame_number % HISP200_PREVIEW_METADATA_SLOTS) * HISP200_PREVIEW_METADATA_BYTES);
	}
	BUILD_BUG_ON(HISP200_PREVIEW_METADATA_END >= HISP200_PREVIEW_AF_DA);
	if (!mem->regions[HISP200_PREVIEW].cpu)
		return -EOPNOTSUPP;
	return hisp200_memory_send(mem, HISP200_CAMERA_REQUEST,
				   hisp200_preview_request_id(frame_number), &request, sizeof(request));
}

int lya_hisp200_memory_send_preview(struct lya_hisp200_memory *mem)
{
	const __le32 camera_id = cpu_to_le32(mem->camera_id);
	int ret;

	if (!mem->regions[HISP200_PREVIEW].cpu)
		return -EOPNOTSUPP;
	ret = hisp200_memory_send(mem, HISP200_CAMERA_STREAM_ON,
				 hisp200_camera_command_id(HISP200_CAMERA_STREAM_ON),
				 &camera_id, sizeof(camera_id));
	if (ret)
		return ret;
	return lya_hisp200_memory_request_preview(mem, 0, false);
}

static bool hisp200_match_preview(const struct hisp200_rpmsg_header *hdr, u32 bytes, void *data)
{
	const struct hisp200_frame_reply *frame = (const void *)(hdr + 1);
	const typeof(frame->ports[0]) *port = &frame->ports[HISP200_PORT_PREVIEW];
	struct lya_hisp200_preview_result *result = data;
	u32 api, id;

	BUILD_BUG_ON(offsetof(struct hisp200_frame_reply, status) != 440);
	if (get_unaligned_le16(&hdr->length) != HISP200_MESSAGE_BYTES ||
	    bytes < sizeof(*hdr) + HISP200_MESSAGE_BYTES ||
	    get_unaligned_le32(&hdr->destination) != HISP200_AP_ENDPOINT ||
	    get_unaligned_le32(&frame->header.size) != HISP200_MESSAGE_BYTES ||
	    get_unaligned_le32(&frame->camera_id) != result->camera_id)
		return false;
	api = get_unaligned_le32(&frame->header.api) - 0x1000;
	id = api == HISP200_CAMERA_REQUEST ? hisp200_preview_request_id(result->frame_number)
					   : hisp200_camera_command_id(api);
	if (get_unaligned_le32(&frame->header.id) != id)
		return false;
	if (api == HISP200_CAMERA_STREAM_ON && !result->have_stream) {
		/* The stream response's second word is status. */
		result->stream.status = get_unaligned_le32(&frame->target_count);
		result->stream.endpoint = get_unaligned_le32(&hdr->source);
		result->have_stream = true;
	} else if (api == HISP200_CAMERA_REQUEST && !result->have_frame &&
		   get_unaligned_le32(&frame->frame_number) == result->frame_number) {
		u32 targets = get_unaligned_le32(&frame->target_map);
		s32 status = get_unaligned_le32(&frame->status);

		/* AF statistics can complete the same request ahead of preview DMA. */
		if (targets == BIT(HISP200_PORT_AF) ||
		    (!(targets & BIT(HISP200_PORT_PREVIEW)) && !status))
			return false;
		result->address = get_unaligned_le32(&port->address);
		result->width = get_unaligned_le32(&port->width);
		result->height = get_unaligned_le32(&port->height);
		result->stride = get_unaligned_le32(&port->stride);
		result->format = get_unaligned_le32(&port->format);
		result->valid = get_unaligned_le32(&port->valid);
		result->status = status;
		result->have_frame = true;
	}
	return result->have_stream && (result->stream.status || result->have_frame);
}

int lya_hisp200_memory_poll_preview(struct lya_hisp200_memory *mem,
				   struct lya_hisp200_preview_result *result)
{
	result->camera_id = mem->camera_id;
	return hisp200_memory_poll(mem, hisp200_match_preview, result);
}

struct hisp200_hotplug_reply {
	struct lya_hisp200_preview_result *primary;
	struct hisp200_camera_reply_match stream;
};

static bool hisp200_match_hotplug(const struct hisp200_rpmsg_header *hdr, u32 bytes, void *data)
{
	struct hisp200_hotplug_reply *reply = data;

	return hisp200_match_preview(hdr, bytes, reply->primary) ||
	       (!reply->stream.result->endpoint &&
		hisp200_is_camera_reply(hdr, bytes, &reply->stream));
}

int lya_hisp200_memory_poll_hotplug(struct lya_hisp200_memory *mem,
				   struct lya_hisp200_preview_result *primary,
				   struct lya_hisp200_probe_result *wide)
{
	struct hisp200_hotplug_reply reply = {
		.primary = primary,
		.stream = {
			.camera_id = HISP200_IMX350,
			.command = HISP200_CAMERA_STREAM_ON,
			.result = wide,
			.dev = mem->dev,
		},
	};

	return hisp200_memory_poll(mem, hisp200_match_hotplug, &reply);
}

int lya_hisp200_preview_size(const struct lya_hisp200_preview_result *result)
{
	bool front = result->camera_id == HISP200_IMX576;
	u32 width = front ? HISP200_FRONT_PREVIEW_WIDTH : HISP200_PREVIEW_WIDTH;
	u32 height = front ? HISP200_FRONT_PREVIEW_HEIGHT : HISP200_PREVIEW_HEIGHT;
	u32 stride = result->stride ?: width;
	u32 rows = height * 3 / 2;
	u32 format = HISP200_FORMAT_NV21;

	if (result->camera_id == HISP200_IMX350) {
		/* The UYVY use case counts stride in packed pixels. */
		if (stride != HISP200_WIDE_PREVIEW_STRIDE)
			return -EPROTO;
		stride *= 2;
		rows = height;
		format = HISP200_FORMAT_UYVY;
	}
	if (!result->have_stream || !result->have_frame || result->stream.status || result->status)
		return -EREMOTEIO;
	if (result->valid != 1 || result->address != HISP200_PREVIEW_DA ||
	    result->width != width || result->height != height ||
	    result->format != format || stride < width ||
	    stride > HISP200_PREVIEW_BYTES / rows || stride % 2)
		return -EPROTO;
	return stride * rows;
}

struct lya_hisp200_memory *lya_hisp200_memory_prepare(struct device *dev,
						     const struct firmware *fw,
						     u32 camera_id, bool camera_pools,
						     const struct firmware *tuning, const struct firmware *primary_tuning,
					     bool preview)
{
	struct lya_hisp200_memory *mem;
	u8 digest[SHA256_DIGEST_SIZE];
	unsigned int i;
	int ret;

	BUILD_BUG_ON(PAGE_SIZE != LYA_DSS_PAGE_SIZE);
	BUILD_BUG_ON(ARRAY_SIZE(hisp200_regions) != HISP200_DMA_REGIONS);
	BUILD_BUG_ON(2 * HISP200_VRING_ENTRIES * HISP200_RPMSG_BUF_BYTES != HISP200_IPC_BYTES);
	if (!dev || !fw || !fw->data || fw->size != HISP200_IMAGE_BYTES || camera_id >= HISP200_CAMERA_COUNT)
		return ERR_PTR(-EINVAL);
	if (!dev->coherent_dma_mask || device_iommu_mapped(dev))
		return ERR_PTR(-EOPNOTSUPP);
	sha256(fw->data, fw->size, digest);
	if (memcmp(digest, installed_firmware_sha, sizeof(digest)))
		return ERR_PTR(-EBADMSG);
	if (preview && !tuning)
		return ERR_PTR(-EINVAL);
	if (tuning) {
		const u8 *expected_sha = hisp200_tuning_sha[camera_id];

		if (!camera_pools || !tuning->data || tuning->size != HISP200_CAMERA_TUNING_BYTES)
			return ERR_PTR(-EINVAL);
		sha256(tuning->data, tuning->size, digest);
		if (memcmp(digest, expected_sha, sizeof(digest)))
			return ERR_PTR(-EBADMSG);
	}

	if (primary_tuning) {
		if (camera_id != HISP200_IMX350 || !preview || !tuning ||
		    !primary_tuning->data || primary_tuning->size != HISP200_CAMERA_TUNING_BYTES)
			return ERR_PTR(-EINVAL);
		sha256(primary_tuning->data, primary_tuning->size, digest);
		if (memcmp(digest, imx600_liteon_tuning_sha, sizeof(digest)))
			return ERR_PTR(-EBADMSG);
	}

	mem = kzalloc(sizeof(*mem), GFP_KERNEL);
	if (!mem)
		return ERR_PTR(-ENOMEM);
	INIT_LIST_HEAD(&mem->image_pages);
	mem->table = lya_dss_table_create();
	if (IS_ERR(mem->table)) {
		ret = PTR_ERR(mem->table);
		kfree(mem);
		return ERR_PTR(ret);
	}
	mem->dev = get_device(dev);
	mem->camera_id = camera_id;
	mem->wide_pair = primary_tuning != NULL;

	ret = hisp200_map_regions(mem, preview);
	if (!ret)
		ret = hisp200_map_image(mem, HISP200_TEXT_DA, fw->data, HISP200_TEXT_BYTES,
					HISP200_TEXT_BYTES, HISP200_RO_EXEC);
	if (!ret)
		ret = hisp200_map_image(mem, HISP200_DATA_DA, fw->data + HISP200_TEXT_BYTES,
					HISP200_DATA_FILE_BYTES, HISP200_DATA_BYTES, HISP200_RW_CACHE);
	for (i = 0; camera_pools && !ret && i < ARRAY_SIZE(hisp200_camera_pools); i++)
		ret = hisp200_map_image(mem, hisp200_camera_pools[i].da, NULL, 0,
					hisp200_camera_pools[i].bytes, HISP200_RW_CACHE);
	if (!ret && tuning)
		ret = hisp200_map_image(mem, HISP200_CAMERA_TUNING_DA, tuning->data, tuning->size,
					PAGE_ALIGN(tuning->size), HISP200_RW_CACHE);
	if (!ret && preview)
		ret = hisp200_map_image(mem, HISP200_PREVIEW_METADATA_DA + HISP200_PREVIEW_METADATA_BYTES,
				       NULL, 0,
				       HISP200_PREVIEW_METADATA_BYTES * (HISP200_PREVIEW_METADATA_SLOTS - 1),
				       HISP200_RW_NC);
	if (!ret && primary_tuning) {
		BUILD_BUG_ON(HISP200_PAIR_TUNING_END > HISP200_PAIR_AF_DA);
		BUILD_BUG_ON(HISP200_PAIR_METADATA_END > HISP200_PREVIEW_METADATA_DA);
		ret = hisp200_map_image(mem, HISP200_PAIR_TUNING_DA, primary_tuning->data,
				       primary_tuning->size, PAGE_ALIGN(primary_tuning->size),
				       HISP200_RW_CACHE);
		if (!ret)
			ret = hisp200_map_image(mem, HISP200_PAIR_AF_DA, NULL, 0,
					       HISP200_PAIR_METADATA_END - HISP200_PAIR_AF_DA,
					       HISP200_RW_NC);
	}
	if (!ret && preview)
		ret = hisp200_map_preview_scratch(mem);
	if (ret) {
		lya_hisp200_memory_free(mem);
		return ERR_PTR(ret);
	}
	mem->camera_pools = camera_pools;
	mem->camera_tuning = tuning != NULL;
	hisp200_init_shared(mem, fw->data);

	return mem;
}

int lya_hisp200_memory_free(struct lya_hisp200_memory *mem)
{
	struct page *page, *next;
	unsigned int i;
	int ret;

	ret = lya_dss_table_free_unpublished(mem->table);
	if (ret)
		return ret;
	list_for_each_entry_safe(page, next, &mem->image_pages, lru) {
		list_del(&page->lru);
		__free_page(page);
	}
	for (i = 0; i < ARRAY_SIZE(hisp200_regions); i++) {
		const struct lya_hisp200_region *region = &mem->regions[i];

		if (region->cpu)
			dma_free_coherent(mem->dev, hisp200_regions[i].bytes, region->cpu, region->dma);
	}
	put_device(mem->dev);
	kfree(mem);

	return 0;
}
