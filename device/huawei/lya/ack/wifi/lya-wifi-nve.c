// SPDX-License-Identifier: GPL-2.0-only
/* Read-only NVE records for the LYA HI1103. */
#include <linux/device.h>
#include <linux/errno.h>
#include <linux/firmware.h>
#include <linux/mtd/hisi_nve_interface.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <asm/byteorder.h>

#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
#include <linux/lya-nvme.h>
#endif

#include "lya-wifi-nve.h"

#define LYA_WIFI_NV_FILE "huawei/lya/hi1103-nve.bin"
#define LYA_WIFI_NV_COUNT 19

/* Values in the snapshot are from the little-endian arm64 reference ioctl. */
struct lya_nv_record {
	__le32 status;
	__le32 operation;
	__le32 number;
	u8 name[8];
	__le32 valid_size;
	u8 data[104];
} __packed;

static DEFINE_MUTEX(lya_nv_lock);
static struct lya_nv_record *lya_records;

#ifdef CONFIG_HUAWEI_LYA_NVME_CALIBRATION
static struct lya_nv_record *lya_wifi_nve_records(struct device *dev)
{
	/* Stock NVE addresses these by number. Its request names can differ
	 * from the labels on disk, including the reserved oscillator records.
	 */
	static const struct {
		unsigned int number, size;
		char request[8], stored[9];
	} items[] = {
		{ 193, 12, "MACWLAN", "MACWLAN" },
		{ 235, 88, "XOA1A0", "RSV235" },
		{ 236, 32, "XOCOE", "RSV236" },
		{ 340, 104, "WINVRAM", "WINVRAM" },
		{ 352, 104, "BTCALNV", "BTCALNV" },
		{ 367, 104, "WITXCCK", "WITXCCK" },
		{ 368, 104, "WITXRF1", "WITXC1" },
		{ 369, 104, "W5GLOW0", "WITXBW0" },
		{ 370, 104, "W5GLOW1", "WITXBW1" },
		{ 384, 104, "WITXLC0", "WITXL0" },
		{ 385, 104, "WITXLC1", "WITXL1" },
		{ 386, 104, "W160MC0", "WITXO2G" },
		{ 387, 104, "W160MC1", "WITXO5G" },
		{ 396, 104, "WC0OFDM", "WIF20C0" },
		{ 397, 104, "WC1OFDM", "WIF20C1" },
		{ 398, 104, "C02G40M", "WIF40C0" },
		{ 399, 104, "C12G40M", "WIF40C1" },
		{ 400, 104, "WIC0CCK", "WICCKC0" },
		{ 401, 104, "WIC1CCK", "WICCKC1" },
	};
	struct lya_nv_record *records;
	unsigned int i;
	int ret;

	BUILD_BUG_ON(ARRAY_SIZE(items) != LYA_WIFI_NV_COUNT);
	records = kcalloc(ARRAY_SIZE(items), sizeof(*records), GFP_KERNEL);
	if (!records)
		return ERR_PTR(-ENOMEM);
	for (i = 0; i < ARRAY_SIZE(items); i++) {
		ret = lya_nvme_read(items[i].number, items[i].stored,
				    records[i].data, items[i].size);
		if (ret) {
			dev_err(dev, "WLAN NV record %u unavailable: %d\n", items[i].number, ret);
			kfree_sensitive(records);
			return ERR_PTR(ret);
		}
		records[i].operation = cpu_to_le32(NV_READ);
		records[i].number = cpu_to_le32(items[i].number);
		records[i].valid_size = cpu_to_le32(items[i].size);
		memcpy(records[i].name, items[i].request, sizeof(records[i].name));
	}
	return records;
}
#else
static struct lya_nv_record *lya_wifi_nve_records(struct device *dev)
{
	const struct firmware *fw;
	struct lya_nv_record *copy;
	unsigned int i, j;
	int ret;

	ret = request_firmware_direct(&fw, LYA_WIFI_NV_FILE, dev);
	if (ret)
		return ERR_PTR(ret);
	if (fw->size != LYA_WIFI_NV_COUNT * sizeof(*copy)) {
		ret = -EINVAL;
		goto out_firmware;
	}
	copy = kmemdup(fw->data, fw->size, GFP_KERNEL);
	if (!copy) {
		ret = -ENOMEM;
		goto out_firmware;
	}
	for (i = 0; i < LYA_WIFI_NV_COUNT; i++) {
		if (le32_to_cpu(copy[i].operation) != NV_READ ||
		    le32_to_cpu(copy[i].valid_size) > sizeof(copy[i].data)) {
			ret = -EINVAL;
			goto out_copy;
		}
		for (j = 0; j < i; j++) {
			if (copy[i].number == copy[j].number) {
				ret = -EINVAL;
				goto out_copy;
			}
		}
	}
	release_firmware(fw);
	return copy;

out_copy:
	kfree_sensitive(copy);
out_firmware:
	release_firmware(fw);
	return ERR_PTR(ret);
}
#endif

int lya_wifi_nve_load(struct device *dev)
{
	struct lya_nv_record *records;

	if (!dev)
		return -EINVAL;
	records = lya_wifi_nve_records(dev);
	if (IS_ERR(records))
		return PTR_ERR(records);
	mutex_lock(&lya_nv_lock);
	if (lya_records) {
		mutex_unlock(&lya_nv_lock);
		kfree_sensitive(records);
		return -EBUSY;
	}
	lya_records = records;
	mutex_unlock(&lya_nv_lock);
	return 0;
}
EXPORT_SYMBOL_GPL(lya_wifi_nve_load);

void lya_wifi_nve_release(void)
{
	mutex_lock(&lya_nv_lock);
	kfree_sensitive(lya_records);
	lya_records = NULL;
	mutex_unlock(&lya_nv_lock);
}
EXPORT_SYMBOL_GPL(lya_wifi_nve_release);

int hisi_nve_direct_access(struct hisi_nve_info_user *info)
{
	unsigned int i, size;
	int ret = -ENOENT;

	if (!info)
		return -EINVAL;
	if (info->nv_operation != NV_READ)
		return -EROFS;
	if (info->valid_size > sizeof(info->nv_data))
		return -EINVAL;
	mutex_lock(&lya_nv_lock);
	if (!lya_records) {
		ret = -ENODATA;
		goto out;
	}
	for (i = 0; i < LYA_WIFI_NV_COUNT; i++) {
		const struct lya_nv_record *record = &lya_records[i];

		if (le32_to_cpu(record->number) != info->nv_number)
			continue;
		if (info->nv_name[0] && strncmp(info->nv_name, record->name, sizeof(record->name))) {
			ret = -EINVAL;
			break;
		}
		ret = (s32)le32_to_cpu(record->status);
		if (ret)
			break;
		size = le32_to_cpu(record->valid_size);
		if (info->valid_size > size) {
			ret = -ERANGE;
			break;
		}
		if (!info->valid_size)
			info->valid_size = size;
		memset(info->nv_data, 0, sizeof(info->nv_data));
		memcpy(info->nv_data, record->data, info->valid_size);
		ret = 0;
		break;
	}
out:
	mutex_unlock(&lya_nv_lock);
	return ret;
}
EXPORT_SYMBOL_GPL(hisi_nve_direct_access);
MODULE_LICENSE("GPL");
