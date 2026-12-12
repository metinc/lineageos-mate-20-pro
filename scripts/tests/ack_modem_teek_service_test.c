// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>

enum { GLOBAL_CMD_ID_SET_SERVE_CMD = 0x1b, TC_NS_MAILBOX_ONCE, TEEC_SUCCESS = 0 };
struct tc_ns_smc_cmd { bool global_cmd; unsigned int cmd_id; };
struct mb_cmd_pack { bool allocated; };
struct task_struct { int (*thread)(void *); void *data; bool bound; };

static struct mb_cmd_pack mailbox;
static struct task_struct worker;
static struct task_struct *installed_service;
static struct mb_cmd_pack *installed_service_pack;
static bool allocation_fails, creation_fails, quarantined, stopped;
static unsigned int submissions, delays, yields, task_refs;

#define IS_ERR(task) ((task) == NULL)
#define PTR_ERR(task) (-EAGAIN)

static struct mb_cmd_pack *mailbox_alloc_cmd_pack(void)
{
	if (allocation_fails)
		return NULL;
	assert(!mailbox.allocated);
	mailbox.allocated = true;
	return &mailbox;
}

static void mailbox_free(struct mb_cmd_pack *pack)
{
	assert(pack == &mailbox && mailbox.allocated);
	if (!quarantined)
		mailbox.allocated = false;
}

static struct task_struct *kthread_create(int (*thread)(void *), void *data, const char *name)
{
	if (creation_fails)
		return NULL;
	worker = (struct task_struct){.thread = thread, .data = data};
	return &worker;
}

static void get_task_struct(struct task_struct *task)
{
	assert(task == &worker && task_refs == 0);
	task_refs++;
}

static void put_task_struct(struct task_struct *task)
{
	assert(task == &worker && task_refs == 1);
	task_refs--;
}

static void kthread_bind(struct task_struct *task, unsigned int cpu)
{
	assert(task_refs == 1 && task == installed_service && cpu == 0);
	task->bound = true;
}

static void wake_up_process(struct task_struct *task)
{
	assert(task->bound && task->data == installed_service_pack);
}

static void kthread_stop(struct task_struct *task)
{
	assert(task == &worker && mailbox.allocated);
	stopped = true;
}

static bool kthread_should_stop(void) { return stopped; }
static bool mailbox_mempool_quarantined(void) { return quarantined; }
static void cond_resched(void) { yields++; }

static void msleep_interruptible(unsigned int timeout)
{
	assert(timeout == 100);
	delays++;
}

static int tc_ns_submit_mailbox_command(struct tc_ns_smc_cmd *cmd,
				       struct mb_cmd_pack *pack, int submission)
{
	assert(cmd->global_cmd && cmd->cmd_id == GLOBAL_CMD_ID_SET_SERVE_CMD);
	assert(pack == &mailbox && mailbox.allocated && submission == TC_NS_MAILBOX_ONCE);
	if (++submissions == 1)
		return TEEC_SUCCESS;
	if (submissions == 3)
		quarantined = true;
	return -EIO;
}

#include "installed-service.inc"

int main(void)
{
	allocation_fails = true;
	assert(tc_ns_start_installed_service() == -ENOMEM && !mailbox.allocated);
	allocation_fails = false;
	creation_fails = true;
	assert(tc_ns_start_installed_service() == -EAGAIN && !mailbox.allocated);
	assert(!installed_service && !task_refs);
	creation_fails = false;

	assert(!tc_ns_start_installed_service());
	tc_ns_stop_installed_service();
	assert(stopped && !mailbox.allocated && !task_refs);
	stopped = false;

	assert(!tc_ns_start_installed_service());
	assert(!worker.thread(worker.data));
	assert(submissions == 3 && yields == 1 && delays == 2);
	tc_ns_stop_installed_service();
	assert(quarantined && mailbox.allocated && !installed_service && !task_refs);
	puts("TRUSTEDCORE_SERVICE_LIFETIME_VERIFIED");
	return 0;
}
