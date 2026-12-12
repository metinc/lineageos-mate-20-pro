// SPDX-License-Identifier: GPL-2.0-only
/* Unified LYA DRM/KMS driver with retained BOE command-mode scanout.
 * Direct scanout, fences and clock ownership are provided by the included
 * DSS helpers. Host PHY/DSC initialization remains inherited.
 */
#include <linux/aperture.h>
#include <linux/io.h>
#include <linux/lya-dss-ldi-window.h>
#include <linux/lya-dss-vactive-token.h>
#include <linux/lya-dss-frame-observe.h>
#include <linux/lya-dss-direct.h>
#include <linux/ioport.h>
#include <linux/dma-fence-unwrap.h>
#include <linux/lya-dss-fence.h>
#include <linux/lya-dss-resv.h>
#include <linux/notifier.h>
#include <linux/wait.h>
#include <linux/lya-dss-irq.h>
#include <drm/drm_vblank.h>
#include <linux/dma-mapping.h>
#include <linux/iommu.h>
#include <linux/overflow.h>
#include <linux/dma-buf.h>
#include <linux/scatterlist.h>
#include <linux/slab.h>
#include <drm/drm_gem_dma_helper.h>
#include <drm/drm_framebuffer.h>
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/platform_device.h>
#include <linux/pm.h>
#include <linux/lya_screen_console.h>

#include <drm/drm_atomic.h>
#include <drm/drm_atomic_helper.h>
#include <drm/drm_atomic_state_helper.h>
#include <drm/drm_connector.h>
#include <drm/drm_drv.h>
#include <drm/drm_fourcc.h>
#include <drm/drm_gem_atomic_helper.h>
#include <drm/drm_gem_framebuffer_helper.h>
#include <drm/drm_gem_shmem_helper.h>
#include <drm/drm_managed.h>
#include <drm/drm_modeset_helper_vtables.h>
#include <drm/drm_modeset_helper.h>
#include <drm/drm_probe_helper.h>

#include "drm_sysfb_helper.h"
#include "lya-boot-display-core.h"
#include "lya-boe-scanout.h"

struct lya_diag_hold;

struct lya_kms_direct;
struct lya_panel;

struct lya_boot_display {
	struct drm_sysfb_device sysfb;
	struct drm_plane plane;
	struct drm_crtc crtc;
	struct drm_encoder encoder;
	struct drm_connector connector;
	void __iomem *rdma, *refresh;
	unsigned long frame;
	struct lya_display_io io;
	bool faulted;
	bool handed_off;
	spinlock_t ldi_window_lock;
	struct lya_ldi_window ldi_window;
	spinlock_t frame_observe_lock;
	struct lya_frame_observation frame_observe;
	struct lya_kms_direct *direct;
	struct lya_panel *panel;
#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
	struct drm_atomic_state *direct_event_state;
#endif
	struct lya_diag_hold *diag_hold;
	struct lya_dss_irq *dss_irq;
	struct notifier_block vblank_nb;
	bool hw_vblank;
	atomic64_t active_start_seq;
#ifdef CONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE
	spinlock_t active_token_lock;
	atomic64_t active_start_ns;
#endif
	atomic64_t frame_end_seq;
	u32 frame_end_address;
	u64 frame_end_ns;
	spinlock_t frame_end_lock;
	wait_queue_head_t active_start_wait;
	bool direct_dma_import;
};

static struct lya_boot_display *to_lya(struct drm_device *dev)
{
	return container_of(to_drm_sysfb_device(dev), struct lya_boot_display, sysfb);
}

static unsigned int rdma_read(void *context, unsigned int offset)
{
	struct lya_boot_display *lya = context;

	return readl(lya->rdma + offset);
}

static unsigned int refresh_read(void *context, unsigned int offset)
{
	struct lya_boot_display *lya = context;

	return readl(lya->refresh + offset);
}

static void refresh_write(void *context, unsigned int offset, unsigned int value)
{
	struct lya_boot_display *lya = context;

	writel(value, lya->refresh + offset);
}

static void display_barrier(void *context)
{
	dsb(sy);
}

static bool display_live(struct lya_boot_display *lya)
{
	unsigned long frame;

	if (READ_ONCE(lya->faulted))
		return false;
	if (lya_display_valid(&lya->io, lya->frame, &frame))
		return true;
	WRITE_ONCE(lya->faulted, true);
	drm_err(&lya->sysfb.dev, "boot pipeline changed; display access stopped\n");
	return false;
}

static int lya_dma_validate_plane(struct drm_plane *, struct drm_atomic_state *);

static int lya_panel_disable(struct lya_boot_display *lya);
static int lya_panel_resume_locked(struct lya_boot_display *lya);

#include "lya-dss-vblank.inc"

