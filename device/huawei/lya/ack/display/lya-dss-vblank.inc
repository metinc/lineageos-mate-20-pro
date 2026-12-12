/* SPDX-License-Identifier: GPL-2.0-only */
/* Optional TE-backed DRM vblank observation for the retained copy driver.
 * This does not establish that a DMA-BUF is safe to reuse. Direct diagnostics
 * must retain buffers; release fences require hardware ordering evidence.
 */
#include <linux/dma-fence.h>
#include <linux/lya-fingerprint-hbm.h>

static int lya_vblank_irq(struct notifier_block *nb, unsigned long events, void *data)
{
	struct lya_boot_display *lya = container_of(nb, struct lya_boot_display, vblank_nb);
	const struct lya_dss_irq_event *event = data;

	if (!event || event->events != events)
		return NOTIFY_DONE;
#ifdef CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE
	if (events & (LYA_DSS_IRQ_ACTIVE_START | LYA_DSS_IRQ_FRAME_END)) {
		unsigned long flags;
		u32 address = readl(lya->rdma + 0x60);
		bool completed;

		spin_lock_irqsave(&lya->frame_observe_lock, flags);
		completed = lya->frame_observe.complete;
		lya_frame_observation_irq(&lya->frame_observe, events, address);
		if (!completed && lya->frame_observe.complete)
			trace_printk("lya_frame_observe complete addr=%08x\n", address);
		spin_unlock_irqrestore(&lya->frame_observe_lock, flags);
	}
#endif
	if (events & LYA_DSS_IRQ_ACTIVE_START) {
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
		unsigned long ldi_flags;

		/* Only the one-shot programming request owns this stop. Holding the
		 * same lock as arm/refresh also closes the timeout-versus-IRQ race. */
		spin_lock_irqsave(&lya->ldi_window_lock, ldi_flags);
		if (lya->ldi_window.armed) {
			u32 ctrl = readl(lya->refresh + 0x24);

			writel(ctrl & ~1U, lya->refresh + 0x24);
			ctrl = readl(lya->refresh + 0x24);
			if (!(ctrl & 1U))
				lya_ldi_window_stopped(&lya->ldi_window);
			else
				lya_ldi_window_cancel(&lya->ldi_window);
			trace_printk("lya_ldi_window irq_ctrl=%08x stopped=%u\n",
				     ctrl, lya->ldi_window.stopped);
		}
		spin_unlock_irqrestore(&lya->ldi_window_lock, ldi_flags);
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
		unsigned long flags;

		/* A token reader must see the timestamp and sequence from the same IRQ. */
		spin_lock_irqsave(&lya->active_token_lock, flags);
		atomic64_set(&lya->active_start_ns, event->timestamp_ns);
		atomic64_inc_return_release(&lya->active_start_seq);
		spin_unlock_irqrestore(&lya->active_token_lock, flags);
#else
		atomic64_inc(&lya->active_start_seq);
#endif
		wake_up_all(&lya->active_start_wait);
	}
	if (events & LYA_DSS_IRQ_FRAME_END) {
		unsigned long flags;

		spin_lock_irqsave(&lya->frame_end_lock, flags);
		WRITE_ONCE(lya->frame_end_address, readl(lya->rdma + 0x60));
		lya->frame_end_ns = event->timestamp_ns;
		atomic64_inc_return_release(&lya->frame_end_seq);
		spin_unlock_irqrestore(&lya->frame_end_lock, flags);
		wake_up_all(&lya->active_start_wait);
	}
	if (events & LYA_DSS_IRQ_TE) {
		lya_fingerprint_hbm_te(event->timestamp_ns);
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
		/* False means DRM has vblank handling disabled (or rejected it),
		 * not that the interrupt source itself stopped. */
		if (!drm_crtc_handle_vblank(&lya->crtc))
			trace_printk("lya_vblank rejected_te\n");
#else
		drm_crtc_handle_vblank(&lya->crtc);
#endif
	}
	return NOTIFY_OK;
}

static int lya_enable_vblank(struct drm_crtc *crtc)
{
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	trace_printk("lya_vblank enable_callback hw=%u\n", to_lya(crtc->dev)->hw_vblank);
#endif
	return to_lya(crtc->dev)->hw_vblank ? 0 : -ENODEV;
}

