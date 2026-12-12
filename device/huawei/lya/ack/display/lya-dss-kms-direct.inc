/* SPDX-License-Identifier: GPL-2.0-only */
/* Two-frame, retain-until-reboot experiment. Not a production scanout path. */
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
#include <linux/clk.h>
#include <linux/lya-ldi-clock-core.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>
#include <linux/soc/hisilicon/lya-usb-voltage.h>
#endif
#include <linux/lya-dss-porch-window.h>
/* Only eligible latched page flips can overlap validation with retirement. */
static bool overlap_retirement;
module_param(overlap_retirement, bool, 0600);
MODULE_PARM_DESC(overlap_retirement, "Admit the next atomic flip after a verified scanout latch");

struct lya_kms_direct {
	void __iomem *mctl, *smmu;
	void __iomem *mif;
	struct lya_direct_io io;
	struct lya_direct_frame last_frame;
	struct mutex commit_lock;
	/* Published only after a checked latch. The committing worker retains
	 * commit_lock and its DRM device reference through physical retirement. */
	struct drm_atomic_state *retire_owner;
	struct drm_plane_state *retire_plane;
	struct lya_direct_frame retire_frame;
	s64 retire_seq;
	int retire_dev_idx;
	bool started;
	bool fhd_active, qualify_fhd;
	bool pipeline_flush;
	bool stopped_handoff, stopped_owned, latch_present;
	u32 stopped_address;
	u64 stopped_drains;
	bool porch_window;
	bool porch_stop_written;
	u32 porch_pending;
	struct lya_porch_token porch_token;
	int (*resume_panel)(struct lya_boot_display *);
	int (*check_panel_active)(struct lya_boot_display *);
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	bool rdma_debug_observe;
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	void __iomem *media_crg;
	struct clk *ppll0, *ppll2;
	struct lya_usb_voltage *ldi_voltage;
	struct lya_ldi_clock_state clock_state;
	bool clock_resources, clock_irq_gated;
	bool bus_drain;
	u64 completed_drains;
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
	u64 consumed_active_seq;
#endif
};

#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
/* Diagnostic boot only: references and the AP PLL vote are held until
 * reboot, including on uncertain clock-transition errors. */
static u32 lya_ldi_clock_read(void *context)
{
	struct lya_boot_display *lya = context;
	return readl(lya->direct->media_crg + 0x60);
}
static void lya_ldi_clock_write(void *context, u32 value)
{
	struct lya_boot_display *lya = context;
	writel(value, lya->direct->media_crg + 0x60);
}
static bool lya_ldi_clock_stopped(void *context)
{
	struct lya_boot_display *lya = context;
	return READ_ONCE(lya->ldi_window.stopped) && !(readl(lya->refresh + 0x24) & 1);
}
static bool lya_ldi_clock_gated(void *context)
{
	struct lya_boot_display *lya = context;
	return lya->direct->clock_irq_gated;
}
static bool lya_ldi_clock_voltage(void *context)
{
	struct lya_boot_display *lya = context;
	return !lya_ldi_voltage_health(lya->direct->ldi_voltage);
}
static bool lya_ldi_clock_ppll0(void *context)
{
	struct lya_boot_display *lya = context;
	unsigned long rate = clk_get_rate(lya->direct->ppll0);
	return !lya_usb_clocks_health(lya->direct->ppll0) &&
		rate >= 1659000000UL && rate <= 1661000000UL;
}
static bool lya_ldi_clock_ppll2(void *context)
{
	struct lya_boot_display *lya = context;
	return !lya_ldi_ppll2_health(lya->direct->ppll2);
}
static struct lya_ldi_clock_io lya_ldi_clock_ops(struct lya_boot_display *lya)
{
	return (struct lya_ldi_clock_io) {
		.context = lya, .read_mux = lya_ldi_clock_read,
		.write_mux = lya_ldi_clock_write, .ldi_stopped = lya_ldi_clock_stopped,
		.irq_gated = lya_ldi_clock_gated, .voltage_held = lya_ldi_clock_voltage,
		.ppll0_ready = lya_ldi_clock_ppll0, .ppll2_pinned_ready = lya_ldi_clock_ppll2,
	};
}
static int lya_ldi_clock_acquire(struct lya_boot_display *lya)
{
	struct lya_kms_direct *d = lya->direct;
	int ret;

	if (!d->media_crg || d->clock_resources)
		return 0;
	ret = clk_prepare_enable(d->ppll0);
	if (ret)
		return ret;
	ret = lya_ldi_voltage_enable(d->ldi_voltage);
	if (ret) {
		clk_disable_unprepare(d->ppll0);
		return ret;
	}
	ret = clk_prepare_enable(d->ppll2);
	if (ret) {
		/* PLL provider keeps any reaffirmed vote on uncertain failures. */
		lya_ldi_voltage_disable(d->ldi_voltage);
		clk_disable_unprepare(d->ppll0);
		return ret;
	}
	d->clock_resources = true;
	return 0;
}
#endif

/* The direct path never dereferences the shadow plane's CPU mapping. */
static int lya_begin_fb_access(struct drm_plane *plane, struct drm_plane_state *state)
{
	if (to_lya(plane->dev)->direct)
		return 0;
	return drm_gem_begin_shadow_fb_access(plane, state);
}

static void lya_end_fb_access(struct drm_plane *plane, struct drm_plane_state *state)
{
	if (!to_lya(plane->dev)->direct)
		drm_gem_end_shadow_fb_access(plane, state);
}

static void __iomem *lya_direct_bank(struct lya_boot_display *lya, enum lya_direct_bank bank)
{
	switch (bank) {
	case LYA_DIRECT_RDMA: return lya->rdma;
	case LYA_DIRECT_MCTL: return lya->direct->mctl;
	case LYA_DIRECT_SMMU: return lya->direct->smmu;
	case LYA_DIRECT_LDI: return lya->refresh;
	}
	return NULL;
}

static u32 lya_kms_direct_read(void *ctx, enum lya_direct_bank bank, u32 offset)
{
	return readl(lya_direct_bank(ctx, bank) + offset);
}

