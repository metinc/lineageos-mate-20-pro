/* SPDX-License-Identifier: GPL-2.0-only */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include "lya-trustedcore-abi.h"

#define PAGE_SHIFT 12
#define VM_DONTCOPY 1
#define VM_DONTDUMP 2
#define VM_DONTEXPAND 4
#define O_RDWR 2
#define PROT_READ 1
#define PROT_WRITE 2
#define MAP_SHARED 1
#define ERR_PTR(error) ((void *)(long)(error))
#define PTR_ERR(ptr) ((long)(ptr))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
#define MAILBOX_POOL_SIZE (4U * 1024U * 1024U)
#define AGENT_CRASHED 0
#define LYA_TC_PENDING2 0xffff2001U
#define LYA_TC_SHADOW_AGENT_FLAG 0x80000000U
#define WRITE_ONCE(field, value) ((field) = (value))
#define READ_ONCE(field) (field)

struct smc_event_data {
	void *agent_buff_kernel;
	unsigned int agent_buff_size;
	int usage;
	bool work_lock, request_lock, registered;
	int agent_ready, ret_flag, ca_run, wait_event_wq, ca_pending_wq;
};
struct tc_ns_smc_cmd { unsigned int dev_file_id; };
struct vm_area_struct {
	unsigned long vm_pgoff, vm_start, vm_end, vm_page_prot;
	unsigned int flags;
};
struct file;
struct inode;
struct file_operations {
	int (*mmap)(struct file *, struct vm_area_struct *);
	int (*release)(struct inode *, struct file *);
};
struct file {
	const struct file_operations *ops;
	void *private_data;
	int refs;
};
static const struct file_operations agent_buffer_fops;
static struct file mapping;
static struct vm_area_struct vma;
static unsigned int frees, remaps;
static int file_error, remap_error;
static int pool_page;
static struct smc_event_data *registered_agent;
static bool quarantined, crash_on_wake;
static unsigned int requests, responses, acquire_barriers, release_barriers;

static bool atomic_dec_and_test(int *value)
{
	assert(*value > 0);
	return !--*value;
}

static void mailbox_free(void *page)
{
	assert(page == &pool_page);
	frees++;
}

static void kfree(void *p) { free(p); }
static void get_agent_event(struct smc_event_data *event) { event->usage++; }
static void vm_flags_set(struct vm_area_struct *area, unsigned int flags) { area->flags |= flags; }

static unsigned long virt_to_phys(void *buffer)
{
	assert(buffer == &pool_page);
	return 0x12345000;
}

static int remap_pfn_range(struct vm_area_struct *area, unsigned long addr,
	unsigned long pfn, unsigned long size, unsigned long protection)
{
	assert(addr == area->vm_start && pfn == 0x12345 && size == 4096);
	assert(protection == area->vm_page_prot);
	assert(area->flags == (VM_DONTCOPY | VM_DONTDUMP | VM_DONTEXPAND));
	remaps++;
	return remap_error;
}

static struct file *anon_inode_getfile(const char *name, const struct file_operations *ops,
	void *private_data, int flags)
{
	assert(name && flags == O_RDWR && !mapping.refs);
	if (file_error)
		return ERR_PTR(file_error);
	mapping = (struct file) { .ops = ops, .private_data = private_data, .refs = 1 };
	return &mapping;
}

static unsigned long vm_mmap(struct file *file, unsigned long addr, unsigned long size,
	unsigned long protection, unsigned long flags, unsigned long offset)
{
	assert(!addr && !offset && size == 4096);
	assert(flags == MAP_SHARED && protection == (PROT_READ | PROT_WRITE));
	vma = (struct vm_area_struct) { .vm_start = 0x8000, .vm_end = 0x9000 };
	int ret = file->ops->mmap(file, &vma);
	if (ret)
		return ret;
	file->refs++;
	return vma.vm_start;
}

static void fput(struct file *file)
{
	assert(file == &mapping && file->refs > 0);
	if (!--file->refs)
		assert(!file->ops->release(NULL, file));
}

static struct smc_event_data *find_event_control(unsigned int agent_id)
{
	if (agent_id != 19 || !registered_agent)
		return NULL;
	get_agent_event(registered_agent);
	return registered_agent;
}

static void mutex_lock(bool *held) { assert(!*held); *held = true; }
static void mutex_unlock(bool *held) { assert(*held); *held = false; }
#define spin_lock_irqsave(lock, flags) do { (flags) = 0; mutex_lock(lock); } while (0)
#define spin_unlock_irqrestore(lock, flags) do { assert(!(flags)); mutex_unlock(lock); } while (0)
static bool mailbox_mempool_quarantined(void) { return quarantined; }
static int atomic_read(int *value) { return *value; }
static void atomic_set(int *ptr, int value) { *ptr = value; }
static void dma_rmb(void) { acquire_barriers++; }
static void dma_wmb(void) { release_barriers++; }
static void cmd_monitor_reset_context(void) { }

