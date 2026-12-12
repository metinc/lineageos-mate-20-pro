/* SPDX-License-Identifier: GPL-2.0-only */
#pragma once
#include <stdbool.h>
#include <stddef.h>

struct work_struct {
	void (*run)(struct work_struct *);
};

struct delayed_work {
	struct work_struct work;
	bool pending;
};

#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
#define to_delayed_work(work) container_of(work, struct delayed_work, work)
#define INIT_DELAYED_WORK(w, fn) (*(w) = (struct delayed_work){ .work.run = (fn) })
#define system_freezable_wq ((void *)0)

static inline bool queue_delayed_work(void *wq, struct delayed_work *work, unsigned long delay)
{
	bool queued = !work->pending;

	(void)wq;
	(void)delay;
	work->pending = true;
	return queued;
}

static inline bool cancel_delayed_work_sync(struct delayed_work *work)
{
	bool pending = work->pending;

	work->pending = false;
	return pending;
}

long work_on_cpu(unsigned int cpu, long (*run)(void *), void *arg);
