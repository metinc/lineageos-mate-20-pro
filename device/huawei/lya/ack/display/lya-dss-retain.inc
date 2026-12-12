/* SPDX-License-Identifier: GPL-2.0-only */
/* Read ownership is per retained storage epoch, not per KMS submission. Ready
 * aliases join that epoch, keeping previously exported release fences pending
 * across unchanged presents. A new producer gets a distinct epoch, so an
 * intervening replacement can retire the old read without waiting for that
 * producer. No read retires without completion and DSS bus-drain proof.
 */
struct lya_read_epoch {
	struct lya_dss_fence_tracker tracker;
	struct dma_fence *read;
	unsigned int users, hardware_users;
	bool used;
};

/* hold.lock held. All programmed members are removed only with drain proof;
 * unsubmitted members may disappear during cancellation or failed prepare.
 */
static int lya_retain_drop(struct lya_diag_slot *slot, bool drained)
{
	struct lya_read_epoch *e = slot->epoch;
	unsigned int hardware;
	int ret = 0;

	if (!e || !e->users || (slot->programmed && !drained) ||
	    (slot->programmed && !e->hardware_users))
		return -EINVAL;
	hardware = e->hardware_users - !!slot->programmed;
	if (e->users == 1) {
		if (hardware)
			return -EINVAL;
		if (e->read) {
			if (e->used)
				ret = lya_dss_fence_retire_replaced(&e->tracker, e->read);
			else
				ret = lya_dss_fence_abort_unsubmitted(&e->tracker, e->read);
			if (ret)
				return ret;
			dma_fence_put(e->read);
		}
		kfree(e);
	} else {
		e->users--;
		e->hardware_users = hardware;
	}
	dma_fence_put(slot->explicit_producer);
	dma_fence_put(slot->implicit_producer);
	drm_gem_object_put(slot->obj);
	memset(slot, 0, sizeof(*slot));
	return 0;
}

static int lya_retain_prepare(struct drm_plane *plane, struct drm_plane_state *state)
{
	struct lya_boot_display *lya = to_lya(plane->dev);
	struct lya_diag_hold *hold = lya->diag_hold;
	struct drm_gem_object *obj;
	struct lya_diag_slot *slot = NULL, *alias = NULL;
	struct lya_read_epoch *allocated;
	struct dma_fence *producer = NULL, *merged;
	unsigned int i;
	bool share = true, had_alias = false;
	int ret;

	if (!state->fb)
		return 0;
	obj = drm_gem_fb_get_obj(state->fb, 0);
	if (!obj || !obj->resv)
		return -EINVAL;
	allocated = kzalloc(sizeof(*allocated), GFP_KERNEL);
	if (!allocated)
		return -ENOMEM;
	mutex_lock(&hold->lock);
	for (i = 0; i < ARRAY_SIZE(hold->slots); i++) {
		struct lya_diag_slot *s = &hold->slots[i];
		if (!s->obj && !slot)
			slot = s;
		if (s->obj && s->obj->resv == obj->resv) {
			if (s->preparing || !s->epoch || !s->epoch->read) {
				ret = -EBUSY;
				goto unlock;
			}
			if (!lya_diag_producer_ready(s->explicit_producer) ||
			    !lya_diag_producer_ready(s->implicit_producer))
				share = false;
			alias = s;
		}
	}
	if (!slot) {
		ret = -ENOSPC;
		goto unlock;
	}
	had_alias = alias != NULL;
	if (!share || !lya_diag_producer_ready(state->fence))
		alias = NULL;
	drm_gem_object_get(obj);
	slot->obj = obj;
	slot->state = state;
	slot->preparing = true;
	if (alias) {
		slot->epoch = alias->epoch;
		slot->epoch->users++;
	} else {
		slot->epoch = allocated;
		allocated = NULL;
		slot->epoch->users = 1;
		lya_dss_fence_tracker_init(&slot->epoch->tracker);
	}
	mutex_unlock(&hold->lock);
	/* Reservation locks may wait for another display read's retirement.
	 * Never acquire them while holding the retention bookkeeping lock. */
	if (alias) {
		ret = lya_dss_resv_retain(obj->resv, slot->epoch->read);
		if (ret == -EAGAIN) {
			/* A queued writer may depend on the old read. Do not make its
			 * future scanout a member of that read: replacement must be
			 * able to release it independently and let the writer finish.
			 * Drop only our temporary membership before taking resv again.
			 */
			mutex_lock(&hold->lock);
			ret = lya_retain_drop(slot, false);
			if (ret) {
				WRITE_ONCE(lya->faulted, true);
				slot->state = NULL;
				slot->preparing = false;
				mutex_unlock(&hold->lock);
				kfree(allocated);
				return ret;
			}
			{
				drm_gem_object_get(obj);
				slot->obj = obj;
				slot->state = state;
				slot->preparing = true;
				slot->epoch = allocated;
				allocated = NULL;
				slot->epoch->users = 1;
				lya_dss_fence_tracker_init(&slot->epoch->tracker);
				alias = NULL;
			}
			mutex_unlock(&hold->lock);
		}
	} else {
		ret = 0;
	}
	kfree(allocated);
	if (!ret && !alias) {
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
		if (had_alias)
			trace_printk("lya_retain new_producer_read\n");
#else
		(void)had_alias;
#endif
		ret = lya_dss_resv_prepare(obj->resv, &slot->epoch->tracker,
					 &producer, &slot->epoch->read);
	}
	if (ret)
		goto failed;
	slot->explicit_producer = dma_fence_get(state->fence);
	slot->implicit_producer = dma_fence_get(producer);
	if (producer && state->fence) {
		merged = dma_fence_unwrap_merge(state->fence, producer);
		if (!merged) {
			ret = -ENOMEM;
			goto failed;
		}
		dma_fence_put(state->fence);
		dma_fence_put(producer);
		producer = NULL;
		state->fence = merged;
	} else if (producer) {
		state->fence = producer;
		producer = NULL;
	}
	mutex_lock(&hold->lock);
	slot->read_fence = slot->epoch->read; /* borrowed; epoch owns it */
	slot->preparing = false;
	mutex_unlock(&hold->lock);
	return 0;
failed:
	dma_fence_put(producer);
	mutex_lock(&hold->lock);
	if (lya_retain_drop(slot, false)) {
		WRITE_ONCE(lya->faulted, true);
		slot->state = NULL;
		slot->preparing = false;
	}
	mutex_unlock(&hold->lock);
	return ret;
unlock:
	mutex_unlock(&hold->lock);
	kfree(allocated);
	return ret;
}

