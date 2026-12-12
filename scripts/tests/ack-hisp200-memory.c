// SPDX-License-Identifier: GPL-2.0-only
#include <linux/bitops.h>
#include <linux/device.h>
#include <linux/err.h>
#include <linux/firmware.h>
#include <linux/init.h>
#include <linux/mm.h>
#include <linux/reboot.h>
#include <linux/unaligned.h>
#include <linux/vmalloc.h>
#include <uapi/linux/virtio_ring.h>
#include "lya-hisp200-memory.h"

static u64 entry(const struct lya_dss_table *t, u64 va)
{
	const struct lya_dss_table_page *leaf = &t->leaf[va >> 30][(va >> 21) & 511];

	return leaf->cpu ? leaf->cpu[(va >> 12) & 511] : 0;
}

static int verify_region(const struct lya_dss_table *t, u64 va, u64 attrs,
			 const u8 *data, size_t copied, size_t map)
{
	size_t off;
	const u64 phys_mask = GENMASK_ULL(39, 12);

	for (off = 0; off < map; off += PAGE_SIZE) {
		u64 pte = entry(t, va + off);
		size_t initialized = off < copied ? min_t(size_t, copied - off, PAGE_SIZE) : 0;
		const u8 *p;

		if ((pte & ~phys_mask) != attrs || !(pte & phys_mask))
			return -EINVAL;
		p = phys_to_virt(pte & phys_mask);
		if (initialized && memcmp(p, data + off, initialized))
			return -EBADMSG;
		if (memchr_inv(p + initialized, 0, PAGE_SIZE - initialized))
			return -EUCLEAN;
	}
	return 0;
}

static int verify_transport(const struct lya_hisp200_memory *m, const u8 *image)
{
	static const u32 clock_rates[] = {
		300000000, 166000000, 19200000, 166000000, 166000000, 166000000, 0,
	};
	const u64 phys_mask = GENMASK_ULL(39, 12);
	const struct lya_hisp200_region *remap = &m->regions[HISP200_REMAP];
	const u8 *params = remap->cpu + HISP200_BOOTWARE_BYTES;
	struct vring rx, tx;
	unsigned int i;

	if (memcmp(remap->cpu, image, HISP200_BOOTWARE_BYTES) ||
	    (entry(m->table, HISP200_BOOTWARE_DA) & phys_mask) != remap->dma ||
	    entry(m->table, HISP200_BOOTWARE_DA + HISP200_BOOTWARE_BYTES) ||
	    !IS_ALIGNED(remap->dma, HISP200_REMAP_BYTES) ||
	    entry(m->table, HISP200_SHARED_DA) !=
		((remap->dma + HISP200_BOOTWARE_BYTES) | HISP200_RW_NC) ||
	    get_unaligned_le32(params + 4) != 19200000 ||
	    get_unaligned_le32(params + 12) != 1 ||
	    get_unaligned_le32(params + 104) != 0x80000007 ||
	    get_unaligned_le64(params + 112) != remap->dma ||
	    get_unaligned_le64(params + 120) != m->table->root.phys ||
	    get_unaligned_le64(params + 168) != m->regions[HISP200_MDH].dma)
		return -EINVAL;
	for (i = 0; i < ARRAY_SIZE(clock_rates); i++)
		if (get_unaligned_le32(params + 212 + i * sizeof(u32)) != clock_rates[i])
			return -EINVAL;

	if (entry(m->table, HISP200_MDH_DA) != (m->regions[HISP200_MDH].dma | HISP200_RW_CACHE) ||
	    entry(m->table, HISP200_RDR_DA) != (m->regions[HISP200_RDR].dma | HISP200_RW_CACHE) ||
	    entry(m->table, HISP200_RDR_DA + HISP200_RDR_BYTES - PAGE_SIZE) !=
		((m->regions[HISP200_RDR].dma + HISP200_RDR_BYTES - PAGE_SIZE) | HISP200_RW_CACHE) ||
	    entry(m->table, HISP200_RDR_DA + HISP200_RDR_BYTES) ||
	    memchr_inv(m->regions[HISP200_RDR].cpu, 0, HISP200_RDR_BYTES) ||
	    entry(m->table, HISP200_IPC_DA) != (m->regions[HISP200_IPC].dma | HISP200_RW_NC) ||
	    entry(m->table, HISP200_VRING_RX_DA) != (m->regions[HISP200_VRING_RX].dma | HISP200_RW_NC) ||
	    entry(m->table, HISP200_VRING_TX_DA) != (m->regions[HISP200_VRING_TX].dma | HISP200_RW_NC))
		return -EINVAL;

	vring_init(&rx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_RX].cpu, PAGE_SIZE);
	vring_init(&tx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	if (vring_size(HISP200_VRING_ENTRIES, PAGE_SIZE) > HISP200_VRING_BYTES ||
	    le16_to_cpu(rx.avail->idx) != HISP200_VRING_ENTRIES || rx.used->idx || tx.used->idx ||
	    tx.avail->idx || le16_to_cpu(tx.avail->flags) != VRING_AVAIL_F_NO_INTERRUPT)
		return -EINVAL;
	for (i = 0; i < HISP200_VRING_ENTRIES; i++) {
		if (le64_to_cpu(rx.desc[i].addr) != HISP200_IPC_DA + i * HISP200_RPMSG_BUF_BYTES ||
		    le32_to_cpu(rx.desc[i].len) != HISP200_RPMSG_BUF_BYTES ||
		    le16_to_cpu(rx.desc[i].flags) != VRING_DESC_F_WRITE ||
		    le16_to_cpu(rx.avail->ring[i]) != i)
			return -EINVAL;
	}
	return 0;
}