static void lya_disable_vblank(struct drm_crtc *crtc)
{
	/* The shared IRQ owner leaves TE unmasked; DRM ignores unrequested TE. */
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	trace_printk("lya_vblank disable_callback\n");
#endif
	(void)crtc;
}

static void lya_arm_te_event(struct drm_crtc *crtc, struct drm_crtc_state *state)
{
	unsigned long flags;
	int ret;

	if (!state || !state->event)
		return;
	spin_lock_irqsave(&crtc->dev->event_lock, flags);
	ret = drm_crtc_vblank_get(crtc);
	if (!ret) {
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
		trace_printk("lya_pacing flip_armed\n");
#endif
		drm_crtc_arm_vblank_event(crtc, state->event);
	} else {
		/* Do not leave DRM's commit waiting for an event that can never be
		 * armed. An out-fence can report the error; a legacy event cannot.
		 * This software completion is not presentation or proof that any
		 * scanout buffer may be released. Stop later updates. */
		WRITE_ONCE(to_lya(crtc->dev)->faulted, true);
		if (state->event->base.fence)
			dma_fence_set_error(state->event->base.fence, ret);
		drm_crtc_send_vblank_event(crtc, state->event);
	}
	state->event = NULL;
	spin_unlock_irqrestore(&crtc->dev->event_lock, flags);
	if (ret)
		drm_err(crtc->dev, "unable to arm experimental TE event: %d\n", ret);
}

#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
/* Caller owns this atomic state and a vblank reference until update returns.
 * A verified latch is presentation, not buffer retirement: DSS read fences
 * remain pending until the later completed-frame and NoC-drain proof. */
static void lya_latch_present_event(struct lya_boot_display *lya,
				   struct drm_crtc_state *state)
{
	unsigned long flags;

	if (!state || !state->active || drm_atomic_crtc_needs_modeset(state) ||
	    READ_ONCE(lya->faulted))
		return;
	spin_lock_irqsave(&lya->crtc.dev->event_lock, flags);
	if (state->event) {
		trace_printk("lya_latched_present send\n");
		drm_crtc_send_vblank_event(&lya->crtc, state->event);
		state->event = NULL;
	}
	spin_unlock_irqrestore(&lya->crtc.dev->event_lock, flags);
}
#endif

static void lya_crtc_atomic_flush(struct drm_crtc *crtc, struct drm_atomic_state *state)
{
	struct drm_crtc_state *new = drm_atomic_get_new_crtc_state(state, crtc);
	unsigned long flags;
#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
	struct lya_boot_display *lya = to_lya(crtc->dev);
	bool completed = cmpxchg(&lya->direct_event_state, state, NULL) == state;

	/* The plane update held a vblank reference across its synchronous,
	 * ordered start/end check. This marker belongs to this atomic commit
	 * only; never use it as an old-buffer retirement signal. */
	if (completed) {
		if (!READ_ONCE(lya->faulted) && new && new->event && new->active &&
		    !drm_atomic_crtc_needs_modeset(new)) {
			trace_printk("lya_completed_event send\n");
			spin_lock_irqsave(&crtc->dev->event_lock, flags);
			drm_crtc_send_vblank_event(crtc, new->event);
			new->event = NULL;
			spin_unlock_irqrestore(&crtc->dev->event_lock, flags);
			drm_crtc_vblank_put(crtc);
			return;
		}
		drm_crtc_vblank_put(crtc);
	}
#endif

	/* A failed diagnostic update cannot produce a real pageflip. Complete
	 * DRM's bookkeeping in software; retained objects remain pinned, and the
	 * faulted device rejects later framebuffer updates. This event is not
	 * evidence that a frame was displayed or that a buffer is reusable.
	 */
	if (READ_ONCE(to_lya(crtc->dev)->faulted) && new && new->event) {
		spin_lock_irqsave(&crtc->dev->event_lock, flags);
		if (new->event->base.fence)
			dma_fence_set_error(new->event->base.fence, -EIO);
		drm_crtc_send_vblank_event(crtc, new->event);
		new->event = NULL;
		spin_unlock_irqrestore(&crtc->dev->event_lock, flags);
		return;
	}
	if (to_lya(crtc->dev)->hw_vblank && !READ_ONCE(to_lya(crtc->dev)->faulted) && new && new->active &&
	    !drm_atomic_crtc_needs_modeset(new))
		lya_arm_te_event(crtc, new);
}

