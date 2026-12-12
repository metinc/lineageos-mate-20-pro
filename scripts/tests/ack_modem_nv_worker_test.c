// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef uint32_t u32;
struct sched_param { int sched_priority; };
struct task_struct { int unused; };
struct wakeup_source { int unused; };
static struct {
	struct task_struct *task_id;
	struct wakeup_source *wake_lock;
	int stList;
} g_nv_ctrl;

enum { IPC_SEM_NV_CRC = 4, NV_RECV_FUNC_AC = 2, SCHED_FIFO = 1, NV_OK = 0 };
static struct task_struct worker;
static struct wakeup_source wake_source;
static char trace[16], failure;
static size_t trace_length;

static int event(char step)
{
	assert(trace_length + 1 < sizeof(trace));
	trace[trace_length++] = step;
	return step == failure ? -EIO : 0;
}

#define IS_ERR(task) (!(task))
#define PTR_ERR(task) (-EAGAIN)
#define INIT_LIST_HEAD(head) assert((head) == &g_nv_ctrl.stList)
#define nv_record(...) ((void)0)

static int bsp_ipc_sem_create(u32 id) { assert(id == IPC_SEM_NV_CRC); return event('S'); }
static u32 bsp_nvm_buf_init(void) { return event('B'); }
static u32 nv_msg_init(void) { return event('Q'); }
static int bsp_nvm_icc_task(void *unused) { return -EFAULT; }

static struct wakeup_source *wakeup_source_register(void *dev, const char *name)
{
	assert(!dev && !strcmp(name, "nv_wakelock"));
	return event('R') ? NULL : &wake_source;
}

static void wakeup_source_unregister(struct wakeup_source *source)
{
	assert(source == &wake_source);
	event('U');
}

static struct task_struct *kthread_create(int (*fn)(void *), void *data, const char *name)
{
	assert(fn == bsp_nvm_icc_task && !data && !strcmp(name, "drv_nv"));
	return event('T') ? NULL : &worker;
}

static int sched_setscheduler(struct task_struct *task, int policy, const struct sched_param *params)
{
	assert(task == &worker && policy == SCHED_FIFO && params->sched_priority == 15);
	return event('P');
}

static u32 nv_icc_chan_init(u32 channel)
{
	assert(channel == NV_RECV_FUNC_AC && g_nv_ctrl.wake_lock == &wake_source);
	return event('I');
}

static void wake_up_process(struct task_struct *task)
{
	assert(task == &worker && task == g_nv_ctrl.task_id);
	event('W');
}

static void kthread_stop(struct task_struct *task)
{
	assert(task == &worker && !g_nv_ctrl.task_id);
	event('X');
}

#include "nv-startup.inc"

static void check_failure(char step, int error, const char *expected)
{
	failure = step;
	trace_length = 0;
	memset(trace, 0, sizeof(trace));
	assert((int)bsp_nvm_core_init1() == error && !strcmp(trace, expected));
	assert(!g_nv_ctrl.wake_lock && !g_nv_ctrl.task_id);
}

int main(void)
{
	check_failure('Q', -EIO, "SBQ");
	check_failure('R', -ENOMEM, "SBQR");
	check_failure('T', -EAGAIN, "SBQRTU");
	check_failure('P', -EIO, "SBQRTPXU");
	check_failure('I', -EIO, "SBQRTPIXU");
	failure = 0;
	trace_length = 0;
	memset(trace, 0, sizeof(trace));
	assert(!bsp_nvm_core_init1() && !strcmp(trace, "SBQRTPIW"));
	assert(g_nv_ctrl.wake_lock == &wake_source && g_nv_ctrl.task_id == &worker);
	puts("MODEM_NV_WORKER_PUBLICATION_VERIFIED");
	return 0;
}