static int verify_capability_probe(struct lya_hisp200_memory *m, struct vring *rx)
{
	const unsigned int offset = HISP200_VRING_ENTRIES * HISP200_RPMSG_BUF_BYTES;
	u8 *ipc = m->regions[HISP200_IPC].cpu;
	u8 *request = ipc + offset;
	u8 *response = ipc + 2 * HISP200_RPMSG_BUF_BYTES;
	struct lya_hisp200_probe_result result;
	struct vring tx;

	vring_init(&tx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	if (lya_hisp200_memory_send_capability_probe(m, HISP200_VALIDATE_ROUTE) ||
	    le64_to_cpu(tx.desc[0].addr) != HISP200_IPC_DA + offset ||
	    le32_to_cpu(tx.desc[0].len) != 488 || tx.desc[0].flags ||
	    le16_to_cpu(tx.avail->idx) != 1 || tx.avail->ring[0] ||
	    get_unaligned_le32(request) != 1024 || get_unaligned_le32(request + 4) != 60 ||
	    get_unaligned_le16(request + 12) != 472 || get_unaligned_le32(request + 16) != 472 ||
	    get_unaligned_le32(request + 20) != 0x1000 || get_unaligned_le32(request + 24) != 1 ||
	    get_unaligned_le32(request + 40) != U32_MAX || get_unaligned_le32(request + 108))
		return -EINVAL;
	tx.avail->idx = cpu_to_le16(HISP200_VRING_ENTRIES);
	if (lya_hisp200_memory_send_capability_probe(m, HISP200_VALIDATE_ROUTE) != -EBUSY)
		return -EINVAL;
	tx.avail->idx = cpu_to_le16(1);
	put_unaligned_le32(60, response);
	put_unaligned_le32(1024, response + 4);
	put_unaligned_le16(472, response + 12);
	put_unaligned_le32(472, response + 16);
	put_unaligned_le32(0x2000, response + 20);
	put_unaligned_le32(1, response + 24);
	put_unaligned_le32((u32)-3, response + 104);
	rx->used->ring[2].id = cpu_to_le32(2);
	rx->used->ring[2].len = cpu_to_le32(488);
	rx->used->idx = cpu_to_le16(3);
	if (lya_hisp200_memory_poll_capability_probe(m, &result) ||
	    result.status != -3 || m->rx_consumed != 3)
		return -EINVAL;

	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_capability_probe(m, HISP200_PROBE_IMX600) ||
	    le16_to_cpu(tx.avail->idx) != 2 || le16_to_cpu(tx.avail->ring[1]) != 1 ||
	    get_unaligned_le32(request + 32) || get_unaligned_le32(request + 36) ||
	    get_unaligned_le32(request + 40) || strcmp((char *)request + 44, "LYA") ||
	    strcmp((char *)request + 76, "IMX600HYBRID") || get_unaligned_le32(request + 108))
		return -EINVAL;

	memcpy(response + HISP200_RPMSG_BUF_BYTES, response, HISP200_RPMSG_BUF_BYTES);
	response += HISP200_RPMSG_BUF_BYTES;
	memcpy(response + 68, "IMX600HYBRID", sizeof("IMX600HYBRID"));
	put_unaligned_le32(0, response + 104);
	put_unaligned_le32(0x1234, response + 108);
	rx->used->ring[3].id = cpu_to_le32(3);
	rx->used->ring[3].len = cpu_to_le32(488);
	rx->used->idx = cpu_to_le16(4);
	if (lya_hisp200_memory_poll_capability_probe(m, &result) ||
	    result.status || strcmp(result.sensor, "IMX600HYBRID") ||
	    result.version != 0x1234 || m->rx_consumed != 4)
		return -EINVAL;

	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_ACQUIRE, result.sensor) ||
	    le16_to_cpu(tx.avail->idx) != 3 || le16_to_cpu(tx.avail->ring[2]) != 2 ||
	    get_unaligned_le32(request + 20) != 0x1001 ||
	    get_unaligned_le32(request + 24) != 2 ||
	    get_unaligned_le32(request + 44) != 1 ||
	    get_unaligned_le32(request + 52) != 1 ||
	    get_unaligned_le32(request + 56) != 1 ||
	    get_unaligned_le32(request + 60) != 80000000 ||
	    strcmp((char *)request + 68, "IMX600HYBRID") ||
	    strcmp((char *)request + 100, "LYA") ||
	    get_unaligned_le32(request + 168) != (m->camera_tuning ? HISP200_CAMERA_TUNING_DA : 0) ||
	    get_unaligned_le32(request + 172) != (m->camera_tuning ? HISP200_CAMERA_TUNING_BYTES : 0))
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_RELEASE, NULL) ||
	    le16_to_cpu(tx.avail->idx) != 4 || le16_to_cpu(tx.avail->ring[3]) != 3 ||
	    get_unaligned_le32(request + 20) != 0x1002 ||
	    get_unaligned_le32(request + 24) != 3 ||
	    get_unaligned_le32(request + 32))
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_POOL_INIT, NULL) ||
	    get_unaligned_le32(request + 20) != 0x102a ||
	    get_unaligned_le32(request + 32) != HISP200_POOL_FW_DA ||
	    get_unaligned_le32(request + 36) != HISP200_POOL_MPU_BYTES ||
	    get_unaligned_le32(request + 40) != 7)
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_MAP, NULL) ||
	    get_unaligned_le32(request + 20) != 0x1007 ||
	    get_unaligned_le32(request + 32) ||
	    get_unaligned_le32(request + 36) != 4 ||
	    get_unaligned_le32(request + 40) != HISP200_POOL_FW_DA ||
	    get_unaligned_le32(request + 48) != HISP200_POOL_FW_BYTES ||
	    get_unaligned_le32(request + 56) != HISP200_POOL_ISP_FW_DA ||
	    get_unaligned_le32(request + 64) != HISP200_POOL_ISP_FW_BYTES ||
	    get_unaligned_le32(request + 68) != 1 ||
	    get_unaligned_le32(request + 72) != HISP200_POOL_ISP_DA ||
	    get_unaligned_le32(request + 80) != HISP200_POOL_ISP_BYTES ||
	    get_unaligned_le32(request + 84) != 2 ||
	    get_unaligned_le32(request + 88) != HISP200_MDH_DA ||
	    get_unaligned_le32(request + 96) != HISP200_MDH_BYTES ||
	    get_unaligned_le32(request + 100) != 3)
		return -EINVAL;
	memcpy(response + HISP200_RPMSG_BUF_BYTES, response, HISP200_RPMSG_BUF_BYTES);
	response += HISP200_RPMSG_BUF_BYTES;
	put_unaligned_le32(2048, response);
	put_unaligned_le32(0x2007, response + 20);
	put_unaligned_le32(get_unaligned_le32(request + 24), response + 24);
	put_unaligned_le32((u32)-38, response + 36);
	rx->used->ring[4].id = cpu_to_le32(4);
	rx->used->ring[4].len = cpu_to_le32(488);
	rx->used->idx = cpu_to_le16(5);
	if (lya_hisp200_memory_poll_camera_reply(m, HISP200_CAMERA_MAP, 0, &result) ||
	    result.status != -38 || result.endpoint != 2048)
		return -EINVAL;
	return 0;
}