static void lya_kms_direct_write(void *ctx, enum lya_direct_bank bank, u32 offset, u32 value)
{
	writel(value, lya_direct_bank(ctx, bank) + offset);
}

static void lya_kms_direct_barrier(void *ctx)
{
	(void)ctx;
	dsb(sy);
}

/* Keep timed-out buffers pinned: these observations are not a DMA-idle test. */
static int lya_kms_direct_timeout(struct lya_boot_display *lya,
				  const char *phase, u64 seq)
{
	drm_err(&lya->sysfb.dev,
		"direct timeout phase=%s seq=%llu active=%lld end=%lld addr=%08x vstate=%08x\n",
		phase, (unsigned long long)seq,
		(long long)atomic64_read(&lya->active_start_seq),
		(long long)atomic64_read(&lya->frame_end_seq),
		readl(lya->rdma + 0x60), readl(lya->refresh + 0x54));
	return -ETIMEDOUT;
}

static bool lya_kms_direct_live_locked(struct lya_boot_display *lya)
{
	u32 ctrl;

	if (READ_ONCE(lya->faulted))
		return false;
	if (!lya->direct || !lya->direct->started)
		return display_live(lya);
	ctrl = readl(lya->rdma + 0x1c);
	if ((ctrl == 0x28 || ctrl == 0x30) && readl(lya->rdma + 0x60) == lya->frame &&
	    !readl(lya->rdma) && !readl(lya->rdma + 4) &&
	    lya_direct_geometry_matches(readl(lya->rdma + 8), readl(lya->rdma + 12),
					lya->direct->fhd_active) &&
	    readl(lya->rdma + 0xd4) == 0xf001 && !readl(lya->rdma + 0xd8))
		return true;
	WRITE_ONCE(lya->faulted, true);
	drm_err(&lya->sysfb.dev, "direct diagnostic pipeline changed: expected=%08llx ctrl=%08x addr=%08x xy=%08x,%08x,%08x,%08x mask=%08x,%08x; stopped\n",
		(unsigned long long)lya->frame, ctrl, readl(lya->rdma + 0x60),
		readl(lya->rdma), readl(lya->rdma + 4), readl(lya->rdma + 8),
		readl(lya->rdma + 12), readl(lya->rdma + 0xd4), readl(lya->rdma + 0xd8));
	return false;
}

static bool lya_kms_direct_live(struct lya_boot_display *lya)
{
	bool live;

	if (!lya->direct)
		return display_live(lya);
	mutex_lock(&lya->direct->commit_lock);
	live = lya_kms_direct_live_locked(lya);
	mutex_unlock(&lya->direct->commit_lock);
	return live;
}

#ifdef CONFIG_HUAWEI_LYA_DSS_MIF_TRACE
/* Huawei's reset path polls these four status words per channel. The V501
 * module table maps the 0x50000 RDMA to physical row 6, while logical D2 is
 * row 0. Observe both; the words' meaning during live scanout is unknown.
 * Do not use these snapshots to signal a fence or release a buffer. */
static void lya_kms_trace_mif(struct lya_boot_display *lya, const char *phase)
{
	void __iomem *base = lya->direct->mif;
	u32 a = readl(base + 0x614), b = readl(base + 0x624);
	u32 c = readl(base + 0x634), d = readl(base + 0x644);
	u32 e = readl(base + 0x794), f = readl(base + 0x7a4);
	u32 g = readl(base + 0x7b4), h = readl(base + 0x7c4);

	trace_printk("lya_mif phase=%s row0=%08x,%08x,%08x,%08x row6=%08x,%08x,%08x,%08x\n",
		     phase, a, b, c, d, e, f, g, h);
}
#endif

/* Keep the counter and register sample from one IRQ together. An acquire
 * load of the counter alone cannot stop the next IRQ from overwriting the
 * address before it advances the counter. This is not DMA-idle evidence. */
static u64 lya_frame_end_snapshot(struct lya_boot_display *lya)
{
	unsigned long flags;
	u64 seq;

	spin_lock_irqsave(&lya->frame_end_lock, flags);
	seq = atomic64_read(&lya->frame_end_seq);
	spin_unlock_irqrestore(&lya->frame_end_lock, flags);
	return seq;
}

static bool lya_frame_end_matches(struct lya_boot_display *lya, u64 seq, u32 address)
{
	unsigned long flags;
	bool matches;

	spin_lock_irqsave(&lya->frame_end_lock, flags);
	matches = (u64)atomic64_read(&lya->frame_end_seq) != seq &&
		lya->frame_end_address == address;
	spin_unlock_irqrestore(&lya->frame_end_lock, flags);
	return matches;
}

#ifdef CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE
/* Supplement the existing separate frame-end check with a correctly ordered
 * observation armed after programming. This is not proof of DMA quiescence. */
static bool lya_kms_ordered_frame_complete(struct lya_boot_display *lya, u32 address)
{
	unsigned long flags;
	bool complete;

	spin_lock_irqsave(&lya->frame_observe_lock, flags);
	complete = lya->frame_observe.armed && lya->frame_observe.complete &&
		lya->frame_observe.address == address;
	spin_unlock_irqrestore(&lya->frame_observe_lock, flags);
	return complete;
}
#endif

#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
static void lya_ldi_window_close(struct lya_boot_display *lya, bool restart)
{
	unsigned long flags;

	spin_lock_irqsave(&lya->ldi_window_lock, flags);
	lya_ldi_window_cancel(&lya->ldi_window);
	spin_unlock_irqrestore(&lya->ldi_window_lock, flags);
	/* Any failure restores the retained display, even if stop readback failed. */
	if (restart)
		lya_display_refresh(&lya->io);
}
#endif

