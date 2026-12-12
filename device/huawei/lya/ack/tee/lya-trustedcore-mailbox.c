// SPDX-License-Identifier: GPL-2.0-only
#include <linux/errno.h>
#include <linux/string.h>
#include "lya-trustedcore-mailbox.h"

#define MB_TEXT __attribute__((section(".cfc.text")))
#define MB_INTERIOR 0xffffU

static MB_TEXT bool mb_overlap(__u64 a, unsigned int as, __u64 b, unsigned int bs)
{
	return a < b + bs && b < a + as;
}
MB_TEXT int lya_tc_mailbox_prepare(struct lya_tc_mailbox *m, const struct lya_tc_bootstrap *boot,
		void *memory, __u64 physical, void *descriptor, __u64 descriptor_phys)
{
	__u64 va = (unsigned long)memory, da = (unsigned long)descriptor, qa;
	struct lya_tc_mailbox_descriptor *d = descriptor;

	if (!m || !boot || !memory || !descriptor ||
	    !physical || physical % LYA_TC_MAILBOX_BYTES || !descriptor_phys || descriptor_phys % 4096 ||
	    va % 4096 || da % 4096 || va > ~0ULL - LYA_TC_MAILBOX_BYTES || da > ~0ULL - 4096 ||
	    physical > ~0ULL - LYA_TC_MAILBOX_BYTES || descriptor_phys > ~0ULL - 4096)
		return -EINVAL;
	if (m->phase != LYA_TC_MAILBOX_NEW || m->memory || m->descriptor)
		return -EBUSY;
	qa = (unsigned long)boot->queue;
	if (boot->phase != LYA_TC_BOOT_READY || !boot->cfc_enabled || !qa || qa % 4096 || qa > ~0ULL - 4096 ||
	    !boot->queue_phys || boot->queue_phys % 4096 || boot->queue_phys > ~0ULL - 4096)
		return -EACCES;
	if (mb_overlap(physical, LYA_TC_MAILBOX_BYTES, descriptor_phys, 4096) ||
	    mb_overlap(physical, LYA_TC_MAILBOX_BYTES, boot->queue_phys, 4096) ||
	    mb_overlap(descriptor_phys, 4096, boot->queue_phys, 4096) ||
	    mb_overlap(va, LYA_TC_MAILBOX_BYTES, da, 4096) ||
	    mb_overlap(va, LYA_TC_MAILBOX_BYTES, qa, 4096) || mb_overlap(da, 4096, qa, 4096))
		return -EINVAL;
	memset(memory, 0, LYA_TC_MAILBOX_BYTES);
	memset(descriptor, 0, 4096);
	d->uuid[0] = 1;
	d->operation.param_types = 0x11;
	d->operation.params[0].value.a = physical;
	d->operation.params[0].value.b = physical >> 32;
	d->operation.params[1].value.a = LYA_TC_MAILBOX_BYTES;
	d->command.uuid_phys = descriptor_phys;
	d->command.uuid_h_phys = descriptor_phys >> 32;
	d->command.cmd_id = LYA_TC_MAILBOX_REGISTER_ID;
	d->command.operation_phys = descriptor_phys + __builtin_offsetof(struct lya_tc_mailbox_descriptor, operation);
	d->command.operation_h_phys = (descriptor_phys + __builtin_offsetof(struct lya_tc_mailbox_descriptor, operation)) >> 32;
	m->memory = memory;
	m->physical = physical;
	m->descriptor = descriptor;
	m->descriptor_phys = descriptor_phys;
	m->phase = LYA_TC_MAILBOX_PREPARED;
	return 0;
}
MB_TEXT int lya_tc_mailbox_publish(struct lya_tc_mailbox *m)
{
	if (!m || m->phase != LYA_TC_MAILBOX_PREPARED)
		return -EINVAL;
	m->phase = LYA_TC_MAILBOX_PUBLISHED;
	return 0;
}
MB_TEXT int lya_tc_mailbox_finish(struct lya_tc_mailbox *m, int status)
{
	if (!m || m->phase != LYA_TC_MAILBOX_PUBLISHED)
		return -EINVAL;
	m->phase = status ? LYA_TC_MAILBOX_POISONED : LYA_TC_MAILBOX_READY;
	return status;
}
MB_TEXT bool lya_tc_mailbox_releasable(const struct lya_tc_mailbox *m)
{
	return m && (m->phase == LYA_TC_MAILBOX_NEW || m->phase == LYA_TC_MAILBOX_PREPARED);
}
static MB_TEXT int mb_handle(struct lya_tc_mailbox *m, const struct lya_tc_mailbox_handle *h)
{
	unsigned int index;

	if (!m || !h)
		return -EINVAL;
	if (m->phase != LYA_TC_MAILBOX_READY)
		return -EIO;
	if (h->owner != m)
		return -ESTALE;
	if (!h->cookie || h->offset % 4096 || h->offset >= LYA_TC_MAILBOX_BYTES)
		return -EINVAL;
	index = h->offset / 4096;
	if (!h->pages || h->pages > LYA_TC_MAILBOX_PAGES ||
	    m->cookies[index] != h->cookie || m->spans[index] != h->pages)
		return -ESTALE;
	return index;
}
MB_TEXT int lya_tc_mailbox_alloc(struct lya_tc_mailbox *m, unsigned int bytes,
		struct lya_tc_mailbox_handle *handle)
{
	unsigned int pages = 1, start, i;

