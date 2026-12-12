/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_HISP200_MEMORY_H
#define LYA_HISP200_MEMORY_H

#include "lya-dss-lpae.h"

#define HISP200_IMAGE_BYTES 0x00e00000U
#define HISP200_TEXT_DA 0xc0200000U
#define HISP200_DATA_DA 0xc0800000U
#define HISP200_BOOTWARE_DA 0xffff0000U
#define HISP200_SHARED_DA 0xc2000000U
#define HISP200_TEXT_BYTES 0x00600000U
#define HISP200_DATA_BYTES 0x00800000U
#define HISP200_DATA_FILE_BYTES 0x00600000U
#define HISP200_BOOTWARE_BYTES 0x0000f000U
#define HISP200_REMAP_BYTES 0x00010000U
#define HISP200_MDH_DA 0xc1400000U
#define HISP200_MDH_BYTES 0x00100000U
#define HISP200_RDR_DA 0xc1800000U
#define HISP200_RDR_BYTES 0x00040000U
#define HISP200_IPC_DA 0xc2020000U
#define HISP200_IPC_BYTES 0x00040000U
#define HISP200_VRING_RX_DA 0xc2060000U
#define HISP200_VRING_TX_DA 0xc2063000U
#define HISP200_VRING_BYTES 0x3000U
#define HISP200_VRING_ENTRIES 256U
#define HISP200_RPMSG_BUF_BYTES 512U
#define HISP200_POOL_FW_DA 0x16600000U
#define HISP200_POOL_FW_BYTES 0x02a00000U
#define HISP200_POOL_ISP_FW_DA 0x19000000U
#define HISP200_POOL_ISP_FW_BYTES 0x02300000U
#define HISP200_POOL_ISP_DA 0x21ac0000U
#define HISP200_POOL_ISP_BYTES 0x0b900000U
#define HISP200_POOL_MPU_BYTES 0x09f00000U
#define HISP200_CAMERA_TUNING_BYTES 0x001a2c98U
#define HISP200_CAMERA_TUNING_DA 0x1b310000U
#define HISP200_PREVIEW_WIDTH 1440U
#define HISP200_PREVIEW_HEIGHT 1080U
#define HISP200_FRONT_PREVIEW_WIDTH 1280U
#define HISP200_FRONT_PREVIEW_HEIGHT 960U
#define HISP200_PREVIEW_BYTES 0x320000U
#define HISP200_WIDE_PREVIEW_STRIDE 1472U
#define HISP200_USECASE_INITIAL 100U
#define HISP200_SELECT_PREVIEW 192U

/* EMUI 9's IOMMU flags 0x205, 0x7 and 0x3. The firmware expects these
 * particular MAIR slots, including index 5 for non-cacheable shared RAM.
 */
#define HISP200_RO_EXEC (LYA_LPAE_PAGE_BASE | LYA_LPAE_PAGE_USER_NG | \
			 LYA_LPAE_PAGE_RO | (4ULL << 2))
#define HISP200_RW_CACHE (LYA_LPAE_PAGE_BASE | LYA_LPAE_PAGE_USER_NG | \
			  LYA_LPAE_PAGE_XN | (4ULL << 2))
#define HISP200_RW_NC (LYA_LPAE_PAGE_BASE | LYA_LPAE_PAGE_USER_NG | \
		       LYA_LPAE_PAGE_XN | (5ULL << 2))

#ifdef __KERNEL__
#include <linux/dma-mapping.h>
#include <linux/list.h>

struct firmware;

enum lya_hisp200_region_id {
	HISP200_REMAP,
	HISP200_MDH,
	HISP200_RDR,
	HISP200_IPC,
	HISP200_VRING_RX,
	HISP200_VRING_TX,
	HISP200_PREVIEW,
	HISP200_PREVIEW_TINY,
	HISP200_PREVIEW_AF,
	HISP200_PREVIEW_METADATA,
	HISP200_DMA_REGIONS,
};

struct lya_hisp200_region {
	void *cpu;
	dma_addr_t dma;
};