#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
#ifdef CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE
static int lya_kms_restart_retire_frame(struct lya_boot_display *lya,
				       const struct lya_direct_frame *frame)
{
	unsigned long flags;
	u32 address = (u32)frame->dma_address;
	u32 ctrl;
	u64 seq;
	int ret, end_ret;

	ret = lya_dss_irq_gate_begin(lya->dss_irq);
	if (ret)
		return ret;

	/* Restart the same pinned scanout after a lost frame boundary. Do
	 * not program another address or release either buffer on this path.
	 */
	ctrl = readl(lya->refresh + 0x24);
	writel(ctrl & ~1U, lya->refresh + 0x24);
	if ((readl(lya->refresh + 0x24) & 1U) ||
	    readl(lya->rdma + 0x60) != address ||
	    readl(lya->rdma + 0x64) != frame->pitch / 16U) {
		ret = -EIO;
		goto ungate;
	}
	ret = lya_dss_irq_gate_clear(lya->dss_irq);
	if (ret)
		goto ungate;
	spin_lock_irqsave(&lya->frame_observe_lock, flags);
	lya_frame_observation_reset(&lya->frame_observe);
	lya_frame_observation_arm(&lya->frame_observe, address);
	spin_unlock_irqrestore(&lya->frame_observe_lock, flags);
	seq = lya_frame_end_snapshot(lya);

ungate:
	end_ret = lya_dss_irq_gate_end(lya->dss_irq);
	if (ret || end_ret)
		return ret ?: end_ret;

	trace_printk("lya_retire_wait restart addr=%08x\n", address);
	lya_display_refresh(&lya->io);
	if (!wait_event_timeout(lya->active_start_wait,
				lya_frame_end_matches(lya, seq, address) &&
				lya_kms_ordered_frame_complete(lya, address),
				msecs_to_jiffies(1000)))
		return lya_kms_direct_timeout(lya, "retire-frame-end-restart", seq);

	drm_info(&lya->sysfb.dev, "recovered scanout after frame retirement stalled\n");
	return 0;
}
#endif

static int lya_kms_direct_drain(struct lya_boot_display *lya, bool hold_stopped)
{
	unsigned long flags;
	u32 ctrl, restore_ctrl;
	int ret;

	ret = lya_dss_irq_gate_begin(lya->dss_irq);
	if (ret)
		return ret;
	spin_lock_irqsave(&lya->ldi_window_lock, flags);
	ctrl = readl(lya->refresh + 0x24);
	restore_ctrl = ctrl;
	if (hold_stopped && !lya_ldi_window_arm(&lya->ldi_window)) {
		spin_unlock_irqrestore(&lya->ldi_window_lock, flags);
		lya_dss_irq_gate_end(lya->dss_irq);
		return -EBUSY;
	}
	writel(ctrl & ~1U, lya->refresh + 0x24);
	ctrl = readl(lya->refresh + 0x24);
	if (hold_stopped) {
		if (ctrl & 1U)
			lya_ldi_window_cancel(&lya->ldi_window);
		else
			lya_ldi_window_stopped(&lya->ldi_window);
	}
	spin_unlock_irqrestore(&lya->ldi_window_lock, flags);
	if (ctrl & 1U) {
		lya_dss_irq_gate_end(lya->dss_irq);
		return -EIO;
	}
	/* No DSS register access is allowed during the PMCTRL transaction. IRQ
	 * delivery is gated, and commit_lock excludes plane checks and updates.
	 * The configured current buffer stays pinned, including when the caller
	 * retains stopped LDI for its next transaction.
	 */
	ret = lya_ldi_bus_drain(lya->direct->ldi_voltage);
	if (ret) {
		lya_dss_irq_gate_abort(lya->dss_irq);
		return ret;
	}
	if (hold_stopped)
		restore_ctrl &= ~1U;
	writel(restore_ctrl, lya->refresh + 0x24);
	if ((readl(lya->refresh + 0x24) & 1U) != (restore_ctrl & 1U)) {
		lya_dss_irq_gate_end(lya->dss_irq);
		return -EIO;
	}
	ret = lya_dss_irq_gate_end(lya->dss_irq);
	if (!ret) {
		lya->direct->completed_drains++;
		trace_printk("lya_dss_bus_drain complete\n");
		if (hold_stopped) {
			lya->direct->stopped_owned = true;
			lya->direct->stopped_address = (u32)lya->frame;
			lya->direct->stopped_drains = lya->direct->completed_drains;
			trace_printk("lya_stopped_handoff parked addr=%08x drain=%llu\n",
				lya->direct->stopped_address, lya->direct->stopped_drains);
		}
	}
	return ret;
}
#endif

#if defined(CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW) && defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG)
static int lya_porch_sample_hw(void *ctx, struct lya_porch_sample *s)
{
 struct lya_boot_display *lya = ctx;
 unsigned long flags;
 u32 pending = 0;
 int ret;
 if (lya->direct->clock_irq_gated) {
  ret = lya_dss_irq_gate_pending(lya->dss_irq, &pending);
  if (ret) return ret;
  pending |= lya->direct->porch_pending;
 }
 spin_lock_irqsave(&lya->frame_end_lock, flags);
 s->end_seq = atomic64_read(&lya->frame_end_seq);
 spin_unlock_irqrestore(&lya->frame_end_lock, flags);
 s->active_seq = atomic64_read_acquire(&lya->active_start_seq);
 s->drain_seq = lya->direct->completed_drains;
 s->address = readl(lya->rdma + 0x60);
 s->vstate = readl(lya->refresh + 0x54);
 s->enabled = !!(readl(lya->refresh + 0x24) & 1);
 s->pending = pending;
 s->available = !READ_ONCE(lya->faulted) && !lya->direct->pipeline_flush;
 s->now_ns = ktime_get_ns();
 trace_printk("lya_porch sample gated=%u age_ns=%lld end=%llu/%llu active=%llu/%llu drain=%llu/%llu addr=%08x/%08x state=%08x enabled=%u available=%u pending=%08x\n",
  lya->direct->clock_irq_gated,
  (long long)(s->now_ns - lya->direct->porch_token.time_ns),
  s->end_seq, lya->direct->porch_token.end_seq,
  s->active_seq, lya->direct->porch_token.active_seq,
  s->drain_seq, lya->direct->porch_token.drain_seq,
  s->address, lya->direct->porch_token.address, s->vstate,
  s->enabled, s->available, s->pending);
 return 0;
}
static int lya_porch_gate_hw(void *ctx)
{
 struct lya_boot_display *lya = ctx;
 int ret = lya_dss_irq_gate_observe(lya->dss_irq, &lya->direct->porch_pending);
 lya->direct->porch_stop_written = false;
 if (!ret) lya->direct->clock_irq_gated = true;
 return ret;
}
static int lya_porch_ungate_hw(void *ctx)
{
 struct lya_boot_display *lya = ctx;
 int ret = lya_dss_irq_gate_end(lya->dss_irq);
 if (!ret) lya->direct->clock_irq_gated = false;
 return ret;
}
static int lya_porch_stop_hw(void *ctx)
{
 struct lya_boot_display *lya = ctx;
 unsigned long flags;
 u32 ctrl;
 int ret = -EBUSY;
 spin_lock_irqsave(&lya->ldi_window_lock, flags);
 if (lya_ldi_window_arm(&lya->ldi_window)) {
  ctrl = readl(lya->refresh + 0x24);
  lya->direct->porch_stop_written = true;
  writel(ctrl & ~1U, lya->refresh + 0x24);
  /* Track the write even on failed readback so abort restarts LDI. */
  lya_ldi_window_stopped(&lya->ldi_window);
  ret = (readl(lya->refresh + 0x24) & 1) ? -EIO : 0;
 }
 spin_unlock_irqrestore(&lya->ldi_window_lock, flags);
 return ret;
}
static int lya_porch_restart_hw(void *ctx)
{
 struct lya_boot_display *lya = ctx;
 if (!lya->direct->porch_stop_written) return 0;
 lya_ldi_window_close(lya, true);
 lya->direct->porch_stop_written = false;
 return (readl(lya->refresh + 0x24) & 1) ? 0 : -EIO;
}
#endif

