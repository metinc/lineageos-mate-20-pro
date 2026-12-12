// SPDX-License-Identifier: GPL-2.0-only
#include <linux/arm-smccc.h>
#include <linux/cpu.h>
#include <linux/errno.h>
#include <linux/jiffies.h>
#include <linux/limits.h>
#include <linux/printk.h>
#include "lya-trustedcore-secs.h"
#include "lya-trustedcore-cpu0.h"

#define SECS_TEXT __attribute__((section(".cfc.text")))

static SECS_TEXT long lya_tc_secs_firmware_cpu(void *argument)
{
	u32 command = *(u32 *)argument;
	struct arm_smccc_res result;

	arm_smccc_smc(LYA_TC_SECS_SERVICE, command, 0, LYA_TC_SECS_SUBFUNCTION,
		      0, 0, 0, 0, &result);
	/* The original access-register service returns a signed32-bit status. */
	return (s32)result.a0;
}

static SECS_TEXT int lya_tc_secs_firmware(void *context, u32 command)
{
	(void)context;
	if (command != LYA_TC_SECS_POWER_UP && command != LYA_TC_SECS_POWER_DOWN &&
	    command != LYA_TC_SECS_CLOCK_ENABLE && command != LYA_TC_SECS_CLOCK_DISABLE)
		return -EINVAL;
	return lya_tc_run_on_cpu0(lya_tc_secs_firmware_cpu, &command);
}

static SECS_TEXT int lya_tc_secs_renew_firmware(void *context)
{
	u32 command = LYA_TC_SECS_CLOCK_ENABLE;
	unsigned int cpu;
	long ret = 0;

	(void)context;
	cpus_read_lock();
	cpu = cpumask_next(0, cpu_online_mask);
	if (cpu < nr_cpu_ids)
		ret = work_on_cpu(cpu, lya_tc_secs_firmware_cpu, &command);
	cpus_read_unlock();
	return ret;
}

static SECS_TEXT void lya_tc_secs_renew_work(struct work_struct *work)
{
	struct lya_tc_secs *s = container_of(to_delayed_work(work),
					   struct lya_tc_secs, renewal);
	int ret = s->io.renew(s->io.context);

	if (ret) {
		WRITE_ONCE(s->renewal_error, ret < 0 ? ret : -EIO);
		pr_err("lya-trustedcore: secondary CPU secure clock renewal failed: %d\n", ret);
		return;
	}
	queue_delayed_work(system_freezable_wq, &s->renewal, HZ);
}

SECS_TEXT int lya_tc_secs_native_io(struct lya_tc_secs_io *io)
{
	if (!io)
		return -EINVAL;
	*io = (struct lya_tc_secs_io) {
		.command = lya_tc_secs_firmware,
		.renew = lya_tc_secs_renew_firmware,
	};
	return 0;
}

SECS_TEXT int lya_tc_secs_init(struct lya_tc_secs *s, const struct lya_tc_secs_io *io)
{
	if (!s || !io || !io->command)
		return -EINVAL;
	if (s->initialized)
		return -EBUSY;
	mutex_init(&s->lock);
	INIT_DELAYED_WORK(&s->renewal, lya_tc_secs_renew_work);
	s->io = *io;
	s->users = 0;
	s->renewal_error = 0;
	s->poisoned = false;
	s->power_held = false;
	s->clock_held = false;
	WRITE_ONCE(s->initialized, true);
	return 0;
}

static SECS_TEXT int lya_tc_secs_call(struct lya_tc_secs *s, u32 command)
{
	int ret = s->io.command(s->io.context, command);

	if (ret) {
		/* Firmware may have acted before reporting failure. Do not issue
		 * speculative rollback, free an active queue, or mask the failure
		 * behind a stale nonzero user count as the old code could do.
		 */
		pr_err("lya-trustedcore: secure power command %#x failed: %d\n", command, ret);
		s->poisoned = true;
		return ret < 0 ? ret : -EIO;
	}
	return 0;
}

SECS_TEXT int lya_tc_secs_get(struct lya_tc_secs *s)
{
	int ret = 0;

	if (!s || !READ_ONCE(s->initialized))
		return -EINVAL;
	mutex_lock(&s->lock);
	if (s->poisoned || READ_ONCE(s->renewal_error)) {
		s->poisoned = true;
		ret = -EIO;
		goto out;
	}
	if (s->users == UINT_MAX) {
		ret = -EOVERFLOW;
		goto out;
	}
	if (s->users) {
		++s->users;
		goto out;
	}
	ret = lya_tc_secs_call(s, LYA_TC_SECS_POWER_UP);
	if (ret)
		goto out;
	s->power_held = true;
	ret = lya_tc_secs_call(s, LYA_TC_SECS_CLOCK_ENABLE);
	if (ret)
		goto out;
	s->clock_held = true;
	s->users = 1;
	if (s->io.renew)
		queue_delayed_work(system_freezable_wq, &s->renewal, HZ);
out:
	mutex_unlock(&s->lock);
	return ret;
}

SECS_TEXT int lya_tc_secs_put(struct lya_tc_secs *s)
{
	int ret = 0;

	if (!s || !READ_ONCE(s->initialized))
		return -EINVAL;
	mutex_lock(&s->lock);
	if (s->poisoned || READ_ONCE(s->renewal_error)) {
		s->poisoned = true;
		ret = -EIO;
		goto out;
	}
	if (!s->users) {
		ret = -EINVAL;
		goto out;
	}
	if (s->users > 1) {
		--s->users;
		goto out;
	}
	cancel_delayed_work_sync(&s->renewal);
	ret = READ_ONCE(s->renewal_error);
	if (ret) {
		s->poisoned = true;
		goto out;
	}
	ret = lya_tc_secs_call(s, LYA_TC_SECS_CLOCK_DISABLE);
	if (ret)
		goto out;
	s->clock_held = false;
	ret = lya_tc_secs_call(s, LYA_TC_SECS_POWER_DOWN);
	if (ret)
		goto out;
	s->power_held = false;
	s->users = 0;
out:
	mutex_unlock(&s->lock);
	return ret;
}
