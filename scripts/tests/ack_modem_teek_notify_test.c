/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>

#define TC_NS_CLIENT_DEV "tc_ns_client"
#define IRQ_TYPE_LEVEL_HIGH 4
#define IRQF_NO_AUTOEN 1
#define IRQF_NO_SUSPEND 2
#define WQ_HIGHPRI 1
#define GFP_KERNEL 1
#define __GFP_ZERO 2
#define tloge(...) ((void)0)

struct device_node { int unused; };
struct device { int unused; };
struct of_phandle_args { struct device_node *np; int args_count, args[3]; };
struct irq_data { unsigned long hwirq; };
struct notify_data_struct { int unused; };
static struct notify_data_struct page, *g_notify_data;
static bool g_notify_published;
static int g_notify_irq = -1;
static int workqueue, work, *g_tz_spi_wq;
static int parsed_spi = 344, parsed_flags = 4;
static bool cpu0_online = true, compatible = true, compatible_gic = true;
static struct device_node gic;
static struct irq_data irq_data = { .hwirq = 376 };
static int dt_node_refs, parse_error, affinity_error;
static int mapped_irq, request_error, register_error, unregister_error;
static bool irq_live, enabled, work_pending, workqueue_live, page_live;
static bool fail_workqueue, fail_page, publish_on_error, cpu_locked;
static bool cpu0_offlines_after_request;

static void cpus_read_lock(void)
{
	assert(!cpu_locked);
	cpu_locked = true;
}

static void cpus_read_unlock(void)
{
	assert(cpu_locked);
	cpu_locked = false;
}

static bool cpu_online(int cpu)
{
	assert(cpu == 0);
	return cpu0_online;
}

static bool of_device_is_compatible(struct device_node *node, const char *name)
{
	assert(node);
	if (!strcmp(name, "trusted_core"))
		return compatible;
	assert(node == &gic && !strcmp(name, "arm,gic-v3"));
	return compatible_gic;
}

static int of_irq_parse_one(struct device_node *node, int index, struct of_phandle_args *spec)
{
	assert(node && index == 0 && spec);
	if (parse_error)
		return parse_error;
	*spec = (struct of_phandle_args) { .np = &gic, .args_count = 3,
		.args = {0, parsed_spi, parsed_flags} };
	dt_node_refs++;
	return 0;
}

static void of_node_put(struct device_node *node)
{
	assert(node == &gic && dt_node_refs == 1);
	dt_node_refs--;
}

static int of_irq_get(struct device_node *node, int index)
{
	assert(node && index == 0);
	return mapped_irq;
}

static int irq_get_trigger_type(int irq)
{
	return irq == 142 ? IRQ_TYPE_LEVEL_HIGH : 1;
}

static struct irq_data *irq_get_irq_data(int irq)
{
	return irq > 0 ? &irq_data : NULL;
}

static unsigned long irqd_to_hwirq(const struct irq_data *data)
{
	return data->hwirq;
}

static int *alloc_workqueue(const char *name, int flags, int active)
{
	assert(name && flags == WQ_HIGHPRI && active == 1 && !workqueue_live);
	workqueue_live = !fail_workqueue;
	return workqueue_live ? &workqueue : NULL;
}

static int cpumask_of(int cpu)
{
	assert(cpu == 0);
	return 1;
}

static int irq_set_affinity(int irq, int mask)
{
	assert(irq == 142 && mask == 1 && irq_live && !enabled && cpu_locked);
	return affinity_error;
}

static int tc_secure_notify(int irq, void *arg);

static int request_irq(int irq, int (*handler)(int, void *), int flags,
	const char *name, void *arg)
{
	assert(irq == 142 && handler == tc_secure_notify && name);
	assert(arg == &g_notify_irq && flags == (IRQF_NO_AUTOEN | IRQF_NO_SUSPEND));
	assert(workqueue_live && !irq_live && !enabled);
	irq_live = !request_error;
	if (irq_live && cpu0_offlines_after_request)
		cpu0_online = false;
	return request_error;
}

static void free_irq(int irq, void *arg)
{
	assert(irq == 142 && irq_live && arg == &g_notify_irq);
	irq_live = enabled = false;
}

static void destroy_workqueue(int *queue)
{
	assert(workqueue_live && queue == &workqueue && !irq_live);
	assert(!work_pending || page_live);
	work_pending = workqueue_live = false;
}

static unsigned long __get_free_page(int flags)
{
	assert(flags == (GFP_KERNEL | __GFP_ZERO) && irq_live && !enabled);
	assert(!page_live);
	page_live = !fail_page;
	return page_live ? (unsigned long)&page : 0;
}