static bool lya_retain_mark(struct lya_boot_display *lya, struct drm_plane_state *state)
{
	struct lya_diag_hold *hold = lya->diag_hold;
	unsigned int i;
	bool found = false;

	mutex_lock(&hold->lock);
	for (i = 0; i < ARRAY_SIZE(hold->slots); i++) {
		struct lya_diag_slot *s = &hold->slots[i];
		if (s->obj && s->state == state && !s->preparing && !s->programmed &&
		    lya_diag_producer_ready(s->explicit_producer) &&
		    lya_diag_producer_ready(s->implicit_producer)) {
			s->programmed = true;
			s->epoch->used = true;
			s->epoch->hardware_users++;
			found = true;
			break;
		}
	}
	mutex_unlock(&hold->lock);
	return found;
}

static int lya_retain_retire(struct lya_boot_display *lya, struct drm_plane_state *state)
{
	struct lya_diag_hold *hold = lya->diag_hold;
	struct lya_diag_slot *configured = NULL;
	unsigned int i;
	int ret = 0;

	mutex_lock(&hold->lock);
	for (i = 0; i < ARRAY_SIZE(hold->slots); i++)
		if (hold->slots[i].obj && hold->slots[i].state == state)
			configured = &hold->slots[i];
	if (!configured || !configured->programmed || configured->completed_epoch ||
	    hold->completed_epoch == ~(u64)0) {
		ret = -EINVAL;
		goto out;
	}
	configured->completed_epoch = ++hold->completed_epoch;
	for (i = 0; i < ARRAY_SIZE(hold->slots); i++) {
		struct lya_diag_slot *s = &hold->slots[i];
		if (s != configured && s->obj && s->programmed && s->completed_epoch &&
		    s->completed_epoch < configured->completed_epoch) {
			ret = lya_retain_drop(s, true);
			if (ret)
				break;
		}
	}
out:
	mutex_unlock(&hold->lock);
	return ret;
}

static void lya_retain_cleanup(struct drm_plane *plane, struct drm_plane_state *state)
{
	struct lya_boot_display *lya = to_lya(plane->dev);
	struct lya_diag_hold *hold = lya->diag_hold;
	unsigned int i;

	mutex_lock(&hold->lock);
	for (i = 0; i < ARRAY_SIZE(hold->slots); i++) {
		struct lya_diag_slot *s = &hold->slots[i];
		if (s->obj && s->state == state) {
			if (s->preparing)
				break;
			if (s->programmed)
				s->state = NULL;
			else if (lya_retain_drop(s, false)) {
				WRITE_ONCE(lya->faulted, true);
				s->state = NULL;
			}
			break;
		}
	}
	mutex_unlock(&hold->lock);
}