static int lya_kms_finish_frame_locked(struct lya_boot_display *lya,
				       struct drm_plane_state *state,
				       struct lya_direct_frame frame, s64 seq,
				       bool allow_stopped_handoff);

static int lya_kms_direct_update_locked(struct lya_boot_display *lya, struct drm_plane_state *state,
					bool allow_stopped_handoff,
					struct drm_crtc_state *latch_state,
					struct drm_atomic_state *owner)
{
	struct drm_framebuffer *fb = state->fb;
	struct drm_gem_object *obj = drm_gem_fb_get_obj(fb, 0);
	struct drm_gem_dma_object *dma_obj = to_drm_gem_dma_obj(obj);
	struct lya_direct_frame frame = {
		.dma_address = (u64)dma_obj->dma_addr + fb->offsets[0],
		.physical_address = (u64)dma_obj->dma_addr + fb->offsets[0],
		.size = obj->size - fb->offsets[0],
		.expected_current_address = lya->frame,
		.pitch = fb->pitches[0], .fourcc = fb->format->format,
		.flush_pipeline = lya->direct->pipeline_flush,
		.fhd_active = lya->direct->fhd_active,
		.qualify_fhd = lya->direct->qualify_fhd,
#ifdef CONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH
		.defer_refresh = true,
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_OVL_FLUSH
		.flush_overlay = true,
#endif
	};
	s64 seq = atomic64_read_acquire(&lya->active_start_seq);
	long waited;
	u32 rdma[8], smmu[6];
	u32 observed_addr, observed_stride;
	bool snapshot = false, programmed = false;
	int ret, end_ret;
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	bool clock_restore_failed = false;
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
	unsigned long ldi_flags;
	bool ldi_stopped;
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
	unsigned long token_flags;
	bool token_claimed = false;
	u64 token_timestamp, token_now, token_consumed;
#ifdef CONFIG_HUAWEI_LYA_DSS_WAIT_TE_WINDOW
	bool token_wait_te;
	u32 token_vstate;
#endif
#endif

#ifndef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
	(void)latch_state;
#endif
#ifndef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	(void)allow_stopped_handoff;
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	ret = lya_ldi_clock_acquire(lya);
	if (ret)
		return ret;
#endif
#if defined(CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW) && defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG)
	if (lya->direct->stopped_owned) {
		bool valid;

		ret = lya_dss_irq_gate_begin(lya->dss_irq);
		if (ret)
			return ret;
		spin_lock_irqsave(&lya->ldi_window_lock, ldi_flags);
		valid = lya->direct->stopped_handoff && lya->direct->bus_drain &&
			lya->direct->started && !lya->direct->pipeline_flush &&
			!READ_ONCE(lya->faulted) && lya->ldi_window.stopped &&
			!lya->ldi_window.armed && !(readl(lya->refresh + 0x24) & 1) &&
			lya->direct->stopped_drains == lya->direct->completed_drains &&
			lya->direct->stopped_address == (u32)lya->frame &&
			readl(lya->rdma + 0x60) == lya->direct->stopped_address;
		spin_unlock_irqrestore(&lya->ldi_window_lock, ldi_flags);
		if (!valid) {
			lya_dss_irq_gate_end(lya->dss_irq);
			return -EIO;
		}
		/* Hardware has remained disabled since a completed frame and drain.
		 * Keep its current object pinned; this consumes programming ownership
		 * only. The new frame still needs its own latch/completion/drain. */
		lya->direct->stopped_owned = false;
		trace_printk("lya_stopped_handoff claimed addr=%08x drain=%llu\n",
			lya->direct->stopped_address, lya->direct->stopped_drains);
		goto programming_gate_owned;
	}
 if (lya->direct->porch_window && lya->direct->bus_drain && lya->direct->started) {
  struct lya_porch_io porch = {lya, lya_porch_sample_hw, lya_porch_gate_hw,
   lya_porch_ungate_hw, lya_porch_stop_hw, lya_porch_restart_hw};
  ret = lya_porch_try(&porch, &lya->direct->porch_token);
  if (ret < 0) return ret;
  if (ret) {
   trace_printk("lya_porch accepted end=%llu age_ns=%llu\n",
    lya->direct->porch_token.end_seq,
    ktime_get_ns() - lya->direct->porch_token.time_ns);
   goto programming_gate_owned;
  }
 }
#endif
	/* Request a refresh of the currently retained frame and wait for a new
	 * active-start IRQ, as Huawei's command-mode path does before configuring
	 * the next frame. This is diagnostic synchronization, not release proof.
	 */
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
	/* Diagnostic: claim an unconsumed, recent IRQ once, otherwise retain the
	 * original refresh/wait. This does not change predecessor retirement. */
	spin_lock_irqsave(&lya->active_token_lock, token_flags);
	seq = atomic64_read(&lya->active_start_seq);
	token_timestamp = atomic64_read(&lya->active_start_ns);
	token_now = ktime_get_ns();
	token_consumed = lya->direct->consumed_active_seq;
#ifdef CONFIG_HUAWEI_LYA_DSS_WAIT_TE_WINDOW
	/* Experimental programming window only, never a retirement proof. A
	 * second check is required after disable_irq(), which can sleep. */
	token_vstate = readl(lya->refresh + 0x54);
	token_wait_te = token_vstate == 0x80;
	token_claimed = lya_vactive_token_claim(seq, token_timestamp, token_now,
					       token_wait_te ? 32000000ULL : 25000000ULL,
					       &lya->direct->consumed_active_seq);
#else
	token_claimed = lya_vactive_token_claim(seq, token_timestamp,
					       token_now, 25000000ULL,
					       &lya->direct->consumed_active_seq);
#endif
	spin_unlock_irqrestore(&lya->active_token_lock, token_flags);
#ifdef CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE
	/* Kirin 980 LDI_VSTATE (Huawei soc_dss_interface.h). Observation only:
	 * its meaning here does not establish that an old DMA read has retired. */
	if (tracing_is_on())
		trace_printk("lya_vactive_token check seq=%llu consumed=%llu age_ns=%lld claimed=%u vstate=%08x\n",
			     (u64)seq, token_consumed,
			     token_now >= token_timestamp && token_timestamp ?
				(s64)(token_now - token_timestamp) : -1LL,
			     token_claimed, readl(lya->refresh + 0x54));
#endif
	if (!token_claimed) {
	refresh_active:
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
		/* Arm and request the frame under the IRQ lock so a handler cannot
		 * stop LDI between those two operations. This controls programming,
		 * and is not evidence that an older DMA read is retired. */
		spin_lock_irqsave(&lya->ldi_window_lock, ldi_flags);
		if (!lya_ldi_window_arm(&lya->ldi_window)) {
			spin_unlock_irqrestore(&lya->ldi_window_lock, ldi_flags);
			return -EBUSY;
		}
		seq = atomic64_read(&lya->active_start_seq);
		lya_display_refresh(&lya->io);
		spin_unlock_irqrestore(&lya->ldi_window_lock, ldi_flags);
#else
		lya_display_refresh(&lya->io);
#endif
		waited = wait_event_timeout(lya->active_start_wait,
			atomic64_read(&lya->active_start_seq) != seq, msecs_to_jiffies(1000));
		if (!waited) {
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
			lya_ldi_window_close(lya, true);
#endif
			return lya_kms_direct_timeout(lya, "pre-program-active", seq);
		}
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
		spin_lock_irqsave(&lya->ldi_window_lock, ldi_flags);
		ldi_stopped = lya->ldi_window.stopped;
		spin_unlock_irqrestore(&lya->ldi_window_lock, ldi_flags);
		if (!ldi_stopped) {
			lya_ldi_window_close(lya, true);
			return -EIO;
		}
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
		lya->direct->consumed_active_seq = atomic64_read_acquire(&lya->active_start_seq);
	}
#endif
	ret = lya_dss_irq_gate_begin(lya->dss_irq);
	if (ret) {
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
		lya_ldi_window_close(lya, true);
#endif
		return ret;
	}
#if defined(CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW) && defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG)
programming_gate_owned:
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	lya->direct->clock_irq_gated = true;
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE
	if (tracing_is_on())
		trace_printk("lya_vstate phase=gate state=%08x\n", readl(lya->refresh + 0x54));
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
	if (token_claimed) {
		u64 now = ktime_get_ns();

		/* The gate can sleep. Do not use a token that expired while waiting. */
		if (now < token_timestamp ||
#ifdef CONFIG_HUAWEI_LYA_DSS_WAIT_TE_WINDOW
		    now - token_timestamp > (token_wait_te ? 32000000ULL : 25000000ULL) ||
		    (token_wait_te && readl(lya->refresh + 0x54) != 0x80) ||
		    atomic64_read(&lya->active_start_seq) != seq) {
#else
		    now - token_timestamp > 25000000ULL) {
#endif
			ret = lya_dss_irq_gate_end(lya->dss_irq);
			if (ret)
				return ret;
			token_claimed = false;
			seq = atomic64_read_acquire(&lya->active_start_seq);
			goto refresh_active;
		}
		trace_printk("lya_vactive_token reused seq=%llu\n",
			     (unsigned long long)seq);
	}
#endif
	ret = 0;
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	if (lya->direct->media_crg) {
		struct lya_ldi_clock_io clock_io = lya_ldi_clock_ops(lya);

		if (!lya->direct->clock_state.dirty)
			ret = lya_ldi_clock_select(&clock_io, &lya->direct->clock_state);
		else if (!lya_ldi_clock_guard(&clock_io) ||
			 (lya_ldi_clock_read(lya) & (LYA_LDI_MUX_MASK | LYA_LDI_DIV_MASK)) !=
			 (LYA_LDI_PLL2_MUX | LYA_LDI_DIV6))
			ret = -EIO;
		if (ret && lya->direct->clock_state.dirty &&
		    lya_ldi_clock_restore(&clock_io, &lya->direct->clock_state))
			clock_restore_failed = true;
	}
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_DIAG_DATA_GATE
	/* Huawei V501 enables LDI_CTRL bit 2 for a command-mode frame.
	 * Try this only inside our stopped, IRQ-gated diagnostic window. It
	 * remains set for this diagnostic boot; reference reboot restores the
	 * bootloader configuration. A readback failure must not submit a frame. */
	{
		u32 ctrl = readl(lya->refresh + 0x24);

		if (!lya->ldi_window.stopped || (ctrl & 1U)) {
			ret = -EIO;
		} else {
			writel(ctrl | 4U, lya->refresh + 0x24);
			ctrl = readl(lya->refresh + 0x24);
			if ((ctrl & 5U) != 4U)
				ret = -EIO;
			trace_printk("lya_data_gate ctrl=%08x result=%d\n", ctrl, ret);
		}
	}
#endif
	/* Retain the new object even if a later guard or write fails. */
	if (ret) {
		/* IRQ gate and stopped-window cleanup below remain mandatory. */
	} else if (!lya_diag_hold_mark(lya, state)) {
		ret = -EINVAL;
	} else {
#ifdef CONFIG_HUAWEI_LYA_DSS_MIF_TRACE
		lya_kms_trace_mif(lya, "before");
#endif
		ret = lya_dss_direct_execute(&lya->direct->io, &frame);
		if (!ret) {
			lya->frame = frame.dma_address;
			lya->direct->last_frame = frame;
			lya->direct->started = true;
			programmed = true;
			/* Discard events latched during programming before the
			 * later DRM event is armed. Lost events may stall the test;
			 * retained buffers must not be released on a timeout.
			 */
			if (!ret)
				ret = lya_dss_irq_gate_clear(lya->dss_irq);
#ifdef CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE
			if (!ret) {
				unsigned long flags;

				spin_lock_irqsave(&lya->frame_observe_lock, flags);
				lya_frame_observation_reset(&lya->frame_observe);
				if (lya_frame_observation_arm(&lya->frame_observe,
							      (u32)frame.dma_address))
					trace_printk("lya_frame_observe arm addr=%08x\n",
						     (u32)frame.dma_address);
				spin_unlock_irqrestore(&lya->frame_observe_lock, flags);
			}
#endif
		}
	}
	if (ret) {
		static const u32 offsets[] = { 0x1c, 0x60, 0x00, 0x04, 0x08, 0x0c, 0xd4, 0xd8 };
		unsigned int i;

		for (i = 0; i < ARRAY_SIZE(offsets); ++i)
			rdma[i] = readl(lya->rdma + offsets[i]);
		smmu[0] = readl(lya->direct->smmu);
		for (i = 0; i < 4; ++i)
			smmu[i + 1] = readl(lya->direct->smmu + 0x20 + i * 4);
		smmu[5] = readl(lya->direct->smmu + 0x74);
		snapshot = true;
	}
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	lya->direct->clock_irq_gated = false;
#endif
	end_ret = lya_dss_irq_gate_end(lya->dss_irq);
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW
	if (ret || end_ret || !programmed)
		lya_ldi_window_close(lya,
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
				     !clock_restore_failed
#else
				     true
#endif
		);
#ifndef CONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH
	else
		lya_ldi_window_close(lya, false);
#endif
#endif
	if (snapshot)
		drm_err(&lya->sysfb.dev,
			"direct failure %d: expected=%08x rdma ctrl=%08x addr=%08x xy=%08x,%08x,%08x,%08x mask=%08x,%08x smmu=%08x streams=%08x,%08x,%08x,%08x,%08x\n",
			ret, frame.expected_current_address, rdma[0], rdma[1], rdma[2], rdma[3],
			rdma[4], rdma[5], rdma[6], rdma[7], smmu[0], smmu[1], smmu[2],
			smmu[3], smmu[4], smmu[5]);
	if (ret || end_ret)
		return ret ? ret : end_ret;
	if (!programmed)
		return -EIO;
	/* MCTL commits at a later frame: immediate register readback may still
	 * show the old address even though the new frame is queued. Request and
	 * observe a fresh ACTIVE_START after IRQ delivery is restored, then check
	 * the actual address and stride. The buffer remains pinned on all paths.
	 */
	seq = atomic64_read(&lya->active_start_seq);
	lya_display_refresh(&lya->io);
#if defined(CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW) && defined(CONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH)
	/* Direct programming left LDI disabled. The refresh above restarted it;
	 * release ownership only afterwards, including on the timeout path. */
	lya_ldi_window_close(lya, false);
#endif
	waited = wait_event_timeout(lya->active_start_wait,
		atomic64_read(&lya->active_start_seq) != seq, msecs_to_jiffies(1000));
	if (!waited)
		return lya_kms_direct_timeout(lya, "post-program-active", seq);
	observed_addr = readl(lya->rdma + 0x60);
	observed_stride = readl(lya->rdma + 0x64);
	if (observed_addr != (u32)frame.dma_address ||
	    observed_stride != frame.pitch / 16U) {
#ifdef CONFIG_HUAWEI_LYA_DSS_LATCH_RETRY
		/* A fresh active-start may still precede the MCTL latch. Retain both
		 * buffers and permit exactly one more fresh frame before failing. */
		trace_printk("lya_latch_retry addr=%08x stride=%08x\n",
			     observed_addr, observed_stride);
		seq = atomic64_read(&lya->active_start_seq);
		lya_display_refresh(&lya->io);
		waited = wait_event_timeout(lya->active_start_wait,
			atomic64_read(&lya->active_start_seq) != seq, msecs_to_jiffies(1000));
		if (!waited)
			return lya_kms_direct_timeout(lya, "latch-retry-active", seq);
		observed_addr = readl(lya->rdma + 0x60);
		observed_stride = readl(lya->rdma + 0x64);
#endif
		if (observed_addr != (u32)frame.dma_address ||
		    observed_stride != frame.pitch / 16U) {
			drm_err(&lya->sysfb.dev, "direct readback mismatch: expected=%08x/%08x observed=%08x/%08x\n",
				(u32)frame.dma_address, frame.pitch / 16U,
				observed_addr, observed_stride);
			return -EIO;
		}
	}
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	if (tracing_is_on()) {
		trace_printk("lya_pacing latch addr=%08x stride=%08x\n",
			     observed_addr, observed_stride);
		/* Huawei samples interface idle during shutdown. */
		trace_printk("lya_mctl_itf phase=latch status=%08x\n",
			     readl(lya->direct->mctl + 0x2c4));
		/* D2 timeout registers are diagnostic observations. */
		if (lya->direct->rdma_debug_observe)
			trace_printk("lya_rdma_debug phase=latch dbg0=%08x dbg1=%08x\n",
				     readl(lya->rdma + 0x838), readl(lya->rdma + 0x83c));
	}
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_MIF_TRACE
	lya_kms_trace_mif(lya, "active");
#endif
	/* Notification can wake a higher-priority compositor and preempt us.
	 * Preserve this frame's end baseline before publishing its latch. */
	if (lya->diag_hold && lya->diag_hold->recycle)
		seq = lya_frame_end_snapshot(lya);
#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
	if (lya->direct->latch_present) {
#if defined(CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL) && defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG)
		struct lya_kms_direct *direct = lya->direct;

		/* Publish before signaling the present fence. A compositor woken
		 * by that fence can immediately validate the following frame. */
		if (owner && READ_ONCE(overlap_retirement) && latch_state &&
		    latch_state->event && latch_state->active &&
		    !drm_atomic_crtc_needs_modeset(latch_state) &&
		    direct->stopped_handoff && direct->bus_drain && lya->diag_hold &&
		    lya->diag_hold->recycle && lya->diag_hold->drained_retire) {
			if (!lya_kms_direct_live_locked(lya) ||
			    !drm_dev_enter(&lya->sysfb.dev, &direct->retire_dev_idx))
				return -EIO;
			direct->retire_plane = state;
			direct->retire_frame = frame;
			direct->retire_seq = seq;
			smp_store_release(&direct->retire_owner, owner);
		}
#endif
		lya_latch_present_event(lya, latch_state);
#if defined(CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL) && defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG)
		if (owner && direct->retire_owner == owner && latch_state->event) {
			direct->retire_plane = NULL;
			smp_store_release(&direct->retire_owner, NULL);
			drm_dev_exit(direct->retire_dev_idx);
		}
#endif
	}
#endif
	if (owner && lya->direct->retire_owner == owner)
		return 0;
	return lya_kms_finish_frame_locked(lya, state, frame, seq, allow_stopped_handoff);
}

