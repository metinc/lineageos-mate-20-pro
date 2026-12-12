/* SPDX-License-Identifier: GPL-2.0-only */
/* Opt-in diagnostic. The KMS event is commit bookkeeping, not proof that
 * hardware has stopped reading a prior buffer. Existing retention remains. */
#ifdef CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL
static void lya_dss_atomic_commit_tail(struct drm_atomic_state *state)
{
	struct drm_device *dev = state->dev;
	struct lya_boot_display *lya = to_lya(dev);
	struct lya_kms_direct *direct = lya->direct;
	bool retire;

	/* A following disable or modeset must also wait for physical
	 * retirement, even if it would otherwise skip the plane update. */
	if (smp_load_acquire(&direct->retire_owner)) {
		mutex_lock(&direct->commit_lock);
		mutex_unlock(&direct->commit_lock);
	}

	drm_atomic_helper_commit_modeset_disables(dev, state);
	drm_atomic_helper_commit_planes(dev, state, 0);
	drm_atomic_helper_commit_modeset_enables(dev, state);
	drm_atomic_helper_fake_vblank(state);
	retire = READ_ONCE(direct->retire_owner) == state;
	drm_atomic_helper_commit_hw_done(state);
	if (retire) {
		int idx = direct->retire_dev_idx;
		int ret;

		lockdep_assert_held(&direct->commit_lock);
		if (tracing_is_on())
			trace_printk("lya_flip_hw_done\n");
		ret = lya_kms_finish_frame_locked(lya, direct->retire_plane,
						  direct->retire_frame, direct->retire_seq, true);
		if (!ret && direct->check_panel_active)
			ret = direct->check_panel_active(lya);
		if (ret) {
			WRITE_ONCE(lya->faulted, true);
			drm_err(dev, "latched frame retirement failed: %d\n", ret);
		} else {
			pr_info_once("lya-dss: completed frame and NoC drain after DRM hardware commit completion\n");
		}
		direct->retire_plane = NULL;
		smp_store_release(&direct->retire_owner, NULL);
		mutex_unlock(&direct->commit_lock);
		drm_dev_exit(idx);
	}
	drm_atomic_helper_wait_for_flip_done(dev, state);
	drm_atomic_helper_cleanup_planes(dev, state);
}

static const struct drm_mode_config_helper_funcs lya_dss_mode_helpers = {
	.atomic_commit_tail = lya_dss_atomic_commit_tail,
};
#endif