static void free_page(unsigned long addr)
{
	assert(addr == (unsigned long)&page && page_live && !workqueue_live);
	assert(!irq_live && !g_notify_published);
	page_live = false;
}

static int tc_ns_register_notify_data_memory(void)
{
	assert(g_notify_data == &page && page_live && irq_live && !enabled);
	g_notify_published = !register_error || publish_on_error;
	return register_error;
}

static int tc_ns_unregister_notify_data_memory(void)
{
	assert(page_live && g_notify_published && !irq_live && !workqueue_live);
	return unregister_error;
}

static void enable_irq(int irq)
{
	assert(irq == 142 && irq_live && g_notify_published && !register_error);
	enabled = true;
}

static void queue_work_on(int cpu, int *queue, int *item)
{
	assert(cpu == 0);
	assert(queue == &workqueue && item == &work && workqueue_live);
	assert(page_live && enabled && irq_live);
	work_pending = true;
}

#define tc_notify_work work
#define IRQ_HANDLED 1
typedef int irqreturn_t;
void tz_spi_exit(void);
#include "notify-lifecycle.inc"

int main(void)
{
	struct device dev = {0};
	struct device_node node = {0};

	assert(tz_spi_init(&dev, NULL) == -EINVAL);
	cpu0_online = false;
	assert(tz_spi_init(&dev, &node) == -ENODEV);
	cpu0_online = true;
	compatible = false;
	assert(tz_spi_init(&dev, &node) == -ENODEV);
	compatible = true;
	parse_error = -ENXIO;
	assert(tz_spi_init(&dev, &node) == -ENXIO);
	parse_error = 0;
	parsed_spi = 343;
	assert(tz_spi_init(&dev, &node) == -EINVAL);
	parsed_spi = 344;
	parsed_flags = 1;
	assert(tz_spi_init(&dev, &node) == -EINVAL);
	parsed_flags = 4;
	compatible_gic = false;
	assert(tz_spi_init(&dev, &node) == -EINVAL);
	compatible_gic = true;
	assert(!dt_node_refs && !workqueue_live && !irq_live && !page_live);
	mapped_irq = -EAGAIN;
	assert(tz_spi_init(&dev, &node) == -EAGAIN);
	mapped_irq = 141;
	assert(tz_spi_init(&dev, &node) == -EINVAL);
	mapped_irq = 142;
	irq_data.hwirq = 375;
	assert(tz_spi_init(&dev, &node) == -EINVAL);
	irq_data.hwirq = 376;
	fail_workqueue = true;
	assert(tz_spi_init(&dev, &node) == -ENOMEM);
	fail_workqueue = false;
	request_error = -EBUSY;
	assert(tz_spi_init(&dev, &node) == -EBUSY);
	request_error = 0;
	cpu0_offlines_after_request = true;
	assert(tz_spi_init(&dev, &node) == -ENODEV);
	assert(!irq_live && !workqueue_live && !page_live && !cpu_locked);
	cpu0_offlines_after_request = false;
	cpu0_online = true;
	affinity_error = -EPERM;
	assert(tz_spi_init(&dev, &node) == -EPERM);
	assert(!irq_live && !workqueue_live && !page_live && g_notify_irq < 0);
	affinity_error = 0;
	fail_page = true;
	assert(tz_spi_init(&dev, &node) == -ENOMEM);
	fail_page = false;
	register_error = -ENOMEM;
	assert(tz_spi_init(&dev, &node) == -ENOMEM);
	assert(!page_live && !g_notify_data);

	publish_on_error = true;
	assert(tz_spi_init(&dev, &node) == -ENOMEM);
	assert(!page_live && !g_notify_data);

	register_error = 0;
	assert(tz_spi_init(&dev, &node) == 0);
	assert(enabled && work_pending);
	assert(tc_secure_notify(142, &g_notify_irq) == IRQ_HANDLED);
	assert(tz_spi_init(&dev, &node) == -EBUSY);
	tz_spi_exit();
	assert(!page_live && !g_notify_data && !work_pending);

	assert(tz_spi_init(&dev, &node) == 0);
	unregister_error = -EPERM;
	tz_spi_exit();
	assert(page_live && !workqueue_live && !irq_live && !work_pending);
	assert(tz_spi_init(&dev, &node) == -EBUSY);

	puts("TRUSTEDCORE_NOTIFY_LIFECYCLE_VERIFIED");
	return 0;
}
