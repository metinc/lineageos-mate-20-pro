// SPDX-License-Identifier: GPL-2.0-only
#include <linux/cpu.h>
#include <linux/err.h>
#include <linux/errno.h>
#include <linux/kthread.h>
#include <linux/sched.h>
#include <linux/slab.h>
#include "lya-trustedcore-shadow.h"

#define SHADOW_TEXT __attribute__((section(".cfc.text")))
struct lya_tc_shadow_job {
	struct list_head node;
	struct lya_tc_shadow_service *service;
	struct lya_tc_shadow state;
};

static SHADOW_TEXT int lya_tc_shadow_thread(void *argument)
{
	struct lya_tc_shadow_job *job = argument;
	struct lya_tc_shadow_service *service = job->service;
	int ret;

	if (kthread_should_stop())
		return 0; /* Failed initialization before publication and first wake. */
	do {
		ret = lya_tc_shadow_step(&job->state, 1024);
		if (ret == -EINPROGRESS)
			cond_resched();
	} while (ret == -EINPROGRESS);
	mutex_lock(&service->lock);
	if (!ret) {
		list_del(&job->node);
		service->active--;
	} else
		WRITE_ONCE(service->poisoned, true);
	mutex_unlock(&service->lock);
	/* No firmware pointer references this private job. Agent buffers and
	 * queued acknowledgements remain owned by their separate protocols.
	 * Failed jobs retain their state in the boot-lifetime service list.
	 */
	if (!ret)
		kfree_sensitive(job);
	return ret;
}
SHADOW_TEXT int lya_tc_shadow_service_init(struct lya_tc_shadow_service *s,
		struct lya_tc_ring *ring, struct lya_tc_secs *power,
		struct lya_tc_wait_registry *waiters, const struct lya_tc_smc_io *smc,
		const struct lya_tc_shadow_io *io)
{
	if (!s || !ring || !ring->queue || !ring->auth.timestamp || !ring->auth.checksum ||
	    !power || !power->initialized || !waiters ||
	    !waiters->initialized || !smc || !smc->enter || !io || !io->queue_sync ||
	    !io->verify_agent || !io->agent || !io->fault)
		return -EINVAL;
	if (s->initialized)
		return -EBUSY;
	if (READ_ONCE(ring->poisoned) || power->poisoned || waiters->poisoned)
		return -EIO;
	mutex_init(&s->lock);
	INIT_LIST_HEAD(&s->jobs);
	s->ring = ring;
	s->power = power;
	s->waiters = waiters;
	s->smc_io = *smc;
	s->io = *io;
	WRITE_ONCE(s->initialized, true);
	return 0;
}
SHADOW_TEXT int lya_tc_shadow_queue(struct lya_tc_shadow_service *s, u64 target)
{
	struct lya_tc_shadow_job *job;
	struct task_struct *task;
	int ret;

	if (!s || !READ_ONCE(s->initialized))
		return -EINVAL;
	mutex_lock(&s->lock);
	if (s->poisoned || READ_ONCE(s->ring->poisoned) || s->waiters->poisoned) {
		ret = -EIO;
		goto out;
	}
	if (s->active >= LYA_TC_MAX_COMMANDS) {
		ret = -ENOSPC;
		goto out;
	}
	job = kzalloc(sizeof(*job), GFP_KERNEL);
	if (!job) {
		ret = -ENOMEM;
		goto out;
	}
	job->service = s;
	cpus_read_lock();
	if (!cpu_online(0)) {
		ret = -ENODEV;
		goto free_job;
	}
	task = kthread_create(lya_tc_shadow_thread, job, "lya-tc-shadow");
	if (IS_ERR(task)) {
		ret = PTR_ERR(task);
		goto free_job;
	}
	kthread_bind(task, 0);
	/* The installed kernel forwards the firmware's opaque target to START_SHADOW. */
	ret = lya_tc_shadow_init(&job->state, s->ring, s->power, s->waiters,
		&s->smc_io, &s->io, task_pid_nr(task), target, false);
	if (ret) {
		kthread_stop(task);
		goto free_job;
	}
	list_add_tail(&job->node, &s->jobs);
	s->active++;
	cpus_read_unlock();
	wake_up_process(task);
	mutex_unlock(&s->lock);
	return 0;
free_job:
	cpus_read_unlock();
	kfree_sensitive(job);
out:
	mutex_unlock(&s->lock);
	return ret;
}

SHADOW_TEXT int lya_tc_shadow_run_fiq(struct lya_tc_shadow_service *s, u64 caller, u64 target)
{
	struct lya_tc_shadow state = {};
	int ret;

	if (!s || !READ_ONCE(s->initialized))
		return -ENODEV;
	if (READ_ONCE(s->poisoned))
		return -EIO;
	/* The notification worker issues START_FIQSHD with target zero for a
	 * missed notification. No wait entry or firmware pointer refers to state.
	 */
	ret = lya_tc_shadow_init(&state, s->ring, s->power, s->waiters,
		&s->smc_io, &s->io, caller, target, true);
	if (ret)
		return ret;
	ret = lya_tc_shadow_step(&state, 1024);
	if (ret) {
		mutex_lock(&s->lock);
		WRITE_ONCE(s->poisoned, true);
		mutex_unlock(&s->lock);
	}
	return ret;
}

SHADOW_TEXT int lya_tc_shadow_exit(struct lya_tc_shadow_service *s, __u32 caller)
{
	struct lya_tc_shadow_job *job;
	int ret = -ENOENT;

	if (!s || !READ_ONCE(s->initialized))
		return -ENODEV;
	if (!caller)
		return 0;
	mutex_lock(&s->lock);
	list_for_each_entry(job, &s->jobs, node) {
		if (job->state.caller != caller)
			continue;
		ret = lya_tc_wait_wake(s->waiters, caller, LYA_TC_WAIT_SHADOW_EXIT);
		break;
	}
	mutex_unlock(&s->lock);
	return ret;
}