static int verify_announcement(struct lya_hisp200_memory *m)
{
	u8 *msg = m->regions[HISP200_IPC].cpu;
	u8 *request, *reply;
	struct vring rx, tx;
	struct lya_hisp200_probe_result front = {};

	vring_init(&rx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_RX].cpu, PAGE_SIZE);
	if (lya_hisp200_memory_poll_ready(m) != -EAGAIN)
		return -EINVAL;

	/* An unrelated service on the same channel must not signal readiness. */
	put_unaligned_le32(53, msg + 4);
	put_unaligned_le16(40, msg + 12);
	memcpy(msg + 16, "rpmsg-other", sizeof("rpmsg-other"));
	put_unaligned_le32(60, msg + 48);
	rx.used->ring[0].len = cpu_to_le32(56);
	rx.used->idx = cpu_to_le16(1);
	if (lya_hisp200_memory_poll_ready(m) != -EAGAIN || m->rx_consumed != 1)
		return -EINVAL;

	msg += HISP200_RPMSG_BUF_BYTES;
	put_unaligned_le32(53, msg + 4);
	put_unaligned_le16(40, msg + 12);
	memcpy(msg + 16, "rpmsg-hisi", sizeof("rpmsg-hisi"));
	put_unaligned_le32(60, msg + 48);
	rx.used->ring[1].id = cpu_to_le32(1);
	rx.used->ring[1].len = cpu_to_le32(56);
	rx.used->idx = cpu_to_le16(2);
	if (lya_hisp200_memory_poll_ready(m) || m->rx_consumed != 2 ||
	    le16_to_cpu(rx.avail->idx) != HISP200_VRING_ENTRIES + 2)
		return -EINVAL;
	if (verify_capability_probe(m, &rx))
		return -EINVAL;

	vring_init(&tx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	request = m->regions[HISP200_IPC].cpu +
		(HISP200_VRING_ENTRIES + le16_to_cpu(tx.avail->idx)) * HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_capability_probe(m, HISP200_PROBE_IMX576) ||
	    get_unaligned_le32(request + 32) != 1 || get_unaligned_le32(request + 36) ||
	    get_unaligned_le32(request + 40) != 1 || strcmp((char *)request + 76, "IMX576"))
		return -EINVAL;

	reply = m->regions[HISP200_IPC].cpu + 5 * HISP200_RPMSG_BUF_BYTES;
	put_unaligned_le32(1024, reply + 4);
	put_unaligned_le16(472, reply + 12);
	put_unaligned_le32(0x2000, reply + 20);
	put_unaligned_le32(1, reply + 24);
	memcpy(reply + 68, "IMX576", sizeof("IMX576"));
	rx.used->ring[5].id = cpu_to_le32(5);
	rx.used->ring[5].len = cpu_to_le32(488);
	rx.used->idx = cpu_to_le16(6);
	if (lya_hisp200_memory_poll_capability_probe(m, &front) != -EAGAIN)
		return -EINVAL;

	memcpy(reply + HISP200_RPMSG_BUF_BYTES, reply, HISP200_RPMSG_BUF_BYTES);
	put_unaligned_le32(1, reply + HISP200_RPMSG_BUF_BYTES + 32);
	rx.used->ring[6].id = cpu_to_le32(6);
	rx.used->ring[6].len = cpu_to_le32(488);
	rx.used->idx = cpu_to_le16(7);
	if (lya_hisp200_memory_poll_capability_probe(m, &front) ||
	    front.status || strcmp(front.sensor, "IMX576") || m->rx_consumed != 7)
		return -EINVAL;

	rx.used->ring[7].id = cpu_to_le32(HISP200_VRING_ENTRIES);
	rx.used->ring[7].len = cpu_to_le32(56);
	rx.used->idx = cpu_to_le16(8);
	if (lya_hisp200_memory_poll_ready(m) != -EPROTO || m->rx_consumed != 7)
		return -EINVAL;

	rx.used->idx = cpu_to_le16(HISP200_VRING_ENTRIES + 8);
	return lya_hisp200_memory_poll_ready(m) == -EPROTO ? 0 : -EINVAL;
}

