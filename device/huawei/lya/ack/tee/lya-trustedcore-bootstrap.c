// SPDX-License-Identifier: GPL-2.0-only
/* Original CFC registration and root-response contract, not an SMC transport. */
#include <linux/crc32.h>
#include <linux/errno.h>
#include <linux/string.h>
#include "lya-trustedcore-bootstrap.h"

static bool region_end(__u64 start, __u64 bytes, __u64 *end)
{
	if (!start || !bytes || start > ~0ULL - bytes)
		return false;
	*end = start + bytes;
	return true;
}

static bool overlaps(__u64 a, __u64 ae, __u64 b, __u64 be)
{
	return a < be && b < ae;
}

int lya_tc_bootstrap_prepare(struct lya_tc_bootstrap *s, void *page,
		__u64 page_phys, unsigned int bytes,
		const struct lya_tc_bootstrap_regions *r)
{
	struct lya_tc_cfc_registration request;
	__u64 qe, re, ce;
	unsigned int i;

	if (!s || !page || !r || bytes != LYA_TC_QUEUE_ALLOCATION_SIZE ||
	    ((unsigned long)page & 4095) || (page_phys & 4095))
		return -EINVAL;
	if (s->phase != LYA_TC_BOOT_NEW)
		return -EBUSY;
	if (r->rules_bytes != LYA_TC_CFC_RULE_BYTES ||
	    r->code_bytes != LYA_TC_CFC_CODE_BYTES ||
	    (r->rules_phys & 4095) || (r->code_phys & (LYA_TC_CFC_CODE_BYTES - 1)) ||
	    !region_end(page_phys, bytes, &qe) ||
	    !region_end(r->rules_phys, r->rules_bytes, &re) ||
	    !region_end(r->code_phys, r->code_bytes, &ce) ||
	    overlaps(page_phys, qe, r->rules_phys, re) ||
	    overlaps(page_phys, qe, r->code_phys, ce) ||
	    overlaps(r->rules_phys, re, r->code_phys, ce))
		return -EINVAL;
	/* Refuse to overwrite an in-flight/previously used queue or its tail. */
	for (i = 0; i < bytes; ++i)
		if (((const __u8 *)page)[i])
			return -EBUSY;
	request = (struct lya_tc_cfc_registration) {
		.magic = LYA_TC_CFC_INFO_MAGIC,
		.address = r->rules_phys, .size = r->rules_bytes,
		.cfc_area_start = r->code_phys, .cfc_area_stop = ce,
	};
	s->queue = page;
	s->queue_phys = page_phys;
	memcpy(s->queue->out, &request, sizeof(request));
	s->cfc_enabled = false;
	memzero_explicit(&s->root, sizeof(s->root));
	s->phase = LYA_TC_BOOT_PREPARED;
	return 0;
}

int lya_tc_bootstrap_publish(struct lya_tc_bootstrap *s, unsigned int cpu)
{
	if (!s || !s->queue)
		return -EINVAL;
	if (s->phase != LYA_TC_BOOT_PREPARED)
		return -EBUSY;
	if (cpu != 0)
		return -EXDEV;
	/* Publication is irreversible without a firmware shutdown protocol.
	 * A timeout must never make the shared page reclaimable again.
	 */
	s->phase = LYA_TC_BOOT_PUBLISHED;
	return 0;
}

int lya_tc_bootstrap_consume(struct lya_tc_bootstrap *s)
{
	__u32 expected_crc, flag;
	int ret = 0;

	if (!s || !s->queue)
		return -EINVAL;
	if (s->phase != LYA_TC_BOOT_PUBLISHED)
		return -EBUSY;
	/* Packed queue out[] starts at offset2031; never dereference a u32
	 * cast there. memcpy also makes the deliberately unaligned ABI explicit.
	 */
	memcpy(&expected_crc, s->queue->in, sizeof(expected_crc));
	memcpy(&s->root, (const __u8 *)s->queue->in + sizeof(expected_crc), sizeof(s->root));
	memcpy(&flag, s->queue->out, sizeof(flag));
	if (crc32_le(0, &s->root, sizeof(s->root)) != expected_crc)
		ret = -EBADMSG;
	else if (flag == LYA_TC_CFC_DISABLED)
		ret = -EACCES;
	else if (flag != LYA_TC_CFC_ENABLED)
		ret = -EPROTO;
	/* Consume the bootstrap-only mailbox even when either check fails.
	 * Do not leave stale key bytes in the later reusable command arrays.
	 */
	memzero_explicit(s->queue->in, sizeof(s->queue->in));
	memzero_explicit(s->queue->out, sizeof(s->queue->out));
	if (ret) {
		memzero_explicit(&s->root, sizeof(s->root));
		s->cfc_enabled = false;
		s->phase = LYA_TC_BOOT_POISONED;
		return ret;
	}
	s->cfc_enabled = true;
	s->phase = LYA_TC_BOOT_READY;
	return 0;
}

bool lya_tc_bootstrap_page_releasable(const struct lya_tc_bootstrap *s)
{
	return s && (s->phase == LYA_TC_BOOT_NEW || s->phase == LYA_TC_BOOT_PREPARED);
}
