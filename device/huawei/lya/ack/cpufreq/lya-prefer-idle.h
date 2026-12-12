/* SPDX-License-Identifier: GPL-2.0-only */

/* Called for asynchronous wakeups with the task's pi_lock held. */
static int lya_preferred_idle_cpu(struct task_struct *p, int prev_cpu)
{
	struct root_domain *rd = READ_ONCE(cpu_rq(prev_cpu)->rd);
	unsigned long best_capacity = 0;
	int best = -1;
	int cpu;

	if (!READ_ONCE(task_group(p)->latency_sensitive))
		return -1;

	sync_entity_load_avg(&p->se);
	for_each_cpu_and(cpu, p->cpus_ptr, cpu_active_mask) {
		unsigned long capacity;

		if (READ_ONCE(cpu_rq(cpu)->rd) != rd || !available_idle_cpu(cpu) ||
		    !task_fits_cpu(p, cpu))
			continue;
		capacity = get_actual_cpu_capacity(cpu);
		if (capacity > best_capacity || (capacity == best_capacity && cpu == prev_cpu)) {
			best_capacity = capacity;
			best = cpu;
		}
	}

	return best;
}