struct lya_hisp200_memory {
	struct device *dev;
	struct lya_dss_table *table;
	struct lya_hisp200_region regions[HISP200_DMA_REGIONS];
	struct list_head image_pages;
	u16 rx_consumed;
	u32 probe_camera_id;
	u32 camera_id;
	bool camera_pools;
	bool camera_tuning;
	bool wide_pair;
};

#define HISP200_NAME_BYTES 32

/* Firmware camera IDs. Android Camera2 uses a separate ID namespace. */
enum lya_hisp200_camera_id {
	HISP200_IMX600,
	HISP200_IMX576,
	HISP200_IMX350,
	HISP200_OV08A10,
	HISP200_CAMERA_COUNT,
};

enum lya_hisp200_sensor_probe {
	HISP200_VALIDATE_ROUTE,
	HISP200_PROBE_IMX600,
	HISP200_PROBE_IMX576,
};

struct lya_hisp200_probe_result {
	char sensor[HISP200_NAME_BYTES + 1];
	s32 status;
	u32 version;
	u32 endpoint;
	u32 width;
	u32 height;
};

enum lya_hisp200_camera_command {
	HISP200_CAMERA_ACQUIRE = 0x1001,
	HISP200_CAMERA_RELEASE = 0x1002,
	HISP200_CAMERA_USECASE = 0x1003,
	HISP200_CAMERA_REQUEST = 0x1005,
	HISP200_CAMERA_MAP = 0x1007,
	HISP200_CAMERA_EXTEND_SET = 0x1010,
	HISP200_CAMERA_STREAM_ON = 0x101b,
	HISP200_CAMERA_STREAM_OFF = 0x101c,
	HISP200_CAMERA_POOL_INIT = 0x102a,
	HISP200_CAMERA_CONNECT = 0x1046,
};

struct lya_hisp200_preview_result {
	u32 camera_id;
	struct lya_hisp200_probe_result stream;
	u32 frame_number;
	u32 address;
	u32 width;
	u32 height;
	u32 stride;
	u32 format;
	u32 valid;
	s32 status;
	bool have_stream;
	bool have_frame;
};

/* On success, all pages belong to mem. Only an unpublished table can be freed.
 * Callers must serialize preparation, any later hardware use and destruction.
 */
struct lya_hisp200_memory *lya_hisp200_memory_prepare(struct device *dev,
						     const struct firmware *fw,
						     u32 camera_id, bool camera_pools,
					     const struct firmware *tuning, const struct firmware *primary_tuning,
						     bool preview);
int lya_hisp200_memory_poll_ready(struct lya_hisp200_memory *mem);
int lya_hisp200_memory_send_capability_probe(struct lya_hisp200_memory *mem,
					    enum lya_hisp200_sensor_probe sensor);
int lya_hisp200_memory_poll_capability_probe(struct lya_hisp200_memory *mem,
					     struct lya_hisp200_probe_result *result);
int lya_hisp200_memory_send_camera_command(struct lya_hisp200_memory *mem,
					    enum lya_hisp200_camera_command command,
					    const char *sensor);
int lya_hisp200_memory_poll_camera_reply(struct lya_hisp200_memory *mem,
					 enum lya_hisp200_camera_command command,
					 u32 subcommand,
					 struct lya_hisp200_probe_result *result);
int lya_hisp200_memory_select_preview(struct lya_hisp200_memory *mem, u32 camera);
int lya_hisp200_memory_send_preview(struct lya_hisp200_memory *mem);
int lya_hisp200_memory_request_preview(struct lya_hisp200_memory *mem, u32 frame_number,
				       bool stats_only);
int lya_hisp200_memory_poll_preview(struct lya_hisp200_memory *mem,
				   struct lya_hisp200_preview_result *result);
int lya_hisp200_memory_poll_hotplug(struct lya_hisp200_memory *mem,
				   struct lya_hisp200_preview_result *primary,
				   struct lya_hisp200_probe_result *wide);
int lya_hisp200_preview_size(const struct lya_hisp200_preview_result *result);
int lya_hisp200_memory_free(struct lya_hisp200_memory *mem);
#endif
#endif
