/* SPDX-License-Identifier: GPL-2.0-only */
/* The unified NoC path shares read ownership across ready retained-buffer
 * submissions. The older delayed/reboot-only experiments remain selectable
 * for historical diagnostics and do not permit alias resubmission.
 */
struct lya_read_epoch;

struct lya_diag_slot {
	struct lya_read_epoch *epoch;
	struct drm_gem_object *obj;
	struct drm_plane_state *state;
	struct lya_dss_fence_tracker tracker;
	struct dma_fence *read_fence;
	/* Keep the original producer fences: DRM's wait helper consumes the
	 * plane fence, and unwrap_merge can discard already-signaled errors. */
	struct dma_fence *explicit_producer, *implicit_producer;
	bool preparing;
	bool programmed;
	u64 completed_epoch;
};

struct lya_diag_hold {
	struct mutex lock;
#ifdef CONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE
#ifdef CONFIG_HUAWEI_LYA_DSS_FOUR_SLOTS
	struct lya_diag_slot slots[4];
#else
	struct lya_diag_slot slots[3];
#endif
#else
	struct lya_diag_slot slots[2];
#endif
	u64 completed_epoch;
	bool recycle, drained_retire;
};

/* Check every still-visible leaf as well as the container. Some fence
 * containers do not propagate every historical child error to the parent. */
static bool lya_diag_producer_ready(struct dma_fence *producer)
{
	struct dma_fence_unwrap cursor;
	struct dma_fence *child;

	if (!producer)
		return true;
	if (dma_fence_get_status(producer) <= 0)
		return false;
	dma_fence_unwrap_for_each(child, &cursor, producer) {
		if (dma_fence_get_status(child) <= 0) {
			dma_fence_put(cursor.chain);
			return false;
		}
	}
	return true;
}

#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
/* The tracepoint records IDs only while references are held. Unwrap without
 * changing fence state, so parent IDs can be joined to dma_fence tracepoints.
 * Limit output while releasing the cursor reference if traversal is cut short.
 */
static void lya_diag_trace_fence(const char *origin, struct dma_fence *head)
{
	struct dma_fence_unwrap cursor;
	struct dma_fence *child;
	unsigned int n = 0;

	if (!head || !tracing_is_on())
		return;
	dma_fence_unwrap_for_each(child, &cursor, head) {
		rcu_read_lock();
		trace_printk("lya_fence_leaf origin=%s parent=%u:%u child=%u:%u driver=%s timeline=%s\n",
			     origin, (u32)head->context, (u32)head->seqno,
			     (u32)child->context, (u32)child->seqno,
			     dma_fence_driver_name(child), dma_fence_timeline_name(child));
		rcu_read_unlock();
		if (++n == 64) {
			dma_fence_put(cursor.chain);
			trace_printk("lya_fence_leaf truncated origin=%s parent=%u:%u\n",
				     origin, (u32)head->context, (u32)head->seqno);
			break;
		}
	}
}
#endif

#include "lya-dss-retain.inc"