#include "lya-dss-hold.inc"

#include "lya-dss-kms-direct.inc"

#include "lya-dss-commit-tail.inc"

static int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)
{
	struct lya_boot_display *lya = to_lya(plane->dev);
	struct drm_plane_state *new = drm_atomic_get_new_plane_state(state, plane);
	struct drm_crtc_state *cs = new->crtc ?
		drm_atomic_get_new_crtc_state(state, new->crtc) : NULL;
	int idx, ret;
	bool live;

	if (!drm_dev_enter(plane->dev, &idx))
		return -ENODEV;

	if (cs && cs->active && !drm_atomic_crtc_needs_modeset(cs) &&
	    lya->direct && smp_load_acquire(&lya->direct->retire_owner))
		live = !READ_ONCE(lya->faulted);
	else
		live = lya_kms_direct_live(lya);
	if (!live && new->fb)
		ret = -EIO;
	else
		ret = drm_sysfb_plane_helper_atomic_check(plane, state);
	if (!ret)
		ret = lya_dma_validate_plane(plane, state);
	drm_dev_exit(idx);
	return ret;
}

static void plane_update(struct drm_plane *plane, struct drm_atomic_state *state)
{
	struct lya_boot_display *lya = to_lya(plane->dev);
	struct drm_plane_state *new = drm_atomic_get_new_plane_state(state, plane);
	int idx;

	if (!drm_dev_enter(plane->dev, &idx))
		return;
	if (!new->visible || !lya_kms_direct_live(lya))
		goto out;
	/* Retain boot logs until userspace actually presents its first frame.
	 * Atomic commit workers are sleepable; no framebuffer console is added.
	 */
	if (!lya->handed_off) {
		lya_screen_console_stop();
		lya->handed_off = true;
		if (!lya_kms_direct_live(lya))
			goto out;
	}
	if (lya->direct) {
		int ret;
#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
		bool event_ref = false;
		struct drm_crtc_state *cs = new->crtc ?
			drm_atomic_get_new_crtc_state(state, new->crtc) : NULL;
		if (cs && cs->active && cs->event && !drm_atomic_crtc_needs_modeset(cs) &&
		    !drm_crtc_vblank_get(new->crtc))
			event_ref = true;
#endif
		ret = lya_kms_direct_update(lya, new, state,
#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
					    event_ref ? cs : NULL
#else
					    NULL
#endif
		);
#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT
		if (event_ref) {
			if (!ret && cs->event)
				WRITE_ONCE(lya->direct_event_state, state);
			else
				drm_crtc_vblank_put(new->crtc);
		}
#endif
		if (ret) {
			WRITE_ONCE(lya->faulted, true);
			drm_err(plane->dev, "direct diagnostic update failed: %d\n", ret);
		}
		goto out;
	}
	if (!lya_diag_hold_mark(lya, new)) {
		drm_err(plane->dev, "diagnostic framebuffer not retained\n");
		goto out;
	}
	drm_sysfb_plane_helper_atomic_update(plane, state);
	if (display_live(lya))
		lya_display_refresh(&lya->io);
out:
	drm_dev_exit(idx);
}

static void plane_disable(struct drm_plane *plane, struct drm_atomic_state *state)
{
	struct lya_boot_display *lya = to_lya(plane->dev);
	int idx;

	if (!drm_dev_enter(plane->dev, &idx))
		return;
	if (lya->direct)
		goto out;
	if (!lya->handed_off || !display_live(lya))
		goto out;
	drm_sysfb_plane_helper_atomic_disable(plane, state);
	if (display_live(lya))
		lya_display_refresh(&lya->io);
out:
	drm_dev_exit(idx);
}

static const struct drm_plane_helper_funcs plane_helpers = {
	.begin_fb_access = lya_begin_fb_access,
	.end_fb_access = lya_end_fb_access,
	.prepare_fb = lya_diag_prepare_fb,
	.cleanup_fb = lya_diag_cleanup_fb,
	.atomic_check = plane_check,
	.atomic_update = plane_update,
	.atomic_disable = plane_disable,
};
static const struct drm_plane_funcs plane_funcs = {
	DRM_SYSFB_PLANE_FUNCS,
	.destroy = drm_plane_cleanup,
};
static const struct drm_crtc_helper_funcs crtc_helpers = {
	DRM_SYSFB_CRTC_HELPER_FUNCS,
	.atomic_flush = lya_crtc_atomic_flush,
	.atomic_enable = lya_crtc_atomic_enable,
	.atomic_disable = lya_crtc_atomic_disable,
};
static const struct drm_crtc_funcs crtc_funcs = {
	DRM_SYSFB_CRTC_FUNCS,
	.enable_vblank = lya_enable_vblank,
	.disable_vblank = lya_disable_vblank,
	.destroy = drm_crtc_cleanup,
};
static const struct drm_encoder_funcs encoder_funcs = {
	.destroy = drm_encoder_cleanup,
};
static const struct drm_connector_helper_funcs connector_helpers = {
	DRM_SYSFB_CONNECTOR_HELPER_FUNCS,
};
static const struct drm_connector_funcs connector_funcs = {
	DRM_SYSFB_CONNECTOR_FUNCS,
	.destroy = drm_connector_cleanup,
};
static const struct drm_mode_config_funcs mode_funcs = {
	DRM_SYSFB_MODE_CONFIG_FUNCS,
};
static const u32 formats[] = {
	DRM_FORMAT_XRGB8888, DRM_FORMAT_ARGB8888,
	DRM_FORMAT_XBGR8888, DRM_FORMAT_ABGR8888,
};
static const u64 modifiers[] = { DRM_SYSFB_PLANE_FORMAT_MODIFIERS };