	if (!m || !handle || !bytes || bytes > LYA_TC_MAILBOX_BYTES)
		return -EINVAL;
	if (m->phase != LYA_TC_MAILBOX_READY)
		return -EIO;
	if (m->sequence == ~0ULL)
		return -EOVERFLOW;
	while (pages * 4096 < bytes)
		pages *= 2;
	/* Bounded aligned first-fit preserves the original buddy-sized extents.
	 * Metadata stays outside firmware-visible memory. Interior pages cannot
	 * be mistaken for independent allocations.
	 */
	for (start = 0; start < LYA_TC_MAILBOX_PAGES; start += pages) {
		for (i = 0; i < pages && !m->spans[start + i]; i++)
			;
		if (i != pages)
			continue;
		for (i = 1; i < pages; i++)
			m->spans[start + i] = MB_INTERIOR;
		m->spans[start] = pages;
		m->cookies[start] = ++m->sequence;
		memzero_explicit((unsigned char *)m->memory + start * 4096, pages * 4096);
		*handle = (struct lya_tc_mailbox_handle) {
			.owner = m, .cookie = m->sequence, .offset = start * 4096, .pages = pages,
		};
		return 0;
	}
	return -ENOMEM;
}
MB_TEXT int lya_tc_mailbox_address(struct lya_tc_mailbox *m,
		const struct lya_tc_mailbox_handle *h, void **virtual, __u64 *physical)
{
	int index;

	if (!virtual || !physical)
		return -EINVAL;
	index = mb_handle(m, h);
	if (index < 0)
		return index;
	*virtual = (unsigned char *)m->memory + h->offset;
	*physical = m->physical + h->offset;
	return 0;
}
MB_TEXT int lya_tc_mailbox_submit(struct lya_tc_mailbox *m, const struct lya_tc_mailbox_handle *h)
{
	int index = mb_handle(m, h);

	if (index < 0)
		return index;
	if (m->firmware_owned[index])
		return -EBUSY;
	m->firmware_owned[index] = 1;
	return 0;
}
MB_TEXT int lya_tc_mailbox_complete(struct lya_tc_mailbox *m, const struct lya_tc_mailbox_handle *h)
{
	int index = mb_handle(m, h);

	if (index < 0)
		return index;
	if (!m->firmware_owned[index])
		return -EINVAL;
	m->firmware_owned[index] = 0;
	return 0;
}
MB_TEXT int lya_tc_mailbox_free(struct lya_tc_mailbox *m, const struct lya_tc_mailbox_handle *h)
{
	int index = mb_handle(m, h);
	unsigned int i;

	if (index < 0)
		return index;
	if (m->firmware_owned[index])
		return -EBUSY;
	memzero_explicit((unsigned char *)m->memory + h->offset, h->pages * 4096);
	for (i = 0; i < h->pages; i++)
		m->spans[index + i] = 0;
	m->cookies[index] = 0;
	return 0;
}
MB_TEXT void lya_tc_mailbox_poison(struct lya_tc_mailbox *m)
{
	if (m && (m->phase == LYA_TC_MAILBOX_PUBLISHED || m->phase == LYA_TC_MAILBOX_READY))
		m->phase = LYA_TC_MAILBOX_POISONED;
}
