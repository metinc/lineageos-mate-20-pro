// SPDX-License-Identifier: GPL-2.0-only
/* Included after kbase_api_mem_import in the LYA Job Manager build. */
struct lya_kbase_huawei_import {
	union kbase_ioctl_mem_import import;
	u64 header_page_number;
};

#define LYA_KBASE_HUAWEI_IMPORT _IOWR(KBASE_IOCTL_TYPE, 22, struct lya_kbase_huawei_import)

static inline int check_padding_LYA_KBASE_HUAWEI_IMPORT(struct lya_kbase_huawei_import *request)
{
	/* The first 24 bytes have the same layouts and padding rules as R52. */
	return check_padding_KBASE_IOCTL_MEM_IMPORT(&request->import);
}

static int lya_kbase_huawei_import(struct kbase_context *kctx,
				  struct lya_kbase_huawei_import *request)
{
	const base_mem_alloc_flags flags = request->import.in.flags;
	int ret;

	/* Huawei uses bit 26 and the appended page count for scrambling.
	 * Accept ordinary DMA-BUFs with neither field set. Protected and
	 * scrambled imports require the matching hardware and heap path.
	 */
	if (request->import.in.type != BASE_MEM_IMPORT_TYPE_UMM || request->header_page_number ||
	    flags & (LYA_KBASE_HUAWEI_SCRAMBLE | BASE_MEM_PROTECTED))
		return -EOPNOTSUPP;

	ret = kbase_api_mem_import(kctx, &request->import);
	if (!ret)
		dev_info_once(kctx->kbdev->dev, "Huawei linear DMA-BUF import accepted\n");
	return ret;
}