static void wake_up(int *queue)
{
	if (queue == &registered_agent->ca_pending_wq) {
		assert(!registered_agent->ret_flag && registered_agent->ca_run);
		assert(!registered_agent->request_lock);
		responses++;
		return;
	}
	assert(queue == &registered_agent->wait_event_wq);
	assert(registered_agent->ret_flag && registered_agent->work_lock);
	if (crash_on_wake)
		registered_agent->agent_ready = AGENT_CRASHED;
}

static void process_send_event_response(struct smc_event_data *event);

static int wait_agent_response(struct smc_event_data *event)
{
	assert(event == registered_agent);
	assert(event->registered && event->ret_flag && event->work_lock);
	requests++;
	process_send_event_response(event);
	assert(event->ca_run == 1);
	process_send_event_response(event);
	return 0;
}

#include "agent-mapping.inc"

static const struct file_operations agent_buffer_fops = {
	.mmap = agent_buffer_mmap,
	.release = agent_buffer_release,
};

static struct smc_event_data *owner(void)
{
	struct smc_event_data *event = malloc(sizeof(*event));
	assert(event);
	*event = (struct smc_event_data) {
		.agent_buff_kernel = &pool_page, .agent_buff_size = 4096, .usage = 1,
	};
	return event;
}

static void check_request_routing(void)
{
	const struct lya_tc_command origin = { .ca_pid = 77, .dev_file_id = 41 };
	struct lya_tc_command request = {
		.ca_pid = 77, .dev_file_id = 41, .event_nr = 5, .agent_id = 19,
		.ret_val = LYA_TC_PENDING2,
		.operation_phys = 1,
	};
	struct smc_event_data *event = owner();

	assert(!installed_agent_verify(NULL, &origin, &request));
	assert(installed_shadow_agent_verify(NULL, &request) == -EPROTO);
	assert(installed_agent_handle(NULL, &request) == -ENOENT);
	request.dev_file_id++;
	assert(installed_agent_verify(NULL, &origin, &request) == -EPROTO);
	request.dev_file_id--;
	request.cmd_id = LYA_TC_SHADOW_AGENT_FLAG;
	assert(installed_agent_verify(NULL, &origin, &request) == -EPROTO);
	assert(!installed_shadow_agent_verify(NULL, &request));
	request.agent_id = 0;
	assert(installed_shadow_agent_verify(NULL, &request) == -EPROTO);
	request.agent_id = 19;

	registered_agent = event;
	assert(installed_agent_handle(NULL, &request) == -ESHUTDOWN);
	event->registered = true;
	event->agent_ready = 1;
	quarantined = true;
	assert(installed_agent_handle(NULL, &request) == -ESHUTDOWN);
	quarantined = false;
	assert(!installed_agent_handle(NULL, &request));
	assert(requests == 1 && responses == 1 && acquire_barriers == 1 && release_barriers == 1);
	assert(!event->work_lock && !event->ret_flag && !event->ca_run && event->usage == 1);
	crash_on_wake = true;
	assert(installed_agent_handle(NULL, &request) == -EPIPE);
	assert(requests == 1 && acquire_barriers == 2 && release_barriers == 1);
	assert(!event->work_lock && !event->ret_flag && !event->ca_run && event->usage == 1);
	put_agent_event(event);
	registered_agent = NULL;
}

int main(void)
{
	struct smc_event_data *event = owner();
	assert(agent_buffer_map(event) == 0x8000);
	assert(event->usage == 2 && remaps == 1 && mapping.refs == 1);
	vma.vm_end++;
	assert(agent_buffer_mmap(&mapping, &vma) == -EINVAL && remaps == 1);
	put_agent_event(event);
	assert(!frees);
	fput(&mapping);
	assert(frees == 1);

	event = owner();
	file_error = -ENOMEM;
	assert((long)agent_buffer_map(event) == -ENOMEM && event->usage == 1);
	assert(!mapping.refs && frees == 1);
	file_error = 0;
	remap_error = -EFAULT;
	assert((long)agent_buffer_map(event) == -EFAULT && event->usage == 1);
	assert(!mapping.refs && frees == 1 && remaps == 2);
	put_agent_event(event);
	assert(frees == 2);
	check_request_routing();
	assert(frees == 3);
	puts("TRUSTEDCORE_AGENT_MAPPING_AND_REQUEST_ROUTING_VERIFIED");
	return 0;
}
