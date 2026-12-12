/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef EROFS_HUAWEI_VLE_H
#define EROFS_HUAWEI_VLE_H
/* Huawei 4.9 EROFS_FS_HUAWEI_EXTENSION full-index packing, not modern HEAD2.
 * The caller must explicitly opt in and reject non-legacy superblocks.
 */
static inline int erofs_huawei_vle_super_valid(unsigned int bits,
		unsigned int compat, unsigned int incompat)
{
	return bits == 12 && !compat && !incompat;
}

struct erofs_huawei_vle_index {
	unsigned int head_distance;
	unsigned int tail_distance;
	unsigned int clusterofs;
};

static inline int erofs_huawei_vle_decode(unsigned int advise,
		unsigned int offset, unsigned long lcn, unsigned int clusterbits,
		struct erofs_huawei_vle_index *out)
{
	struct erofs_huawei_vle_index index;

	if (clusterbits != 12 || advise > 65535 || offset > 65535 ||
	    (advise & 15) != 3)
		return -1;
	index.head_distance = (offset >> 12) | (((advise >> 4) & 15) << 4);
	if (index.head_distance > lcn)
		return -1;
	index.tail_distance = advise >> 8;
	index.clusterofs = offset & 4095;
	*out = index;
	return 0;
}
#endif