static int verify_usecase_packets(struct lya_hisp200_memory *m)
{
	static const u32 raw_widths[] = {7296, 2816, 5120, 3264};
	static const u32 raw_heights[] = {5472, 2112, 3840, 2448};
	struct vring tx;
	const u8 *ipc = m->regions[HISP200_IPC].cpu;
	const u8 *request;
	bool front = m->camera_id == HISP200_IMX576;
	bool wide = m->camera_id == HISP200_IMX350;
	u32 master = m->wide_pair ? HISP200_IMX600 : m->camera_id;
	bool hotplug = m->wide_pair && wide;
	u32 slave = hotplug ? HISP200_IMX350 : 0;

	if (!m->camera_tuning)
		return lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_USECASE, NULL) ==
			-ENOENT ? 0 : -EINVAL;
	vring_init(&tx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	request = ipc + (HISP200_VRING_ENTRIES + le16_to_cpu(tx.avail->idx)) *
		HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_EXTEND_SET, NULL) ||
	    get_unaligned_le32(request + 20) != 0x1010 ||
	    get_unaligned_le32(request + 32) != 100 ||
	    get_unaligned_le32(request + 36) != 1 ||
	    get_unaligned_le32(request + 40) != master ||
	    get_unaligned_le32(request + 32 + 0x1c) != master ||
	    get_unaligned_le32(request + 32 + 0x4c) != 1 ||
	    get_unaligned_le32(request + 32 + 0x5c) != master ||
	    get_unaligned_le32(request + 32 + 0x8c) != 1 ||
	    get_unaligned_le32(request + 32 + 0x10) != hotplug ||
	    get_unaligned_le32(request + 32 + 0x28) != slave ||
	    get_unaligned_le32(request + 32 + 0x40) != hotplug ||
	    get_unaligned_le32(request + 32 + 0x50) != hotplug ||
	    get_unaligned_le32(request + 32 + 0x68) != slave ||
	    get_unaligned_le32(request + 32 + 0x80) != hotplug ||
	    get_unaligned_le32(request + 32 + 0x90) != m->wide_pair ||
	    get_unaligned_le32(request + 32 + 0xa0) != hotplug)
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_USECASE, NULL) ||
	    get_unaligned_le32(request + 20) != 0x1003 ||
	    get_unaligned_le32(request + 32) != m->camera_id ||
	    get_unaligned_le32(request + 36) != (front ? 0 : BIT(13)) ||
	    get_unaligned_le32(request + 40) != (front ? 5 : 6) ||
	    get_unaligned_le32(request + 72) != raw_widths[m->camera_id] ||
	    get_unaligned_le32(request + 76) != raw_heights[m->camera_id] ||
	    get_unaligned_le32(request + 96) != (front ? 1280 : 1440) ||
	    get_unaligned_le32(request + 100) != (front ? 960 : 1080) ||
	    get_unaligned_le32(request + 104) != (wide ? HISP200_WIDE_PREVIEW_STRIDE : 0) ||
	    get_unaligned_le32(request + 108) != (wide ? 4 : 6))
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_select_preview(m, m->camera_id) ||
	    get_unaligned_le32(request + 32) != HISP200_SELECT_PREVIEW ||
	    get_unaligned_le32(request + 40) != master ||
	    get_unaligned_le32(request + 48) != m->camera_id)
		return -EINVAL;
	return 0;
}

