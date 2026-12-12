/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

#define MAILBOX_PAGE_MAX 2
#define MAILBOX_POOL_SIZE 8192
#define GFP_KERNEL 1
#define __GFP_ZERO 2
#define ZERO_OR_NULL_PTR(p) (!(p))
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define tloge(...) ((void)0)
#define __init

struct list_head { int initialized; };
struct page { int used; };
struct mb_page_t {
	struct list_head node;
	struct page *page;
	int order, count;
};
struct mb_free_area_t { struct list_head page_list; int order; };
struct mb_zone_t {
	struct page *all_pages;
	struct mb_page_t pages[MAILBOX_PAGE_MAX];
	struct mb_free_area_t free_areas[];
};

static struct mb_zone_t *g_m_zone;
static struct page *g_mailbox_reserved;
static int g_max_oder, g_mb_lock;
static bool g_mailbox_quarantined;
static void *g_mb_dbg_dentry;
static struct page pool[MAILBOX_PAGE_MAX];
static int allocation_calls, registration_status, registration_calls;
static bool uncertain, pages_allocated, debugfs_removed;

static void mutex_lock(int *lock) { assert(!(*lock)++); }
static void mutex_unlock(int *lock) { assert((*lock)-- == 1); }
static void *kzalloc(size_t bytes, int flags) { return calloc(1, bytes); }
static void kfree(void *ptr) { free(ptr); }
static int get_order(int size) { assert(size == MAILBOX_POOL_SIZE); return 1; }
static void *page_address(struct page *page) { return page; }
static struct page *xchg(struct page **slot, struct page *new)
{
	struct page *old = *slot;

	*slot = new;
	return old;
}
static void INIT_LIST_HEAD(struct list_head *list) { list->initialized = 1; }
static void list_add_tail(struct list_head *node, struct list_head *list)
{
	assert(list->initialized && !node->initialized);
	node->initialized = 1;
}

static struct page *koadpt_alloc_pages(int flags, int order)
{
	assert(flags == (GFP_KERNEL | __GFP_ZERO) && order == 1);
	assert(!pages_allocated);
	pages_allocated = true;
	allocation_calls++;
	return pool;
}

static void __free_pages(struct page *pages, int order)
{
	assert(pages == pool && order == 1 && pages_allocated);
	pages_allocated = false;
}

void mailbox_mempool_quarantine(void);

static int mailbox_register(const void *address, unsigned int bytes)
{
	assert(address == pool && bytes == MAILBOX_POOL_SIZE && !g_m_zone);
	registration_calls++;
	if (uncertain)
		mailbox_mempool_quarantine();
	return registration_status;
}

static void mailbox_debug_init(void)
{
	assert(g_m_zone && g_m_zone->all_pages == pool && g_max_oder == 1);
	g_mb_dbg_dentry = &registration_calls;
}

static void debugfs_remove_recursive(void *entry)
{
	assert(entry == g_mb_dbg_dentry);
	debugfs_removed = true;
}

#include "mailbox-lifetime.inc"

int main(void)
{
	registration_status = -EIO;
	assert(mailbox_mempool_init() == -EIO);
	assert(!pages_allocated && !g_m_zone && !mailbox_mempool_quarantined());

	uncertain = true;
	assert(mailbox_mempool_init() == -EIO);
	assert(pages_allocated && !g_m_zone && mailbox_mempool_quarantined());
	assert(mailbox_mempool_init() == -EBUSY && registration_calls == 2);

	/* A fresh boot allocates early and registers the same pages later. */
	uncertain = pages_allocated = g_mailbox_quarantined = false;
	registration_status = 0;
	assert(reserve_mailbox_backing() == 0 && g_mailbox_reserved == pool);
	assert(allocation_calls == 3 && registration_calls == 2 && !g_m_zone);
	assert(mailbox_mempool_init() == 0 && g_m_zone && pages_allocated);
	assert(allocation_calls == 3 && !g_mailbox_reserved);
	assert(mailbox_mempool_init() == -EBUSY && registration_calls == 3);
	mailbox_mempool_destroy();
	assert(debugfs_removed && pages_allocated && mailbox_mempool_quarantined());
	assert(mailbox_mempool_init() == -EBUSY);
	kfree(g_m_zone);
	puts("TRUSTEDCORE_MAILBOX_LIFETIME_VERIFIED");
	return 0;
}
