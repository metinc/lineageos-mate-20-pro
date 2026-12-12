// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
typedef unsigned long resource_size_t;
typedef enum { FIQ_RESET, FIQ_DUMP, FIQ_TEST, FIQ_MAX } fiq_num;
typedef int atomic_t;

#define __iomem
#define __force
#define __free(name)
#undef static_assert
#define static_assert(condition) _Static_assert(condition, #condition)
#define ATOMIC_INIT(value) (value)
#define EXPORT_SYMBOL(symbol)
#define CONFIG_HISI_BALONG_MODEM_MODULE
#define BSP_OK 0
#define BSP_ERROR (-1)
#define U32_MAX UINT32_MAX
#define BIT(bit) (1U << (bit))
#define GENMASK(high, low) ((BIT((high) + 1) - 1) & ~(BIT(low) - 1))
#define IS_ALIGNED(offset, align) (!((offset) % (align)))
#define CCPU_CORE_NUM 2
#define SHM_OFFSET_CCORE_FIQ 0x100
#define SHM_SIZE_CCORE_FIQ 0xa0
#define HI_SHARED_DDR_SIZE 0x400
#define SHM_FIQ_BASE_ADDR ((uintptr_t)shared + SHM_OFFSET_CCORE_FIQ)
#define SHM_FIQ_BARRIER SHM_FIQ_BASE_ADDR
#define SHM_FIQ_STATUS_ADDR (SHM_FIQ_BASE_ADDR + 4)
#define SHM_FIQ_CLEAR_ADDR (SHM_FIQ_BASE_ADDR + 12)
#define SHM_FIQ_TOTAL_SEND_CNT (SHM_FIQ_BASE_ADDR + 28)
#define smp_load_acquire(pointer) (*(pointer))
#define smp_store_release(pointer, value) (*(pointer) = (value))
#define atomic_set_release(pointer, value) (*(pointer) = (value))
#define bsp_err(...) ((void)0)
#define for_each_available_child_of_node_scoped(parent, child) \
	for (struct device_node *child = &(parent)->children[0]; child < &(parent)->children[child_count]; child++)

static u32 shared[HI_SHARED_DDR_SIZE / 4];
static u32 trigger = U32_MAX;
static bool shared_ready, mapped, mapping_fails, node_available = true;
static bool ack, barrier, check_nested;
static unsigned int child_count = 2, sends;

struct resource { resource_size_t start, end; };
struct device_node {
	u32 values[7];
	struct device_node *children;
};

static const char *const properties[] = {
	"index", "fiq_enable_offset", "fiq_enable_bit", "fiq_clear_offset",
	"fiq_clear_bit", "fiq_status_offset", "fiq_status_bit",
};
static struct device_node cores[] = {
	{{0, 0x12c, 12, 0x12c, 12, 0x12c, 12}, NULL},
	{{1, 0x12c, 13, 0x12c, 13, 0x12c, 13}, NULL},
};
static struct device_node root = {{0}, cores};

static bool bsp_shared_mem_ready(void) { return shared_ready; }
static bool of_device_is_available(struct device_node *node) { return node == &root && node_available; }
static resource_size_t resource_size(const struct resource *r) { return r->end - r->start + 1; }
static int atomic_cmpxchg_acquire(atomic_t *lock, int old, int new)
{
	int found = *lock;
	if (found == old)
		*lock = new;
	return found;
}

static struct device_node *of_find_compatible_node(void *from, void *type, const char *name)
{
	assert(!from && !type && !strcmp(name, "hisilicon,fiq"));
	return &root;
}

static int of_property_read_u32(struct device_node *node, const char *name, u32 *value)
{
	if (node == &root && !strcmp(name, "chip_type")) {
		*value = node->values[0];
		return 0;
	}
	for (size_t i = 0; i < sizeof(properties) / sizeof(*properties); i++) {
		if (!strcmp(name, properties[i])) {
			*value = node->values[i];
			return 0;
		}
	}
	return -EINVAL;
}