static int verify_secondary_connect(struct lya_hisp200_memory *m)
{
	struct vring tx;
	const u8 *request;
	bool tele = m->camera_id == HISP200_OV08A10;

	vring_init(&tx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	request = m->regions[HISP200_IPC].cpu +
		(HISP200_VRING_ENTRIES + le16_to_cpu(tx.avail->idx)) * HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_camera_command(m, HISP200_CAMERA_CONNECT, NULL) ||
	    get_unaligned_le32(request + 20) != 0x1046 ||
	    get_unaligned_le32(request + 32) != m->camera_id ||
	    get_unaligned_le32(request + 36) != (tele ? 1 : 2) ||
	    get_unaligned_le32(request + 40) != 2 ||
	    get_unaligned_le32(request + 44) != tele ||
	    get_unaligned_le32(request + 48) != (tele ? 3 : 2) ||
	    get_unaligned_le32(request + 52) ||
	    get_unaligned_le32(request + 56) ||
	    get_unaligned_le32(request + 60) != 80000000 ||
	    get_unaligned_le32(request + 64) != (tele ? 2 : 0))
		return -EINVAL;
	return 0;
}

static int verify_preview_packets(struct lya_hisp200_memory *m)
{
	struct lya_hisp200_preview_result result = {};
	struct lya_hisp200_probe_result wide = {};
	u8 *ipc = m->regions[HISP200_IPC].cpu;
	struct vring rx, tx;
	u8 *request;
	unsigned int i;

	if (!m->camera_tuning)
		return lya_hisp200_memory_send_preview(m) == -EOPNOTSUPP ? 0 : -EINVAL;
	vring_init(&tx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_TX].cpu, PAGE_SIZE);
	request = ipc + (HISP200_VRING_ENTRIES + le16_to_cpu(tx.avail->idx)) *
		HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_send_preview(m) || get_unaligned_le32(request + 20) != 0x101b)
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (get_unaligned_le32(request + 20) != 0x1005 ||
	    get_unaligned_le32(request + 36) != 3 ||
	    get_unaligned_le32(request + 40) != 0x4224 ||
	    get_unaligned_le32(request + 56) != 0x008d8000 ||
	    get_unaligned_le32(request + 68) != 0x003d0000 ||
	    get_unaligned_le32(request + 84) != 0x1d048000 ||
	    get_unaligned_le32(request + 108) != 0x1c3a0000)
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_request_preview(m, 1, false) ||
	    get_unaligned_le32(request + 108) != 0x1c478000)
		return -EINVAL;
	request += HISP200_RPMSG_BUF_BYTES;
	if (lya_hisp200_memory_request_preview(m, 12, false) ||
	    get_unaligned_le32(request + 108) != 0x1c3a0000)
		return -EINVAL;

	vring_init(&rx, HISP200_VRING_ENTRIES, m->regions[HISP200_VRING_RX].cpu, PAGE_SIZE);
	/* AF and preview can complete independently, before the stream-on reply. */
	for (i = 0; i < 3; i++) {
		u8 *reply = ipc + i * HISP200_RPMSG_BUF_BYTES;

		memset(reply, 0, HISP200_RPMSG_BUF_BYTES);
		put_unaligned_le32(2048, reply);
		put_unaligned_le32(1024, reply + 4);
		put_unaligned_le16(472, reply + 12);
		put_unaligned_le32(472, reply + 16);
		put_unaligned_le32(i == 2 ? 0x201b : 0x2005, reply + 20);
		put_unaligned_le32(i == 2 ? 0x1c : 6, reply + 24);
		rx.used->ring[i].id = cpu_to_le32(i);
		rx.used->ring[i].len = cpu_to_le32(488);
	}
	put_unaligned_le32(BIT(9), ipc + 40);
	ipc += HISP200_RPMSG_BUF_BYTES;
	put_unaligned_le32(BIT(2), ipc + 40);
	put_unaligned_le32(0x008d8000, ipc + 104);
	put_unaligned_le32(1440, ipc + 108);
	put_unaligned_le32(1080, ipc + 112);
	put_unaligned_le32(6, ipc + 120);
	put_unaligned_le32(1, ipc + 124);
	m->rx_consumed = 0;
	rx.used->idx = cpu_to_le16(1);
	if (lya_hisp200_memory_poll_preview(m, &result) != -EAGAIN || result.have_frame)
		return -EINVAL;
	rx.used->idx = cpu_to_le16(2);
	if (lya_hisp200_memory_poll_preview(m, &result) != -EAGAIN || !result.have_frame)
		return -EINVAL;
	rx.used->idx = cpu_to_le16(3);
	if (lya_hisp200_memory_poll_preview(m, &result) ||
	    lya_hisp200_preview_size(&result) != 1440 * 1080 * 3 / 2)
		return -EINVAL;
	result.stride = U32_MAX;
	if (lya_hisp200_preview_size(&result) != -EPROTO)
		return -EINVAL;

	/* Main preview completion and the wide stream-on reply can arrive in either order. */
	put_unaligned_le32(HISP200_IMX350, ipc + HISP200_RPMSG_BUF_BYTES + 32);
	result = (struct lya_hisp200_preview_result) {
		.camera_id = HISP200_IMX600, .have_stream = true,
	};
	m->rx_consumed = 1;
	if (lya_hisp200_memory_poll_hotplug(m, &result, &wide) ||
	    !result.have_frame || wide.endpoint)
		return -EINVAL;
	if (lya_hisp200_memory_poll_hotplug(m, &result, &wide) ||
	    !result.have_frame || wide.endpoint != 2048 || wide.status)
		return -EINVAL;

	wide = (struct lya_hisp200_probe_result) {};
	result.have_frame = false;
	rx.used->ring[1].id = cpu_to_le32(2);
	rx.used->ring[2].id = cpu_to_le32(1);
	m->rx_consumed = 1;
	if (lya_hisp200_memory_poll_hotplug(m, &result, &wide) ||
	    result.have_frame || wide.endpoint != 2048 || wide.status)
		return -EINVAL;
	if (lya_hisp200_memory_poll_hotplug(m, &result, &wide) ||
	    !result.have_frame || lya_hisp200_preview_size(&result) != 1440 * 1080 * 3 / 2)
		return -EINVAL;
	return 0;
}

