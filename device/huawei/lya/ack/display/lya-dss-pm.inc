/* SPDX-License-Identifier: GPL-2.0-only */
/* The DRM helper owns modeset locking and the saved atomic framebuffer state.
 * Never hold commit_lock across it: panel disable/update acquire that lock.
 * The atomic callbacks are void, so check the hardware fault latch as well as
 * the helper result. An uncertain suspend pins the saved state until reboot;
 * do not attempt a hardware restore from that state.
 */
static int lya_display_pm_suspend(struct device *dev)
{
	struct lya_boot_display *lya = dev_get_drvdata(dev);
	struct drm_device *drm = &lya->sysfb.dev;
	int ret;

	if (READ_ONCE(lya->faulted))
		return -EIO;
	if (drm->mode_config.suspend_state)
		return -EBUSY;
	ret = drm_mode_config_helper_suspend(drm);
	if (!ret && READ_ONCE(lya->faulted))
		ret = -EIO;
	dev_info(dev, "display system suspend ret=%d saved=%u faulted=%u\n",
		 ret, !!drm->mode_config.suspend_state, READ_ONCE(lya->faulted));
	return ret;
}

static int lya_display_pm_resume(struct device *dev)
{
	struct lya_boot_display *lya = dev_get_drvdata(dev);
	struct drm_device *drm = &lya->sysfb.dev;
	int ret;

	if (READ_ONCE(lya->faulted))
		return -EIO;
	if (!drm->mode_config.suspend_state)
		return -EINVAL;
	ret = drm_mode_config_helper_resume(drm);
	if (!ret && READ_ONCE(lya->faulted))
		ret = -EIO;
	dev_info(dev, "display system resume ret=%d saved=%u faulted=%u\n",
		 ret, !!drm->mode_config.suspend_state, READ_ONCE(lya->faulted));
	return ret;
}

static DEFINE_SIMPLE_DEV_PM_OPS(lya_display_pm_ops, lya_display_pm_suspend,
			       lya_display_pm_resume);
