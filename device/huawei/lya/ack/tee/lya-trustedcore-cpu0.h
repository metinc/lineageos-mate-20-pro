/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_CPU0_H
#define LYA_TRUSTEDCORE_CPU0_H

#include <linux/cpu.h>
#include <linux/errno.h>
#include <linux/workqueue.h>

static inline long lya_tc_run_on_cpu0(long (*run)(void *), void *argument)
{
	long ret = -ENODEV;

	cpus_read_lock();
	if (cpu_online(0))
		ret = work_on_cpu(0, run, argument);
	cpus_read_unlock();
	return ret;
}

#endif