static int lya_kms_finish_frame_locked(struct lya_boot_display *lya,
				       struct drm_plane_state *state,
				       struct lya_direct_frame frame, s64 seq,
				       bool allow_stopped_handoff)
{
	long waited;
	int ret;

	(void)allow_stopped_handoff;
	lockdep_assert_held(&lya->direct->commit_lock);
	if (lya->diag_hold && lya->diag_hold->recycle) {
		/* Require a later, separate completed frame with the new RDMA
		 * address before releasing its predecessor. A timeout or mismatch
		 * deliberately leaves both buffers retained.
		 */
#ifdef CONFIG_HUAWEI_LYA_DSS_DEFER_RETIRE_REFRESH
		/* The refresh already requested above may finish on its own. */
		waited = wait_event_timeout(lya->active_start_wait,
			lya_frame_end_matches(lya, seq, (u32)frame.dma_address)
#ifdef CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE
			&& lya_kms_ordered_frame_complete(lya, (u32)frame.dma_address)
#endif
			,
			msecs_to_jiffies(25));
		if (!waited) {
			trace_printk("lya_retire_wait fallback\n");
#endif
		lya_display_refresh(&lya->io);
		waited = wait_event_timeout(lya->active_start_wait,
			lya_frame_end_matches(lya, seq, (u32)frame.dma_address)
#ifdef CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE
			&& lya_kms_ordered_frame_complete(lya, (u32)frame.dma_address)
#endif
			,
			msecs_to_jiffies(1000));
#ifdef CONFIG_HUAWEI_LYA_DSS_DEFER_RETIRE_REFRESH
		} else {
			trace_printk("lya_retire_wait natural\n");
		}
#endif
		if (!waited) {
#if defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG) && defined(CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE)
			if (lya->direct->bus_drain) {
				ret = lya_kms_restart_retire_frame(lya, &frame);
				if (ret)
					return ret;
			} else
#endif
				return lya_kms_direct_timeout(lya, "retire-frame-end", seq);
		}
#ifdef CONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE
		if (tracing_is_on())
			trace_printk("lya_vstate phase=retire state=%08x\n",
				     readl(lya->refresh + 0x54));
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_MIF_TRACE
		lya_kms_trace_mif(lya, "retire");
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
		if (tracing_is_on()) {
			/* Sample before signaling the read fence can wake a producer. */
			trace_printk("lya_mctl_itf phase=before_retire status=%08x\n",
				     readl(lya->direct->mctl + 0x2c4));
			if (lya->direct->rdma_debug_observe)
				trace_printk("lya_rdma_debug phase=before_retire dbg0=%08x dbg1=%08x\n",
					     readl(lya->rdma + 0x838), readl(lya->rdma + 0x83c));
		}
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
		if (lya->direct->bus_drain) {
			ret = lya_kms_direct_drain(lya, allow_stopped_handoff &&
						lya->direct->stopped_handoff);
			if (ret)
				return ret;
			ret = lya_diag_retire_drained(lya, state);
		} else
#endif
			ret = lya_diag_retire_replaced(lya, state);
		if (ret)
			return ret;
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
  if (lya->direct->porch_window && lya->direct->bus_drain) {
   unsigned long flags;
   spin_lock_irqsave(&lya->frame_end_lock, flags);
   lya->direct->porch_token = (struct lya_porch_token){
    .end_seq=atomic64_read(&lya->frame_end_seq),
    .active_seq=atomic64_read_acquire(&lya->active_start_seq),
    .drain_seq=lya->direct->completed_drains,
    .time_ns=lya->frame_end_ns, .address=frame.dma_address};
   spin_unlock_irqrestore(&lya->frame_end_lock, flags);
  }
#endif
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
		if (tracing_is_on()) {
			trace_printk("lya_mctl_itf phase=retire status=%08x\n",
				     readl(lya->direct->mctl + 0x2c4));
			trace_printk("lya_pacing retire_after addr=%08x\n", (u32)frame.dma_address);
		}
#endif
	}
	if (tracing_is_on())
		pr_info("lya-dss: direct diagnostic programmed addr=%08x stride=%u active_seq=%lld\n",
			(u32)frame.dma_address, frame.pitch,
			(long long)atomic64_read(&lya->active_start_seq));
	return 0;
}