DEFINE_DRM_GEM_FOPS(lya_drm_fops);
static const struct drm_driver lya_drm_driver = {
	DRM_GEM_SHMEM_DRIVER_OPS,
	.name = "lya-boot-display",
	.desc = "LYA retained command-mode boot display",
	.major = 1,
	.minor = 0,
	.driver_features = DRIVER_ATOMIC | DRIVER_GEM | DRIVER_MODESET,
	.fops = &lya_drm_fops,
};

#include "lya-dss-dma.inc"
#include "lya-dss-panel.inc"

static void __iomem *map_window(struct platform_device *pdev, unsigned int index,
			       resource_size_t address)
{
	struct resource *r = platform_get_resource(pdev, IORESOURCE_MEM, index);

	if (!r || r->start != address || resource_size(r) != 0x1000)
		return ERR_PTR(-EINVAL);
	return devm_ioremap_resource(&pdev->dev, r);
}

static int validate_logo(struct device *dev)
{
	struct device_node *node = of_parse_phandle(dev->of_node, "memory-region", 0);
	struct resource r;
	int ret;

	if (!node)
		return -EINVAL;
	ret = of_address_to_resource(node, 0, &r);
	if (!ret && (r.start != LYA_DISPLAY_LOGO_START ||
		     resource_size(&r) != LYA_DISPLAY_LOGO_END - LYA_DISPLAY_LOGO_START ||
		     !of_property_read_bool(node, "no-map")))
		ret = -EINVAL;
	of_node_put(node);
	return ret;
}

#include "lya-dss-observe.inc"