static void lya_crtc_atomic_enable(struct drm_crtc *crtc, struct drm_atomic_state *state)
{
	struct drm_crtc_state *new = drm_atomic_get_new_crtc_state(state, crtc);
	unsigned long flags;

	if (!to_lya(crtc->dev)->hw_vblank)
		return;
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	trace_printk("lya_vblank crtc_on active=%u\n", new && new->active);
#endif
	drm_crtc_vblank_on(crtc);
	if (!READ_ONCE(to_lya(crtc->dev)->faulted))
		lya_arm_te_event(crtc, new);
	else if (new && new->event) {
		spin_lock_irqsave(&crtc->dev->event_lock, flags);
		if (new->event->base.fence)
			dma_fence_set_error(new->event->base.fence, -EIO);
		drm_crtc_send_vblank_event(crtc, new->event);
		new->event = NULL;
		spin_unlock_irqrestore(&crtc->dev->event_lock, flags);
	}
}

static void lya_crtc_atomic_disable(struct drm_crtc *crtc, struct drm_atomic_state *state)
{
	struct drm_crtc_state *new = drm_atomic_get_new_crtc_state(state, crtc);
	unsigned long flags;

	if (!to_lya(crtc->dev)->hw_vblank)
		return;
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	trace_printk("lya_vblank crtc_off active=%u\n", new && new->active);
#endif
	lya_panel_disable(to_lya(crtc->dev));
	drm_crtc_vblank_off(crtc);
	/* The retained copy driver has no independent panel disable. A disable
	 * event here is software completion only, never a DMA release proof.
	 */
	spin_lock_irqsave(&crtc->dev->event_lock, flags);
	if (new && new->event) {
		if (READ_ONCE(to_lya(crtc->dev)->faulted) && new->event->base.fence)
			dma_fence_set_error(new->event->base.fence, -EIO);
		drm_crtc_send_vblank_event(crtc, new->event);
		new->event = NULL;
	}
	spin_unlock_irqrestore(&crtc->dev->event_lock, flags);
}

static void lya_vblank_unregister(void *data)
{
	struct lya_boot_display *lya = data;

	lya_dss_irq_unregister(lya->dss_irq, &lya->vblank_nb);
}

static int lya_vblank_prepare(struct platform_device *pdev, struct lya_boot_display *lya)
{
	struct device *dev = &pdev->dev;
	int ret;

	if (!of_property_read_bool(dev->of_node, "huawei,experimental-dss-vblank"))
		return 0;
	lya->dss_irq = devm_lya_dss_irq_get(dev);
	if (IS_ERR(lya->dss_irq))
		return PTR_ERR(lya->dss_irq);
	ret = drm_vblank_init(&lya->sysfb.dev, 1);
	if (ret)
		return ret;
	atomic64_set(&lya->active_start_seq, 0);
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
	spin_lock_init(&lya->active_token_lock);
	atomic64_set(&lya->active_start_ns, 0);
#endif
	atomic64_set(&lya->frame_end_seq, 0);
	lya->frame_end_address = 0;
	lya->frame_end_ns = 0;
	spin_lock_init(&lya->frame_end_lock);
	init_waitqueue_head(&lya->active_start_wait);
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
	spin_lock_init(&lya->ldi_window_lock);
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE
	spin_lock_init(&lya->frame_observe_lock);
	lya_frame_observation_reset(&lya->frame_observe);
#endif
	lya->vblank_nb.notifier_call = lya_vblank_irq;
	ret = lya_dss_irq_register(lya->dss_irq, &lya->vblank_nb);
	if (ret)
		return ret;
	ret = devm_add_action_or_reset(dev, lya_vblank_unregister, lya);
	if (ret)
		return ret;
	lya->hw_vblank = true;
	return 0;
}
