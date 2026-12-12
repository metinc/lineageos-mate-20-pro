/* SPDX-License-Identifier: GPL-2.0-only */
#pragma once
#include <stdbool.h>

void model_cpus_read_lock(void);
void model_cpus_read_unlock(void);
bool model_cpu_online(unsigned int cpu);

#define cpus_read_lock() model_cpus_read_lock()
#define cpus_read_unlock() model_cpus_read_unlock()
#define cpu_online(cpu) model_cpu_online(cpu)
#define cpu_online_mask ((void *)0)
#define nr_cpu_ids 8U

static inline unsigned int cpumask_next(unsigned int cpu, const void *mask)
{
	(void)mask;
	do {
		++cpu;
	} while (cpu < nr_cpu_ids && !cpu_online(cpu));
	return cpu;
}
