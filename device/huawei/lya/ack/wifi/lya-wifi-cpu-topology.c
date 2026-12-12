// SPDX-License-Identifier: GPL-2.0-only
/* LYA compatibility for Huawei's Wi-Fi CPU affinity helpers. */
#include <linux/cpumask.h>
#include <linux/export.h>
#include <linux/module.h>
#include <linux/of.h>
#include <asm/smp_plat.h>

static void lya_wifi_cpu_mask(struct cpumask *mask, bool fast)
{
	struct cpumask small, large;
	unsigned int cpu;
	bool valid = of_machine_is_compatible("huawei,lya");

	cpumask_clear(&small);
	cpumask_clear(&large);
	for_each_possible_cpu(cpu) {
		u64 mpidr = cpu_logical_map(cpu) & MPIDR_HWID_BITMASK;

		switch (mpidr) {
		case 0x000: case 0x100: case 0x200: case 0x300:
			cpumask_set_cpu(cpu, &small);
			break;
		case 0x400: case 0x500: case 0x600: case 0x700:
			cpumask_set_cpu(cpu, &large);
			break;
		default:
			valid = false;
		}
	}
	/* Match the Huawei fallback when both CPU groups cannot be identified. */
	if (!valid || cpumask_empty(&small) || cpumask_empty(&large)) {
		if (fast)
			cpumask_copy(mask, cpu_possible_mask);
		else
			cpumask_clear(mask);
		return;
	}
	cpumask_copy(mask, fast ? &large : &small);
}

void hisi_get_fast_cpus(struct cpumask *mask);
void hisi_get_slow_cpus(struct cpumask *mask);

void hisi_get_fast_cpus(struct cpumask *mask)
{
	lya_wifi_cpu_mask(mask, true);
}
EXPORT_SYMBOL_GPL(hisi_get_fast_cpus);

void hisi_get_slow_cpus(struct cpumask *mask)
{
	lya_wifi_cpu_mask(mask, false);
}
EXPORT_SYMBOL_GPL(hisi_get_slow_cpus);
MODULE_LICENSE("GPL");