static int lya_diag_prepare_fb(struct drm_plane *plane, struct drm_plane_state *state)
{
	struct lya_boot_display *lya = to_lya(plane->dev);
	struct lya_diag_slot *slot = NULL;
	struct drm_gem_object *obj;
	struct dma_fence *producer = NULL, *read_fence = NULL;
	struct dma_fence *explicit_producer = NULL, *implicit_producer = NULL;
	struct dma_fence *merged;
	unsigned int i;
	int ret;

	if (!lya->diag_hold)
		return drm_gem_plane_helper_prepare_fb(plane, state);
	if (lya->diag_hold->drained_retire)
		return lya_retain_prepare(plane, state);
	if (!state->fb)
		return 0;
	obj = drm_gem_fb_get_obj(state->fb, 0);
	if (!obj || !obj->resv)
		return -EINVAL;
	mutex_lock(&lya->diag_hold->lock);
	for (i = 0; i < ARRAY_SIZE(lya->diag_hold->slots); i++) {
		struct lya_diag_slot *s = &lya->diag_hold->slots[i];
		/* Distinct GEM wrappers can share a DMA-BUF reservation. Treat
		 * those aliases as the same retained storage: otherwise an alias
		 * could count as a later distinct buffer and release its own
		 * still-active display read fence. */
		if (s->obj && (s->obj == obj || s->obj->resv == obj->resv)) {
			ret = -EBUSY;
			goto unlock;
		}
		if (!s->obj && !slot) slot = s;
	}
	if (!slot) { ret = -ENOSPC; goto unlock; }
	/* Reserve both the slot and the reservation identity before dropping the
	 * lock. A dma_resv holder may wait for a different display fence, whose
	 * retirement needs this same lock: never wait for resv while holding it. */
	drm_gem_object_get(obj);
	slot->obj = obj;
	slot->state = state;
	slot->preparing = true;
	lya_dss_fence_tracker_init(&slot->tracker);
	mutex_unlock(&lya->diag_hold->lock);
	ret = lya_dss_resv_prepare(obj->resv, &slot->tracker, &producer, &read_fence);
	if (ret)
		goto release_slot;
	explicit_producer = dma_fence_get(state->fence);
	implicit_producer = dma_fence_get(producer);
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	lya_diag_trace_fence("explicit", state->fence);
	lya_diag_trace_fence("implicit", producer);
#endif
	if (producer && state->fence) {
		/* Both inputs may already be containers. Flatten them instead of
		 * nesting a container in a chain, which the DMA-fence API rejects. */
		merged = dma_fence_unwrap_merge(state->fence, producer);
		if (!merged) { ret = -ENOMEM; goto abort; }
		dma_fence_put(state->fence);
		dma_fence_put(producer);
		state->fence = merged;
	} else if (producer) {
		state->fence = producer;
	}
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	lya_diag_trace_fence("selected", state->fence);
#endif
	mutex_lock(&lya->diag_hold->lock);
	slot->read_fence = read_fence;
	slot->explicit_producer = explicit_producer;
	slot->implicit_producer = implicit_producer;
	slot->programmed = false;
	slot->preparing = false;
#ifdef CONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE
	slot->completed_epoch = 0;
#endif
	mutex_unlock(&lya->diag_hold->lock);
	return 0;
abort:
	if (lya_dss_fence_abort_unsubmitted(&slot->tracker, read_fence)) {
		/* An unexpected tracker state makes it unsafe to recycle this
		 * slot. Keep its references and prevent further display commits. */
		dma_fence_put(producer);
		mutex_lock(&lya->diag_hold->lock);
		slot->read_fence = read_fence;
		slot->explicit_producer = explicit_producer;
		slot->implicit_producer = implicit_producer;
		slot->state = NULL;
		slot->programmed = true;
		slot->preparing = false;
		WRITE_ONCE(lya->faulted, true);
		mutex_unlock(&lya->diag_hold->lock);
		return ret;
	}
	dma_fence_put(explicit_producer);
	dma_fence_put(implicit_producer);
	dma_fence_put(producer);
	dma_fence_put(read_fence);
release_slot:
	mutex_lock(&lya->diag_hold->lock);
	slot->obj = NULL;
	slot->state = NULL;
	slot->preparing = false;
	mutex_unlock(&lya->diag_hold->lock);
	drm_gem_object_put(obj);
	return ret;
unlock:
	mutex_unlock(&lya->diag_hold->lock);
	return ret;
}

/* Called immediately before the first potentially visible hardware update.
 * Once marked, neither cleanup nor an interrupt may release this diagnostic
 * slot without a proven hardware shutdown. */
static bool lya_diag_hold_mark(struct lya_boot_display *lya, struct drm_plane_state *state)
{
	unsigned int i;
	bool found = false;

	if (!lya->diag_hold)
		return true;
	if (lya->diag_hold->drained_retire)
		return lya_retain_mark(lya, state);
	mutex_lock(&lya->diag_hold->lock);
	for (i = 0; i < ARRAY_SIZE(lya->diag_hold->slots); i++) {
		struct lya_diag_slot *slot = &lya->diag_hold->slots[i];
		if (slot->state == state && slot->obj && !slot->preparing) {
			/* A zero status is still pending; a negative status is an
			 * unsuccessful producer. Neither may be scanned out. */
			if (!lya_diag_producer_ready(slot->explicit_producer) ||
			    !lya_diag_producer_ready(slot->implicit_producer))
				break;
			slot->programmed = true;
			found = true;
			break;
		}
	}
	mutex_unlock(&lya->diag_hold->lock);
	return found;
}

/* Only after a later, different framebuffer has completed a fresh hardware
 * frame. The current buffer is never released by its own FRAME_END. */
