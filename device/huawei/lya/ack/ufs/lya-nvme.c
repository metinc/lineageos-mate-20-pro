// SPDX-License-Identifier: GPL-2.0-only
/* Read factory records from the newest valid Huawei runtime NVME slot. */
#include <linux/blkdev.h>
#include <linux/crc32.h>
#include <linux/device.h>
#include <linux/file.h>
#include <linux/fs.h>
#include <linux/lya-nvme.h>
#include <linux/mutex.h>
#include <linux/slab.h>
#include <linux/sizes.h>
#include <linux/unaligned.h>
#include <linux/vmalloc.h>

#define LYA_NVME_BYTES		(SZ_4M + SZ_1M)
#define LYA_NVME_SLOT_BYTES	SZ_128K
#define LYA_NVME_RUNTIME_SLOTS	7
#define LYA_NVME_ENTRY_BYTES	128
#define LYA_NVME_DATA_OFFSET	24
#define LYA_NVME_DATA_BYTES	104
#define LYA_NVME_NAME_BYTES	8
#define LYA_NVME_COUNT_OFFSET	44

static DEFINE_MUTEX(lya_nvme_lock);
static u8 *lya_nvme_slot;

static int lya_nvme_match(struct device *dev, const void *data)
{
	struct block_device *bdev = dev_to_bdev(dev);

	return bdev->bd_meta_info && bdev_nr_bytes(bdev) == LYA_NVME_BYTES &&
	       !strcmp(bdev->bd_meta_info->volname, "nvme");
}

static u32 lya_nvme_valid_age(const u8 *slot)
{
	static const char magic[] = "Hisi-NV-Partition";
	const u8 *header = slot + LYA_NVME_SLOT_BYTES - LYA_NVME_ENTRY_BYTES;
	u32 count = get_unaligned_le32(header + LYA_NVME_COUNT_OFFSET);
	u32 age = get_unaligned_le32(header + 124);
	unsigned int i;

	if (memcmp(header, magic, sizeof(magic)) || count <= 339 ||
	    count >= LYA_NVME_SLOT_BYTES / LYA_NVME_ENTRY_BYTES ||
	    get_unaligned_le32(header + 52) != 2 || !age)
		return 0;

	for (i = 0; i < count; i++) {
		const u8 *entry = slot + i * LYA_NVME_ENTRY_BYTES;
		u32 crc = crc32c(U32_MAX, entry, 20);

		crc = crc32c(crc, entry + LYA_NVME_DATA_OFFSET, LYA_NVME_DATA_BYTES);
		if (get_unaligned_le32(entry) != i ||
		    (crc ^ U32_MAX) != get_unaligned_le32(entry + 20))
			return 0;
	}
	return age;
}

static int lya_nvme_load_slot(void)
{
	struct device *dev;
	struct file *file;
	u8 *scratch, *best = NULL;
	u32 newest = 0;
	unsigned int i;
	int ret = -EBADMSG;

	dev = class_find_device(&block_class, NULL, NULL, lya_nvme_match);
	if (!dev)
		return -EPROBE_DEFER;
	file = bdev_file_open_by_dev(dev->devt, BLK_OPEN_READ, NULL, NULL);
	put_device(dev);
	if (IS_ERR(file))
		return PTR_ERR(file);
	scratch = kvmalloc(LYA_NVME_SLOT_BYTES, GFP_KERNEL);
	if (!scratch) {
		ret = -ENOMEM;
		goto out_file;
	}

	/* Slot zero holds update data, outside the installed runtime slots. */
	for (i = 1; i <= LYA_NVME_RUNTIME_SLOTS; i++) {
		loff_t pos = i * LYA_NVME_SLOT_BYTES;
		ssize_t bytes;
		u32 age;

		bytes = kernel_read(file, scratch, LYA_NVME_SLOT_BYTES, &pos);
		if (bytes != LYA_NVME_SLOT_BYTES) {
			ret = bytes < 0 ? bytes : -EIO;
			goto out;
		}
		age = lya_nvme_valid_age(scratch);
		if (age <= newest)
			continue;
		if (!best) {
			best = kvmalloc(LYA_NVME_SLOT_BYTES, GFP_KERNEL);
			if (!best) {
				ret = -ENOMEM;
				goto out;
			}
		}
		swap(best, scratch);
		newest = age;
	}
	if (best) {
		lya_nvme_slot = best;
		best = NULL;
		ret = 0;
	}
out:
	kvfree_sensitive(best, LYA_NVME_SLOT_BYTES);
	kvfree_sensitive(scratch, LYA_NVME_SLOT_BYTES);
out_file:
	fput(file);
	return ret;
}

int lya_nvme_read(unsigned int number, const char *name, void *data, size_t size)
{
	const u8 *entry, *header;
	u32 stored_size;
	int ret;

	if (!size || size > LYA_NVME_DATA_BYTES ||
	    strnlen(name, LYA_NVME_NAME_BYTES + 1) > LYA_NVME_NAME_BYTES)
		return -EINVAL;
	mutex_lock(&lya_nvme_lock);
	if (!lya_nvme_slot) {
		ret = lya_nvme_load_slot();
		if (ret)
			goto out;
	}
	header = lya_nvme_slot + LYA_NVME_SLOT_BYTES - LYA_NVME_ENTRY_BYTES;
	ret = -ENOENT;
	if (number >= get_unaligned_le32(header + LYA_NVME_COUNT_OFFSET))
		goto out;
	entry = lya_nvme_slot + number * LYA_NVME_ENTRY_BYTES;
	if (strncmp((const char *)entry + 4, name, LYA_NVME_NAME_BYTES))
		goto out;
	ret = -ERANGE;
	stored_size = get_unaligned_le32(entry + 16);
	if (stored_size < size || stored_size > LYA_NVME_DATA_BYTES)
		goto out;
	memcpy(data, entry + LYA_NVME_DATA_OFFSET, size);
	ret = 0;
out:
	mutex_unlock(&lya_nvme_lock);
	return ret;
}

int lya_nvme_read_battery(struct lya_nvme_battery *battery)
{
	__le32 state[6], calibration[4];
	int ret;

	ret = lya_nvme_read(316, "HICOUL", state, sizeof(state));
	if (ret)
		return ret;
	ret = lya_nvme_read(317, "BATCALI", calibration, sizeof(calibration));
	if (ret)
		return ret;
	if (memcmp(state + 1, calibration, sizeof(calibration)))
		return -EBADMSG;
	*battery = (struct lya_nvme_battery) {
		.cycles_hundredths = le32_to_cpu(state[0]),
		.v_gain = le32_to_cpu(state[1]),
		.v_offset = le32_to_cpu(state[2]),
		.c_gain = le32_to_cpu(state[3]),
		.c_offset = le32_to_cpu(state[4]),
		.learned_full_uah = le32_to_cpu(state[5]),
	};
	/* A gauge without a learned limit uses the nominal capacity model. */
	if ((battery->learned_full_uah && battery->learned_full_uah < 100000) ||
	    battery->learned_full_uah > 10000000 || battery->cycles_hundredths > 100000000 ||
	    battery->v_gain < 500000 || battery->v_gain > 2000000 ||
	    battery->c_gain < 500000 || battery->c_gain > 2000000 ||
	    battery->v_offset < -1000000 || battery->v_offset > 1000000 ||
	    battery->c_offset < -1000000 || battery->c_offset > 1000000)
		return -ERANGE;
	return 0;
}
