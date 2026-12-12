// SPDX-License-Identifier: GPL-2.0-only
/* Kirin 980 GPU frequency requests using the observed EMUI 9 scene 0. */
#include <linux/devfreq.h>
#include <linux/init.h>
#include <linux/math64.h>
#include <linux/of.h>
#include <linux/slab.h>
#include "governor.h"

#define LYA_SCENE_WINDOW 10
#define LYA_SCENE_HISPEED_HZ 277000000UL

struct lya_scene_history {
	u64 load[LYA_SCENE_WINDOW];
	u64 sum;
	unsigned int index, count;
};

static unsigned long lya_scene_request(struct lya_scene_history *history,
				       const struct devfreq_dev_status *status)
{
	unsigned long current_hz = status->current_frequency, request = current_hz;
	unsigned int utilization, target_load;
	u64 sample;

	if (!status->total_time || !current_hz)
		return LYA_SCENE_HISPEED_HZ;
	utilization = mul_u64_u64_div_u64(min(status->busy_time, status->total_time),
					   100, status->total_time);
	sample = (u64)current_hz * utilization;
	history->sum -= history->load[history->index];
	history->sum += sample;
	history->load[history->index] = sample;
	history->index = (history->index + 1) % LYA_SCENE_WINDOW;
	if (history->count < LYA_SCENE_WINDOW)
		history->count++;
	if (history->count == LYA_SCENE_WINDOW) {
		if (current_hz < LYA_SCENE_HISPEED_HZ)
			target_load = 80;
		else if (current_hz < 644000000UL)
			target_load = 90;
		else
			target_load = 98;
		request = div_u64(history->sum, LYA_SCENE_WINDOW * target_load);
	}
	if (utilization > 85)
		request = max(request, LYA_SCENE_HISPEED_HZ);
	return request;
}

static int lya_scene_target(struct devfreq *devfreq, unsigned long *hz)
{
	int ret = devfreq_update_stats(devfreq);

	if (ret)
		return ret;
	/* The devfreq core applies QoS limits before calling the guarded clock. */
	*hz = lya_scene_request(devfreq->governor_data, &devfreq->last_status);
	return 0;
}

static int lya_scene_event(struct devfreq *devfreq, unsigned int event, void *data)
{
	struct lya_scene_history *history = devfreq->governor_data;
	struct device_node *gpu = devfreq->dev.parent->of_node;

	switch (event) {
	case DEVFREQ_GOV_START:
		if (!of_device_is_compatible(gpu, "hisilicon,kirin980-mali") &&
		    !of_device_is_compatible(gpu, "huawei,lya-kbase-probe"))
			return -ENODEV;
		history = kzalloc(sizeof(*history), GFP_KERNEL);
		if (!history)
			return -ENOMEM;
		devfreq->governor_data = history;
		devfreq_monitor_start(devfreq);
		break;
	case DEVFREQ_GOV_STOP:
		devfreq_monitor_stop(devfreq);
		devfreq->governor_data = NULL;
		kfree(history);
		break;
	case DEVFREQ_GOV_UPDATE_INTERVAL:
		devfreq_update_interval(devfreq, data);
		break;
	case DEVFREQ_GOV_SUSPEND:
		devfreq_monitor_suspend(devfreq);
		break;
	case DEVFREQ_GOV_RESUME:
		devfreq_monitor_resume(devfreq);
		break;
	}
	return 0;
}

static struct devfreq_governor lya_scene_aware = {
	.name = "lya_scene_aware",
	.attrs = DEVFREQ_GOV_ATTR_POLLING_INTERVAL | DEVFREQ_GOV_ATTR_TIMER,
	.get_target_freq = lya_scene_target,
	.event_handler = lya_scene_event,
};

static int __init lya_scene_init(void)
{
	return devfreq_add_governor(&lya_scene_aware);
}
subsys_initcall(lya_scene_init);