static int lya_kms_direct_update(struct lya_boot_display *lya, struct drm_plane_state *state,
				 struct drm_atomic_state *owner, struct drm_crtc_state *latch_state)
{
	int ret;

	mutex_lock(&lya->direct->commit_lock);
	if (READ_ONCE(lya->faulted))
		ret = -EIO;
	else
		ret = lya->direct->resume_panel ? lya->direct->resume_panel(lya) : 0;
	if (!ret)
		ret = lya_kms_direct_update_locked(lya, state, true, latch_state, owner);
	if (!ret && owner && lya->direct->retire_owner == owner)
		return 0; /* The same worker completes and unlocks in commit_tail. */
	if (!ret && lya->direct->check_panel_active)
		ret = lya->direct->check_panel_active(lya);
	if (ret)
		WRITE_ONCE(lya->faulted, true);
	mutex_unlock(&lya->direct->commit_lock);
	return ret;
}

static int lya_kms_direct_prepare(struct platform_device *pdev, struct lya_boot_display *lya)
{
	struct device *dev = &pdev->dev;
	struct lya_kms_direct *direct;

	if (!of_property_read_bool(dev->of_node, "huawei,experimental-dss-kms-direct"))
		return 0;
	if (!lya->diag_hold || !lya->hw_vblank || !lya->dss_irq)
		return -EINVAL;
	direct = devm_kzalloc(dev, sizeof(*direct), GFP_KERNEL);
	if (!direct)
		return -ENOMEM;
#ifdef CONFIG_HUAWEI_LYA_DSS_IRQ_TRACE
	direct->rdma_debug_observe = of_property_read_bool(dev->of_node,
							 "huawei,diagnostic-rdma-debug");
#endif
	mutex_init(&direct->commit_lock);
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
	direct->consumed_active_seq = atomic64_read_acquire(&lya->active_start_seq);
#endif
	if (!devm_request_mem_region(dev, 0xe8610000, 0x1000, "lya-dss-mctl") ||
	    !devm_request_mem_region(dev, 0xe8680000, 0x1000, "lya-dss-smmu"))
		return -EBUSY;
	direct->mctl = devm_ioremap(dev, 0xe8610000, 0x1000);
	direct->smmu = devm_ioremap(dev, 0xe8680000, 0x1000);
	if (!direct->mctl || !direct->smmu)
		return -ENOMEM;
 if (IS_ENABLED(CONFIG_HUAWEI_LYA_DSS_MIF_TRACE) ||
     of_property_read_bool(dev->of_node,"huawei,native-mif")) {
  if (!devm_request_mem_region(dev,0xe860a000,0x1000,"lya-dss-mif")) return -EBUSY;
  direct->mif=devm_ioremap(dev,0xe860a000,0x1000);
  if(!direct->mif) return -ENOMEM;
 }

	direct->io = (struct lya_direct_io) {
		.ctx = lya, .read = lya_kms_direct_read, .write = lya_kms_direct_write,
		.sync_io = lya_kms_direct_barrier,
	};
	if (of_property_read_bool(dev->of_node, "huawei,porch-program-window") ||
	    of_property_read_bool(dev->of_node, "huawei,stopped-frame-handoff")) {
		struct device_node *power = of_parse_phandle(dev->of_node, "huawei,dss-power", 0);
		bool native_clocks = power && of_property_read_bool(power, "huawei,native-dss-clocks");

		of_node_put(power);
		if (!native_clocks)
			return -EINVAL;
	}
	if ((of_property_read_bool(dev->of_node, "huawei,porch-program-window") ||
	     of_property_read_bool(dev->of_node, "huawei,stopped-frame-handoff")) &&
	    (!IS_ENABLED(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG) ||
	     !IS_ENABLED(CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW) ||
	     !IS_ENABLED(CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE) ||
	     IS_ENABLED(CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE) ||
	     !of_property_read_bool(dev->of_node, "huawei,experimental-dss-bus-drain") ||
	     !of_property_read_bool(dev->of_node, "huawei,native-channel-reset") ||
	     !of_property_read_bool(dev->of_node, "huawei,native-boe-ldi")))
		return -EINVAL;
	if (of_property_read_bool(dev->of_node, "huawei,latched-present-event") &&
	    (!IS_ENABLED(CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT) ||
	     !of_property_read_bool(dev->of_node, "huawei,stopped-frame-handoff")))
		return -EINVAL;
	direct->latch_present = of_property_read_bool(dev->of_node, "huawei,latched-present-event");
	if (of_property_read_bool(dev->of_node, "huawei,stopped-frame-handoff") &&
	    (!IS_ENABLED(CONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH) ||
	     of_property_read_bool(dev->of_node, "huawei,porch-program-window")))
		return -EINVAL;
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	direct->stopped_handoff = of_property_read_bool(dev->of_node, "huawei,stopped-frame-handoff");
	direct->bus_drain = of_property_read_bool(dev->of_node, "huawei,experimental-dss-bus-drain");
	direct->porch_window = of_property_read_bool(dev->of_node, "huawei,porch-program-window");
#if !defined(CONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW) || !defined(CONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE)
	if (direct->bus_drain)
		return -EINVAL;
#endif
	if (direct->bus_drain &&
	    (!of_property_read_bool(dev->of_node, "huawei,experimental-ldi-clock") ||
	     !lya->diag_hold->recycle))
		return -EINVAL;
	if (of_property_read_bool(dev->of_node, "huawei,experimental-ldi-clock")) {
		direct->media_crg = devm_ioremap(dev, 0xe87ff000, 0x1000);
		if (!direct->media_crg)
			return -ENOMEM;
		direct->ppll0 = devm_clk_get(dev, "ldi-ppll0");
		if (IS_ERR(direct->ppll0))
			return PTR_ERR(direct->ppll0);
		direct->ppll2 = devm_clk_get(dev, "ldi-ppll2");
		if (IS_ERR(direct->ppll2))
			return PTR_ERR(direct->ppll2);
		direct->ldi_voltage = devm_lya_ldi_voltage_get(dev);
		if (IS_ERR(direct->ldi_voltage))
			return PTR_ERR(direct->ldi_voltage);
	}
#endif
	lya->direct = direct;
	lya->direct_dma_import = true;
	return 0;
}