static int lya_diag_retire(struct lya_boot_display *lya, struct drm_plane_state *state,
			   bool drained)
{
#ifdef CONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE
	struct lya_diag_slot *new_slot = NULL;
#else
	struct lya_diag_slot *new_slot = NULL, *previous = NULL;
#endif
	unsigned int i;
	int ret = 0;

	if (!lya->diag_hold || !lya->diag_hold->recycle)
		return 0;
	if (lya->diag_hold->drained_retire)
		return drained ? lya_retain_retire(lya, state) : -EINVAL;
	mutex_lock(&lya->diag_hold->lock);
	for (i = 0; i < ARRAY_SIZE(lya->diag_hold->slots); i++) {
		struct lya_diag_slot *slot = &lya->diag_hold->slots[i];
		if (!slot->obj)
			continue;
		if (slot->state == state)
			new_slot = slot;
#ifndef CONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE
		else
			previous = slot;
#endif
	}
#ifdef CONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE
	/* A drained bus permits release of every completed predecessor. Without
	 * that handshake retain the older two-submission diagnostic policy.
	 * The configured current buffer remains pinned in either case.
	 */
	if (!new_slot || !new_slot->programmed || new_slot->completed_epoch ||
	    lya->diag_hold->completed_epoch == ~(u64)0) {
		ret = -EINVAL;
		goto out;
	}
	new_slot->completed_epoch = ++lya->diag_hold->completed_epoch;
	for (i = 0; i < ARRAY_SIZE(lya->diag_hold->slots); i++) {
		struct lya_diag_slot *slot = &lya->diag_hold->slots[i];

		if (slot == new_slot || !slot->obj || !slot->programmed ||
		    !slot->completed_epoch ||
		    slot->completed_epoch >= new_slot->completed_epoch ||
		    (!drained && new_slot->completed_epoch - slot->completed_epoch < 2))
			continue;
		ret = lya_dss_fence_retire_replaced(&slot->tracker, slot->read_fence);
		if (ret)
			goto out;
		dma_fence_put(slot->read_fence);
		dma_fence_put(slot->explicit_producer);
		dma_fence_put(slot->implicit_producer);
		drm_gem_object_put(slot->obj);
		slot->obj = NULL;
		slot->state = NULL;
		slot->read_fence = NULL;
		slot->explicit_producer = NULL;
		slot->implicit_producer = NULL;
		slot->programmed = false;
		slot->completed_epoch = 0;
	}
#else
	(void)drained;
	if (!new_slot || !new_slot->programmed || (previous && !previous->programmed)) {
		ret = -EINVAL;
		goto out;
	}
	if (previous) {
		ret = lya_dss_fence_retire_replaced(&previous->tracker, previous->read_fence);
		if (ret)
			goto out;
		dma_fence_put(previous->read_fence);
		dma_fence_put(previous->explicit_producer);
		dma_fence_put(previous->implicit_producer);
		drm_gem_object_put(previous->obj);
		previous->obj = NULL;
		previous->state = NULL;
		previous->read_fence = NULL;
		previous->explicit_producer = NULL;
		previous->implicit_producer = NULL;
		previous->programmed = false;
	}
#endif
out:
	mutex_unlock(&lya->diag_hold->lock);
	return ret;
}

static int lya_diag_retire_replaced(struct lya_boot_display *lya, struct drm_plane_state *state)
{
	return lya_diag_retire(lya, state, false);
}

/* Only the stopped-LDI + acknowledged NoC idle/restart path may use this.
 * Keep the newly configured buffer pinned: the next update can refresh it.
 */
static inline int lya_diag_retire_drained(struct lya_boot_display *lya,
					struct drm_plane_state *state)
{
	return lya_diag_retire(lya, state, true);
}

static void lya_diag_cleanup_fb(struct drm_plane *plane, struct drm_plane_state *state)
{
	struct lya_boot_display *lya = to_lya(plane->dev);
	unsigned int i;

	if (!lya->diag_hold)
		return;
	if (lya->diag_hold->drained_retire) {
		lya_retain_cleanup(plane, state);
		return;
	}
	mutex_lock(&lya->diag_hold->lock);
	for (i = 0; i < ARRAY_SIZE(lya->diag_hold->slots); i++) {
		struct lya_diag_slot *slot = &lya->diag_hold->slots[i];
		if (slot->state != state || !slot->obj)
			continue;
		/* DRM should not clean a state until prepare_fb has returned. If it
		 * ever does, retain it rather than touching a partially built fence. */
		if (slot->preparing)
			break;
		if (!slot->programmed) {
			/* If the tracker cannot prove that submission was cancelled,
			 * keep the object and fence pinned and stop further commits. */
			if (lya_dss_fence_abort_unsubmitted(&slot->tracker, slot->read_fence)) {
				WRITE_ONCE(lya->faulted, true);
				slot->state = NULL;
				break;
			}
			dma_fence_put(slot->read_fence);
			dma_fence_put(slot->explicit_producer);
			dma_fence_put(slot->implicit_producer);
			drm_gem_object_put(slot->obj);
			slot->obj = NULL;
			slot->read_fence = NULL;
			slot->explicit_producer = NULL;
			slot->implicit_producer = NULL;
		}
		/* A state object can be freed after cleanup. Never retain its pointer. */
		slot->state = NULL;
		break;
	}
	mutex_unlock(&lya->diag_hold->lock);
}

static int lya_diag_hold_prepare(struct platform_device *pdev, struct lya_boot_display *lya)
{
	struct device *dev = &pdev->dev;

	if (!of_property_read_bool(dev->of_node, "huawei,experimental-dss-hold"))
		return 0;
	if (!of_property_read_bool(dev->of_node, "huawei,experimental-cma-buffers"))
		return -EINVAL;
	lya->diag_hold = devm_kzalloc(dev, sizeof(*lya->diag_hold), GFP_KERNEL);
	if (!lya->diag_hold)
		return -ENOMEM;
	mutex_init(&lya->diag_hold->lock);
	lya->diag_hold->drained_retire = of_property_read_bool(dev->of_node, "huawei,experimental-dss-bus-drain");
	lya->diag_hold->recycle = of_property_read_bool(dev->of_node, "huawei,experimental-dss-recycle");
	if (lya->diag_hold->recycle &&
	    (!of_property_read_bool(dev->of_node, "huawei,experimental-dss-kms-direct") ||
	     !of_property_read_bool(dev->of_node, "huawei,experimental-dss-vblank")))
		return -EINVAL;
	return 0;
}