static int lya_display_probe(struct platform_device *pdev)
{
	struct device *parent = &pdev->dev;
	struct lya_boot_display *lya;
	struct drm_device *dev;
	void __iomem *pixels;
	int ret;

	if (!of_machine_is_compatible("huawei,lya") ||
	    !of_property_read_bool(parent->of_node, "huawei,retain-boot-pipeline"))
		return -ENODEV;
	ret = validate_logo(parent);
	if (ret)
		return ret;
	ret = lya_dma_prepare(parent);
	if (ret)
		return ret;
	lya = devm_drm_dev_alloc(parent, lya_choose_drm_driver(parent), struct lya_boot_display, sysfb.dev);
	if (IS_ERR(lya))
		return PTR_ERR(lya);
	dev = &lya->sysfb.dev;
	platform_set_drvdata(pdev, lya);
	ret = lya_diag_hold_prepare(pdev, lya);
	if (ret)
		return ret;
	lya->rdma = map_window(pdev, 0, 0xe8650000);
	if (IS_ERR(lya->rdma))
		return PTR_ERR(lya->rdma);
	lya->refresh = map_window(pdev, 1, 0xe867d000);
	if (IS_ERR(lya->refresh))
		return PTR_ERR(lya->refresh);
	lya->io = (struct lya_display_io) {
		.context = lya, .rdma_read = rdma_read, .refresh_read = refresh_read,
		.refresh_write = refresh_write, .sync_io = display_barrier,
	};
	if (!lya_display_valid(&lya->io, 0, &lya->frame))
		return dev_err_probe(parent, -ENODEV, "boot display guard rejected\n");
	lya_report_d2_smmu(parent, lya);
	ret = devm_aperture_acquire_for_platform_device(pdev, lya->frame, LYA_DISPLAY_BYTES);
	if (ret)
		return ret;
	pixels = devm_ioremap(parent, lya->frame, LYA_DISPLAY_BYTES);
	if (!pixels)
		return -ENOMEM;
	iosys_map_set_vaddr_iomem(&lya->sysfb.fb_addr, pixels);
	lya->sysfb.fb_mode = drm_sysfb_mode(LYA_SCAN_WIDTH, LYA_SCAN_HEIGHT, 0, 0);
	/* XRGB userspace is converted to opaque ARGB, as in the known text writer. */
	lya->sysfb.fb_format = drm_format_info(DRM_FORMAT_ARGB8888);
	lya->sysfb.fb_pitch = LYA_DISPLAY_PITCH;
	ret = drmm_mode_config_init(dev);
	if (ret)
		return ret;
	/* Framebuffer objects include off-screen Android layers. These limits
	 * describe objects, not supported scanout modes. The fixed mode helper
	 * and lya_dma_validate_plane() enforce the physical full-screen geometry.
	 */
	dev->mode_config.min_width = dev->mode_config.min_height = 1;
	dev->mode_config.max_width = max_t(unsigned int, LYA_DISPLAY_WIDTH, 4096);
	dev->mode_config.max_height = max_t(unsigned int, LYA_DISPLAY_HEIGHT, 4096);
	dev->mode_config.preferred_depth = 24;
	dev->mode_config.funcs = &mode_funcs;
	ret = drm_universal_plane_init(dev, &lya->plane, 0, &plane_funcs,
				       formats, ARRAY_SIZE(formats), modifiers,
				       DRM_PLANE_TYPE_PRIMARY, NULL);
	if (ret)
		return ret;
	drm_plane_helper_add(&lya->plane, &plane_helpers);
	drm_plane_enable_fb_damage_clips(&lya->plane);
	ret = drm_crtc_init_with_planes(dev, &lya->crtc, &lya->plane, NULL, &crtc_funcs, NULL);
	if (ret)
		return ret;
	drm_crtc_helper_add(&lya->crtc, &crtc_helpers);
	ret = lya_vblank_prepare(pdev, lya);
	if (ret)
		return ret;
	ret = lya_kms_direct_prepare(pdev, lya);
	if (ret)
		return ret;
	ret = lya_panel_prepare(pdev, lya);
	if (ret)
		return ret;
#ifdef CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL
	if (lya->direct)
		dev->mode_config.helper_private = &lya_dss_mode_helpers;
#endif
	if (LYA_BOE_FHD_SCANOUT && (!lya->panel || !lya->panel->native_channel_reset ||
	    !lya->panel->native_ovl || !lya->panel->native_post_scf ||
	    !lya->diag_hold->drained_retire))
		return dev_err_probe(parent, -EINVAL, "FHD scanout requires the reconstructed DSS pipeline and drained retirement\n");
	ret = drm_encoder_init(dev, &lya->encoder, &encoder_funcs, DRM_MODE_ENCODER_NONE, NULL);
	if (ret)
		return ret;
	lya->encoder.possible_crtcs = drm_crtc_mask(&lya->crtc);
	ret = drm_connector_init(dev, &lya->connector, &connector_funcs, DRM_MODE_CONNECTOR_DSI);
	if (ret)
		return ret;
	drm_connector_helper_add(&lya->connector, &connector_helpers);
	ret = drm_connector_attach_encoder(&lya->connector, &lya->encoder);
	if (ret)
		return ret;
	drm_mode_config_reset(dev);
	ret = drm_dev_register(dev, 0);
	if (ret)
		return ret;
	dev_info(parent, "DRM/KMS ready, %ux%u source and 1440x3120 panel, retained buffer at %#lx\n",
		 LYA_SCAN_WIDTH, LYA_SCAN_HEIGHT, lya->frame);
	return 0;
}

static void lya_display_shutdown(struct platform_device *pdev)
{
	struct lya_boot_display *lya = platform_get_drvdata(pdev);

	drm_atomic_helper_shutdown(&lya->sysfb.dev);
}

static void lya_display_remove(struct platform_device *pdev)
{
	struct lya_boot_display *lya = platform_get_drvdata(pdev);

	/* Outstanding userspace references must not touch devm mappings again. */
	WRITE_ONCE(lya->faulted, true);
	drm_dev_unplug(&lya->sysfb.dev);
	drm_atomic_helper_shutdown(&lya->sysfb.dev);
}

#include "lya-dss-pm.inc"

static const struct of_device_id lya_display_match[] = {
	{ .compatible = "huawei,lya-boot-display" }, {}
};
MODULE_DEVICE_TABLE(of, lya_display_match);
static struct platform_driver lya_display_driver = {
	.probe = lya_display_probe,
	.shutdown = lya_display_shutdown,
	.remove = lya_display_remove,
	.driver = { .name = "lya-boot-display", .of_match_table = lya_display_match,
		    .pm = pm_sleep_ptr(&lya_display_pm_ops),
		    .suppress_bind_attrs = true },
};
builtin_platform_driver(lya_display_driver);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Initial LYA DRM output with retained firmware display state");