static int of_address_to_resource(struct device_node *node, unsigned int index, struct resource *r)
{
	assert(node == &root && !index);
	*r = (struct resource){0xfff35000, 0xfff35fff};
	return 0;
}

static void *ioremap(resource_size_t address, resource_size_t size)
{
	assert(shared_ready && !mapped && address == 0xfff3512c && size == 4);
	mapped = !mapping_fails;
	return mapped ? &trigger : NULL;
}

static void memset_io(void *address, int value, size_t size)
{
	assert(mapped && (uintptr_t)address == SHM_FIQ_BASE_ADDR && size == SHM_SIZE_CCORE_FIQ);
	memset(address, value, size);
}

static void wmb(void) { barrier = true; }
static u32 readl(const u32 *address) { return *address; }

static void writel(u32 value, u32 *address)
{
	assert(mapped);
	if (address == &trigger) {
		assert(barrier && value == (U32_MAX & ~(BIT(12) | BIT(13))));
		assert(*((u32 *)SHM_FIQ_STATUS_ADDR) != 0);
		assert(*((u32 *)SHM_FIQ_STATUS_ADDR + 1) == *((u32 *)SHM_FIQ_STATUS_ADDR));
		assert(*((u32 *)SHM_FIQ_TOTAL_SEND_CNT) == sends + 1);
		sends++;
		barrier = false;
	}
	*address = value;
}

int bsp_send_cp_fiq(fiq_num reason);
static void udelay(unsigned int usec)
{
	assert(usec == 2000 && sends);
	if (check_nested)
		assert(bsp_send_cp_fiq(FIQ_DUMP) == BSP_ERROR);
	if (ack)
		*((u32 *)SHM_FIQ_CLEAR_ADDR + 1) = *((u32 *)SHM_FIQ_STATUS_ADDR + 1);
}

#include "fiq-provider.inc"

int main(void)
{
	u32 *const shared_barrier = (void *)SHM_FIQ_BARRIER;

	*shared_barrier = 0x51;
	assert(fiq_init() == -EAGAIN && !bsp_fiq_ready());
	shared_ready = true;
	node_available = false;
	assert(fiq_init() == -ENODEV);
	node_available = true;
	child_count = 1;
	assert(fiq_init() == -EINVAL);
	child_count = 2;
	cores[1].values[0] = 0;
	assert(fiq_init() == -EINVAL);
	cores[1].values[0] = 2;
	assert(fiq_init() == -EINVAL);
	cores[1].values[0] = 1;
	cores[1].values[1] = 0x1000;
	assert(fiq_init() == -EINVAL);
	cores[1].values[1] = 0x12c;
	cores[1].values[2] = 32;
	assert(fiq_init() == -EINVAL);
	cores[1].values[2] = 13;
	mapping_fails = true;
	assert(fiq_init() == -ENOMEM);
	assert(!mapped && *shared_barrier == 0x51);
	assert(bsp_send_cp_fiq(FIQ_RESET) == BSP_ERROR && sends == 0);

	mapping_fails = false;
	assert(fiq_init() == 0 && bsp_fiq_ready() && *shared_barrier == U32_MAX);
	assert(fiq_init() == -EALREADY);
	assert(bsp_send_cp_fiq(FIQ_MAX) == BSP_ERROR && sends == 0);
	check_nested = true;
	assert(bsp_send_cp_fiq(FIQ_RESET) == BSP_ERROR && sends == 1);
	ack = true;
	assert(bsp_send_cp_fiq(FIQ_RESET) == BSP_OK && sends == 2);
	assert(*((u32 *)SHM_FIQ_CLEAR_ADDR) == 0 && *((u32 *)SHM_FIQ_CLEAR_ADDR + 1) == BIT(FIQ_RESET));
	puts("FIQ readiness, DT route bounds, ordered trigger, contention and acknowledgement checks passed");
	return 0;
}