static int run_fixture(struct device *dev, const struct firmware *fw, const struct firmware *tuning)
{
	struct lya_hisp200_memory *m;
	struct firmware corrupt;
	u8 *copy;
	int rc;

	corrupt = *fw;
	corrupt.size--;
	if (PTR_ERR(lya_hisp200_memory_prepare(dev, &corrupt, 0, false, NULL, NULL, false)) != -EINVAL)
		return -EINVAL;
	copy = vmalloc(fw->size);
	if (!copy)
		return -ENOMEM;
	memcpy(copy, fw->data, fw->size);
	copy[fw->size - 1] ^= 1;
	corrupt = *fw;
	corrupt.data = copy;
	rc = PTR_ERR(lya_hisp200_memory_prepare(dev, &corrupt, 0, false, NULL, NULL, false));
	vfree(copy);
	if (rc != -EBADMSG)
		return -EINVAL;

	if (tuning && PTR_ERR(lya_hisp200_memory_prepare(dev, fw, 1, true, tuning, NULL, true)) != -EBADMSG)
		return -EINVAL;
	m = lya_hisp200_memory_prepare(dev, fw, 0, true, tuning, NULL, tuning != NULL);
	if (IS_ERR(m))
		return PTR_ERR(m);
	rc = verify_region(m->table, HISP200_TEXT_DA, HISP200_RO_EXEC, fw->data,
			   HISP200_TEXT_BYTES, HISP200_TEXT_BYTES);
	if (!rc)
		rc = verify_region(m->table, HISP200_DATA_DA, HISP200_RW_CACHE,
				   fw->data + HISP200_TEXT_BYTES,
				   HISP200_DATA_FILE_BYTES, HISP200_DATA_BYTES);
	if (!rc)
		rc = verify_transport(m, fw->data);
	if (!rc)
		rc = verify_region(m->table, HISP200_POOL_FW_DA, HISP200_RW_CACHE,
				   NULL, 0, HISP200_POOL_FW_BYTES);
	if (!rc)
		rc = verify_region(m->table, HISP200_POOL_ISP_FW_DA, HISP200_RW_CACHE,
				   NULL, 0, HISP200_POOL_ISP_FW_BYTES);
	if (!rc)
		rc = verify_region(m->table, HISP200_POOL_ISP_DA, HISP200_RW_CACHE,
				   NULL, 0, HISP200_POOL_ISP_BYTES);
	if (!rc && tuning)
		rc = verify_region(m->table, HISP200_CAMERA_TUNING_DA, HISP200_RW_CACHE,
				   tuning->data, tuning->size, PAGE_ALIGN(tuning->size));
	if (!rc && tuning)
		rc = verify_region(m->table, 0x1dd63000, HISP200_RW_CACHE, NULL, 0, PAGE_SIZE);
	if (!rc && tuning)
		rc = verify_region(m->table, 0x1e5d3000, HISP200_RW_CACHE, NULL, 0, PAGE_SIZE);
	if (!rc && entry(m->table, HISP200_POOL_FW_DA + HISP200_POOL_MPU_BYTES))
		rc = -EINVAL;
	if (!rc)
		rc = verify_announcement(m);
	if (!rc)
		rc = verify_usecase_packets(m);
	if (!rc && tuning) {
		for (m->camera_id = HISP200_IMX576;
		     !rc && m->camera_id < HISP200_CAMERA_COUNT; m->camera_id++) {
			rc = verify_usecase_packets(m);
			if (!rc && m->camera_id >= HISP200_IMX350)
				rc = verify_secondary_connect(m);
		}
		if (!rc) {
			m->camera_id = HISP200_IMX600;
			m->wide_pair = true;
			rc = verify_usecase_packets(m);
			if (!rc) {
				m->camera_id = HISP200_IMX350;
				rc = verify_usecase_packets(m);
			}
			m->wide_pair = false;
		}
		m->camera_id = HISP200_IMX600;
	}
	if (!rc)
		rc = verify_preview_packets(m);
	m->table->published = true;
	if (lya_hisp200_memory_free(m) != -EINVAL)
		return -EFAULT;
	m->table->published = false;
	if (lya_hisp200_memory_free(m))
		return -EFAULT;
	return rc;
}

static int __init hisp200_fixture(void)
{
	const struct firmware *fw;
	const struct firmware *tuning = NULL;
	struct device *dev;
	int rc;

	dev = root_device_register("hisp200-fixture");
	if (IS_ERR(dev))
		return PTR_ERR(dev);
	rc = dma_coerce_mask_and_coherent(dev, DMA_BIT_MASK(32));
	if (!rc)
		rc = request_firmware_direct(&fw, "isp_firmware.bin", dev);
	if (!rc) {
		rc = request_firmware_direct(&tuning, "imx600-liteon-preview.bin", dev);
		if (!rc || rc == -ENOENT)
			rc = run_fixture(dev, fw, tuning);
		release_firmware(tuning);
		release_firmware(fw);
	}
	root_device_unregister(dev);
	pr_info("HISP200_MEMORY_FIXTURE_RESULT=%d\n", rc);
	kernel_power_off();
	return rc;
}
late_initcall(hisp200_fixture);
