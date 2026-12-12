/* SPDX-License-Identifier: GPL-2.0-only */
/* Serialized BOE power, native DSC/DPHY/DSI and opt-in LDI reconstruction.
 * External resources and the remaining DSS pipeline still need cold setup. */
#include <linux/delay.h>
#include <linux/backlight.h>
#include <linux/devm-helpers.h>
#include <linux/lya-fingerprint-hbm.h>
#include "lya-dsi-command.h"
#include "lya-boe-r66451-commands.h"
#include "lya-boe-r66451-hbm.h"
#include "lya-panel-brightness.h"
#include "lya-dsi-ulps.h"
#include "lya-panel-power.h"
#include "lya-boe-dsc.h"
#include "lya-boe-dphy.h"
#include "lya-boe-dsi-host.h"
#include "lya-boe-ldi.h"
#include "lya-boe-dpp-dbuf.h"
#include "lya-boe-lp-policy.h"
#include "lya-boe-post-color.h"
#include "lya-boe-post-scf.h"
#include "lya-boe-color-lut.h"
#include "lya-boe-hiace.h"
#include "lya-boe-mctl.h"
#include "lya-boe-ovl.h"
#include "lya-boe-dfc.h"
#include "lya-boe-rdma.h"
#include "lya-boe-mif.h"
#include "lya-boe-aif.h"
#include "lya-boe-channel.h"
#include <linux/iopoll.h>
#include <linux/lya-vivobus-dvfs.h>
#include "lya-dss-power.h"
#include <linux/lya-dsi0-resources.h>

enum lya_boe_revision {
	LYA_BOE_UNKNOWN,
	LYA_BOE_V4,
	LYA_BOE_VN1,
	LYA_BOE_VN2,
};

struct lya_panel {
	void __iomem *dsi;
	struct lya_dsi_io io;
	struct drm_framebuffer *park_fb;
	struct drm_plane_state park;
	bool sleeping;
	u32 ldi_ctrl;
	struct lya_panel_brightness brightness;
	struct backlight_device *backlight;
	enum lya_boe_revision revision;
	const u8 *hbm_exit;
	unsigned int hbm_exit_size;
	struct delayed_work hbm_timeout;
	unsigned long hbm_deadline;
	bool use_ulps;
	struct lya_dsi_ulps ulps;
	struct lya_panel_power *power;
	bool native_dsc;
	bool native_dphy;
	bool native_dsi_host;
	bool native_ldi;
	bool native_power;
	bool native_resources, resource_window, resource_drained, native_pctrl;
	bool native_pipeline, pipeline_window, pipeline_active, native_lp, native_post_color, native_post_scf, native_color_lut;
	bool native_channel_reset;
	struct lya_channel_state channel_state;
	bool native_aif;
	void __iomem *aif;
	struct lya_pipeline_state aif_state;
	bool native_mif;
	struct lya_pipeline_state mif_state;
	bool native_rdma;
	struct lya_pipeline_state rdma_state;
	bool native_dfc;
	struct lya_pipeline_state dfc_state;
	bool native_ovl;
	void __iomem *ovl;
	struct lya_pipeline_state ovl_state;
	bool native_mctl;
	struct lya_mctl_state mctl_state;
	bool native_hiace;
	void __iomem *hiace;
	struct lya_hiace_state hiace_state;
	struct lya_hiace_io hiace_io;
	struct lya_color_state color_state;
	void __iomem *color_gamma, *color_degamma, *color_gmp;
	u64 pipeline_drain;
	void __iomem *dpp, *dbuf, *lp_base, *post_lut;
	struct lya_pipeline_io pipeline_io;
	struct lya_pipeline_state pipeline_state, lp_state, post_color_state, post_scf_state;
	struct lya_pipeline_io lp_io;
	unsigned int sleep_phy;
	struct lya_boot_display *lya;
	bool ldi_pending_active;
	void __iomem *itf;
	struct lya_dsc_io dsc_io;
};

static unsigned int lya_panel_dsc_read(void *ctx, unsigned int offset)
{
	return readl(((struct lya_panel *)ctx)->itf + offset);
}
static void lya_panel_dsc_write(void *ctx, unsigned int offset, unsigned int value)
{
	writel(value, ((struct lya_panel *)ctx)->itf + offset);
}

static unsigned int lya_panel_read(void *ctx, unsigned int offset)
{
	return readl(((struct lya_panel *)ctx)->dsi + offset);
}
static void lya_panel_write(void *ctx, unsigned int offset, unsigned int value)
{
	writel(value, ((struct lya_panel *)ctx)->dsi + offset);
}
static void lya_panel_delay(void *ctx, unsigned int us)
{
	if (us >= 1000)
		usleep_range(us, us + 100);
	else if (us)
		udelay(us);
}

/* Caller owns the commit lock and has acquired the active panel clocks. */
static int lya_panel_end_hbm(struct lya_panel *p)
{
	int ret;

	if (!p->hbm_exit)
		return 0;
	lya_fingerprint_hbm_cancel();
	ret = lya_dsi_sequence(&p->io, p->hbm_exit, p->hbm_exit_size);
	if (ret)
		return ret;
	p->hbm_exit = NULL;
	cancel_delayed_work(&p->hbm_timeout);
	if (p->brightness.applied == p->brightness.target)
		return 0;
	return lya_panel_brightness_apply(&p->io, &p->brightness,
					  p->brightness.target, false);
}

#if IS_ENABLED(CONFIG_BACKLIGHT_CLASS_DEVICE) && defined(CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG)
static int lya_backlight_update(struct backlight_device *backlight)
{
	struct lya_boot_display *lya = bl_get_data(backlight);
	struct lya_panel *p = lya->panel;
	unsigned int requested = backlight_get_brightness(backlight);
	int ret;

	/* Backlight core holds update_lock. Resume uses the cached target and
	 * never acquires that lock while holding commit_lock. */
	mutex_lock(&lya->direct->commit_lock);
	if (READ_ONCE(lya->faulted)) {
		ret = -EIO;
		goto out;
	}
	if (!p->sleeping) {
		if (!lya_kms_direct_live_locked(lya)) {
			ret = -EIO;
			goto out;
		}
		ret = lya_ldi_clock_acquire(lya);
		if (ret)
			goto out;
	}
	if (p->hbm_exit && requested) {
		p->brightness.target = max(requested, 0x79U);
		ret = 0;
		goto out;
	}
	ret = lya_panel_end_hbm(p);
	if (ret)
		goto out;
	ret = lya_panel_brightness_apply(&p->io, &p->brightness, requested, p->sleeping);
	if (!ret)
		trace_printk("lya_panel brightness target=%u applied=%u sleeping=%u\n",
			     p->brightness.target, p->brightness.applied, p->sleeping);
out:
	if (ret) {
		WRITE_ONCE(lya->faulted, true);
		drm_err(&lya->sysfb.dev, "panel brightness failed: %d; buffers retained\n", ret);
	}
	mutex_unlock(&lya->direct->commit_lock);
	return ret;
}

static int lya_backlight_get(struct backlight_device *backlight)
{
	struct lya_boot_display *lya = bl_get_data(backlight);
	return READ_ONCE(lya->panel->brightness.applied);
}

static const struct backlight_ops lya_backlight_ops = {
	.update_status = lya_backlight_update,
	.get_brightness = lya_backlight_get,
};

static int lya_panel_identify(struct lya_panel *p)
{
	static const struct {
		u8 signature[8];
		enum lya_boe_revision revision;
	} revisions[] = {
		{ { 0x02, 0xa1, 0x09, 0x14, 0x0f, 0x88, 0x00, 0x00 }, LYA_BOE_V4 },
		{ { 0x00, 0xe9, 0x02, 0x16, 0x0f, 0x87, 0x00, 0x00 }, LYA_BOE_VN1 },
		{ { 0x02, 0xa0, 0x06, 0x75, 0x0f, 0x88, 0x00, 0x00 }, LYA_BOE_VN2 },
		{ { 0x02, 0xa0, 0x06, 0x75, 0x0f, 0x88, 0x01, 0x01 }, LYA_BOE_VN2 },
	};
	u8 data[15];
	unsigned int i;
	int ret;

	if (p->revision)
		return 0;
	ret = lya_dsi_dcs_read(&p->io, 0xcf, data, sizeof(data));
	if (ret)
		return ret;

	/* The Huawei RX adapter starts at the one-based index 7. */
	for (i = 0; i < ARRAY_SIZE(revisions); i++) {
		if (!memcmp(data + 6, revisions[i].signature, sizeof(revisions[i].signature))) {
			p->revision = revisions[i].revision;
			return 0;
		}
	}
	return -ENODEV;
}

static int lya_panel_hbm_clocks(struct lya_panel *p)
{
	struct lya_boot_display *lya = p->lya;

	if (p->sleeping || !lya_kms_direct_live_locked(lya))
		return -EAGAIN;
	return lya_ldi_clock_acquire(lya);
}

static ssize_t panel_revision_show(struct device *dev,
				   struct device_attribute *attr, char *buf)
{
	static const char * const names[] = {
		[LYA_BOE_V4] = "V4", [LYA_BOE_VN1] = "VN1", [LYA_BOE_VN2] = "VN2",
	};
	struct lya_boot_display *lya = bl_get_data(to_backlight_device(dev));
	struct lya_panel *p = lya->panel;
	int ret;

	mutex_lock(&lya->direct->commit_lock);
	ret = p->revision ? 0 : lya_panel_hbm_clocks(p);
	if (!ret)
		ret = lya_panel_identify(p);
	mutex_unlock(&lya->direct->commit_lock);
	return ret ? ret : sysfs_emit(buf, "%s\n", names[p->revision]);
}
static DEVICE_ATTR(panel_revision, 0400, panel_revision_show, NULL);

static int lya_panel_start_hbm(struct lya_panel *p)
{
	static const struct {
		const u8 *on, *off;
		unsigned int on_size, off_size;
	} modes[] = {
#define HBM_MODE(on, off) { lya_boe_hbm_prepare_##on, lya_boe_hbm_exit_##off, \
	sizeof(lya_boe_hbm_prepare_##on), sizeof(lya_boe_hbm_exit_##off) }
		HBM_MODE(fir, fir), HBM_MODE(sec, sec), HBM_MODE(thi, thi),
		HBM_MODE(fou, fou), HBM_MODE(thi, thi_new),
#undef HBM_MODE
	};
	unsigned int level = p->brightness.applied;
	unsigned int mode;
	bool vn2;
	int ret;

	if (!level)
		return -EAGAIN;
	ret = lya_panel_identify(p);
	if (ret)
		return ret;
	vn2 = p->revision == LYA_BOE_VN2;
	if (level < 121 || level > (vn2 ? 3976 : 3975))
		return -ERANGE;
	if (level < (vn2 ? 672 : 233))
		mode = 0;
	else if (level < (vn2 ? 1653 : 534))
		mode = 1;
	else if (level == (vn2 ? 3976 : 3975))
		mode = 3;
	else
		mode = vn2 ? 4 : 2;

	/* Retain the exit sequence even if entry fails after a partial write. */
	p->hbm_exit = modes[mode].off;
	p->hbm_exit_size = modes[mode].off_size;
	p->hbm_deadline = jiffies + msecs_to_jiffies(1200);
	mod_delayed_work(system_freezable_wq, &p->hbm_timeout, msecs_to_jiffies(1200));
	ret = lya_dsi_sequence(&p->io, modes[mode].on, modes[mode].on_size);
	if (ret)
		lya_panel_end_hbm(p);
	else
		lya_fingerprint_hbm_arm();
	return ret;
}

static void lya_panel_hbm_timeout(struct work_struct *work)
{
	struct lya_panel *p = container_of(to_delayed_work(work), struct lya_panel, hbm_timeout);
	struct lya_boot_display *lya = p->lya;
	unsigned long now;
	int ret;

	mutex_lock(&lya->direct->commit_lock);
	now = jiffies;
	if (!p->hbm_exit)
		goto out;
	if (time_before(now, p->hbm_deadline)) {
		mod_delayed_work(system_freezable_wq, &p->hbm_timeout, p->hbm_deadline - now);
		goto out;
	}
	ret = lya_panel_hbm_clocks(p);
	if (!ret)
		ret = lya_panel_end_hbm(p);
	if (ret)
		drm_err(&lya->sysfb.dev, "fingerprint illumination restore failed: %d\n", ret);
out:
	mutex_unlock(&lya->direct->commit_lock);
}

static ssize_t fingerprint_hbm_show(struct device *dev,
				    struct device_attribute *attr, char *buf)
{
	struct lya_boot_display *lya = bl_get_data(to_backlight_device(dev));

	return sysfs_emit(buf, "%d\n", !!READ_ONCE(lya->panel->hbm_exit));
}

static ssize_t fingerprint_hbm_store(struct device *dev,
				     struct device_attribute *attr,
				     const char *buf, size_t count)
{
	struct lya_boot_display *lya = bl_get_data(to_backlight_device(dev));
	struct lya_panel *p = lya->panel;
	bool on;
	int ret = kstrtobool(buf, &on);

	if (ret)
		return ret;
	mutex_lock(&lya->direct->commit_lock);
	if (on && p->hbm_exit) {
		/* An earlier request can still need cleanup after a partial write. */
		ret = -EBUSY;
	} else if (on || p->hbm_exit) {
		ret = lya_panel_hbm_clocks(p);
		if (!ret)
			ret = on ? lya_panel_start_hbm(p) : lya_panel_end_hbm(p);
	}
	mutex_unlock(&lya->direct->commit_lock);
	return ret ? ret : count;
}
static DEVICE_ATTR(fingerprint_hbm, 0600, fingerprint_hbm_show, fingerprint_hbm_store);

static ssize_t fingerprint_hbm_ready_show(struct device *dev,
					  struct device_attribute *attr, char *buf)
{
	return sysfs_emit(buf, "%d\n", lya_fingerprint_hbm_illuminated());
}
static DEVICE_ATTR_RO(fingerprint_hbm_ready);

static struct attribute *lya_panel_fingerprint_attrs[] = {
	&dev_attr_panel_revision.attr,
	&dev_attr_fingerprint_hbm.attr,
	&dev_attr_fingerprint_hbm_ready.attr,
	NULL,
};

static const struct attribute_group lya_panel_fingerprint_group = {
	.attrs = lya_panel_fingerprint_attrs,
};

static int lya_backlight_register(struct platform_device *pdev, struct lya_boot_display *lya)
{
	const struct backlight_properties props = {
		.type = BACKLIGHT_RAW, .max_brightness = 0xfff, .brightness = 0x666,
		.power = BACKLIGHT_POWER_ON, .scale = BACKLIGHT_SCALE_UNKNOWN,
	};
	struct lya_panel *p = lya->panel;
	int ret;
	p->backlight = devm_backlight_device_register(&pdev->dev, "lya-panel", &pdev->dev,
						   lya, &lya_backlight_ops, &props);
	if (IS_ERR(p->backlight))
		return PTR_ERR(p->backlight);
	/* Establish a known hardware value; an inherited bootloader value is
	 * not an actual_brightness observation. */
	ret = backlight_update_status(p->backlight);
	if (ret || !of_property_read_bool(pdev->dev.of_node, "huawei,fingerprint-panel"))
		return ret;
	ret = devm_delayed_work_autocancel(&p->backlight->dev, &p->hbm_timeout,
					  lya_panel_hbm_timeout);
	if (ret)
		return ret;
	return devm_device_add_group(&p->backlight->dev, &lya_panel_fingerprint_group);
}
#else
static int lya_backlight_register(struct platform_device *pdev, struct lya_boot_display *lya)
{
	(void)pdev;
	lya->panel->brightness.target = 0x666;
	return 0;
}
#endif

static const struct drm_framebuffer_funcs lya_park_funcs = {
	.destroy = drm_gem_fb_destroy,
};

static int lya_panel_allocate_park(struct lya_boot_display *lya)
{
	struct lya_panel *p = lya->panel;
	struct drm_device *dev = &lya->sysfb.dev;
	struct drm_gem_dma_object *obj;
	struct drm_framebuffer *fb;
	struct sg_table *sgt;
	struct drm_mode_fb_cmd2 cmd = {
		.width = 1440, .height = 3120, .pixel_format = DRM_FORMAT_XRGB8888,
		.pitches = { 5760 },
	};
	u64 physical;
	int ret;

	if (p->park_fb)
		return 0;
	obj = drm_gem_dma_create(dev, 5760 * 3120);
	if (IS_ERR(obj))
		return PTR_ERR(obj);
	sgt = drm_gem_dma_get_sg_table(obj);
	if (IS_ERR(sgt)) {
		ret = PTR_ERR(sgt);
		goto put;
	}
	ret = lya_dma_validate_phys(sgt, obj->base.size, &physical);
	sg_free_table(sgt);
	kfree(sgt);
	if (ret || physical != obj->dma_addr) {
		ret = ret ?: -EINVAL;
		goto put;
	}
	memset(obj->vaddr, 0, obj->base.size);
	dma_wmb();
	fb = kzalloc(sizeof(*fb), GFP_KERNEL);
	if (!fb) {
		ret = -ENOMEM;
		goto put;
	}
	drm_helper_mode_fill_fb_struct(dev, fb, drm_format_info(cmd.pixel_format), &cmd);
	fb->obj[0] = &obj->base;
	ret = drm_framebuffer_init(dev, fb, &lya_park_funcs);
	if (ret) {
		kfree(fb);
		goto put;
	}
	/* Driver-owned immutable storage. No producer or userspace handle. Keep
	 * this reference across sleep and all future UI updates until reboot.
	 */
	p->park_fb = fb;
	p->park.fb = fb;
	p->park.plane = &lya->plane;
	p->park.crtc = &lya->crtc;
	p->park.crtc_w = 1440;
	p->park.crtc_h = 3120;
	p->park.src_w = 1440U << 16;
	p->park.src_h = 3120U << 16;
	p->park.visible = true;
	return 0;
put:
	drm_gem_object_put(&obj->base);
	return ret;
}

static int lya_panel_resource_ready(void *ctx)
{
	struct lya_panel *p = ctx;
	struct lya_boot_display *lya = p->lya;
	if (!p->resource_window || !p->resource_drained || READ_ONCE(lya->faulted) ||
	    (readl(lya->refresh + 0x24) & 1) || !lya_ldi_clock_voltage(lya))
		return -EIO;
	lockdep_assert_held(&lya->direct->commit_lock);
	return lya_dss_power_pin(lya->sysfb.dev.dev);
}
static int lya_panel_resource_quiet(void *ctx)
{
	struct lya_panel *p = ctx;
	if (p->io.read(p, 0) != 0x01201210) return -ENODEV;
	return (p->io.read(p, 4) & 1) || (p->io.read(p, 0x94) & 3) ||
		(p->io.read(p, 0xa0) & 15) || p->io.read(p, 0xa8) ? -EBUSY : 0;
}
static int lya_panel_resources_wake(struct lya_boot_display *lya)
{
	struct lya_panel *p = lya->panel;
	int ret, end;
	ret = lya_dss_irq_gate_begin(lya->dss_irq);
	if (ret) return ret;
	p->resource_window = true;
	ret = lya_dsi0_resources_wake(lya->direct->ppll0, p);
	/* APB is now owned/on. Re-enter the source-defined host-off state before
	 * reconstructing fields; never inspect DSI while its APB leaf is off.
	 */
	if (!ret && p->io.read(p, 0) != 0x01201210) ret = -ENODEV;
	if (!ret) ret = lya_dphy_update(&p->io, 4, 1, 0);
	if (!ret) ret = lya_dphy_update(&p->io, 0x94, 3, 0);
	if (!ret) ret = lya_boe_dphy_hold_reset(&p->io);
	p->resource_window = false;
	end = lya_dss_irq_gate_end(lya->dss_irq);
	return ret ? ret : end;
}

static int lya_panel_pctrl_initialize(struct lya_boot_display *lya)
{
	struct lya_panel *p = lya->panel;
	int ret, end;
	ret = lya_dss_irq_gate_begin(lya->dss_irq);
	if (ret) return ret;
	p->resource_window = true;
	ret = lya_dsi0_pctrl_initialize(lya->direct->ppll0, p);
	p->resource_window = false;
	end = lya_dss_irq_gate_end(lya->dss_irq);
	return ret ? ret : end;
}

static void __iomem *lya_panel_color_address(struct lya_panel *p, unsigned int off)
{
	if (off >= 0x71000 && off < 0x71c00 && (off & 0x3ff) <= 0x200 && p->color_gamma)
		return p->color_gamma + off - 0x71000;
	if (off >= 0x78000 && off < 0x78c00 && (off & 0x3ff) <= 0x200 && p->color_degamma)
		return p->color_degamma + off - 0x78000;
	if (off >= 0xa0000 && off < 0xa9988 && p->color_gmp)
		return p->color_gmp + off - 0xa0000;
	return NULL;
}

static unsigned int lya_panel_pipeline_read(void *ctx, unsigned int off)
{
	struct lya_panel *p = ctx;
	if ((off == 0x50534 || off == 0x50800 || off == 0x50a00) && p->native_channel_reset) return readl(p->lya->rdma + off - 0x50000);
	if ((off == 0x70c0 || off == 0x7840) && p->aif) return readl(p->aif + off - 0x7000);
	if (off >= 0xa000 && off < 0xab00 && p->native_mif) return readl(p->lya->direct->mif + off - 0xa000);
	if (off >= 0x50000 && off < 0x50144 && (p->native_dfc || p->native_rdma)) return readl(p->lya->rdma + off - 0x50000);
	if (off >= 0x60000 && off < 0x60400 && p->ovl) return readl(p->ovl + off - 0x60000);
	if (off >= 0x10000 && off < 0x11000 && p->native_mctl) return readl(p->lya->direct->mctl + off - 0x10000);
	if (off >= 0x6f000 && off < 0x6f500 && p->hiace) return readl(p->hiace + off - 0x6f000);
	if (off >= 0x70000 && off < 0x71000) return readl(p->dpp + off - 0x70000);
	if (off >= 0x6d000 && off < 0x6e000) return readl(p->dbuf + off - 0x6d000);
	if (off >= 0x7b0f0 && off < 0x7b210 && p->post_lut) return readl(p->post_lut + off - 0x7b000);
	if (lya_panel_color_address(p, off)) return readl(lya_panel_color_address(p, off));
	if ((off == 0x80000 || off == 0x80074) && p->native_rdma) return readl(p->lya->direct->smmu + off - 0x80000);
	if (off == 0x7d024) return readl(p->lya->refresh + 0x24);
	WARN_ON_ONCE(1);
	return ~0U;
}
static void lya_panel_pipeline_write(void *ctx, unsigned int off, unsigned int value)
{
	struct lya_panel *p = ctx;
	if ((off == 0x50800 || off == 0x50a00) && p->native_channel_reset) writel(value,p->lya->rdma + off - 0x50000);
	else if ((off == 0x70c0 || off == 0x7840) && p->aif) writel(value,p->aif + off - 0x7000);
	else if (off >= 0xa000 && off < 0xab00 && p->native_mif) writel(value,p->lya->direct->mif + off - 0xa000);
	else if (off >= 0x50000 && off < 0x50144 && (p->native_dfc || p->native_rdma)) writel(value, p->lya->rdma + off - 0x50000);
	else if (off >= 0x60000 && off < 0x60400 && p->ovl) writel(value, p->ovl + off - 0x60000);
	else if (off >= 0x10000 && off < 0x11000 && p->native_mctl) writel(value, p->lya->direct->mctl + off - 0x10000);
	else if (off >= 0x6f000 && off < 0x6f500 && p->hiace) writel(value, p->hiace + off - 0x6f000);
	else if (off >= 0x70000 && off < 0x71000) writel(value, p->dpp + off - 0x70000);
	else if (off >= 0x6d000 && off < 0x6e000) writel(value, p->dbuf + off - 0x6d000);
	else if (off >= 0x7b0f0 && off < 0x7b210 && p->post_lut) writel(value, p->post_lut + off - 0x7b000);
	else if (lya_panel_color_address(p, off)) writel(value, lya_panel_color_address(p, off));
	else WARN_ON_ONCE(1);
}
static int lya_panel_pipeline_ready(void *ctx)
{
	struct lya_panel *p = ctx;
	struct lya_boot_display *lya = p->lya;
	lockdep_assert_held(&lya->direct->commit_lock);
	if (!p->pipeline_window || READ_ONCE(lya->faulted) || !lya_ldi_clock_voltage(lya))
		return -EIO;
	if (p->pipeline_active) {
		/* The ordered update completed a frame and a fresh NoC drain under
		 * this same commit lock. A programming readback is not that proof. */
		if (lya->direct->completed_drains == p->pipeline_drain) return -EAGAIN;
	} else if (!p->resource_drained || (readl(lya->refresh + 0x24) & 1))
		return -EIO;
	return lya_dss_power_clocks_pin(lya->sysfb.dev.dev);
}
static bool lya_panel_lp_offset(unsigned int off)
{
	unsigned int i;
	for (i=0;i<ARRAY_SIZE(lya_boe_lp_policy);i++)
		if (lya_boe_lp_policy[i].offset==off) return true;
	return false;
}
static unsigned int lya_panel_lp_read(void *ctx, unsigned int off)
{
	struct lya_panel *p=ctx;
	if (off==0x7d024) return readl(p->lya->refresh+0x24);
	if (WARN_ON_ONCE(!lya_panel_lp_offset(off))) return ~0U;
	return readl(p->lp_base+off);
}
static void lya_panel_lp_write(void *ctx, unsigned int off, unsigned int value)
{
	struct lya_panel *p=ctx;
	if (!WARN_ON_ONCE(!lya_panel_lp_offset(off))) writel(value,p->lp_base+off);
}

static int lya_panel_hiace_wait_gamma(void *ctx)
{
 struct lya_panel *p=ctx;
 u32 value;
 return readl_poll_timeout(p->hiace+0x120,value,!(value&1),100,500000);
}

static int lya_panel_pipeline_initialize(struct lya_boot_display *lya)
{
	struct lya_panel *p = lya->panel;
	int ret, end;
	ret = lya_dss_irq_gate_begin(lya->dss_irq);
	if (ret) return ret;
	p->pipeline_window = true;
	p->pipeline_active = false;
	p->pipeline_drain = lya->direct->completed_drains;
	ret = 0;
	if (p->native_lp) {
		unsigned int bad=0;
		ret=lya_boe_lp_policy_initialize(&p->lp_io,&p->lp_state,&bad);
		if (ret) drm_err(&lya->sysfb.dev,"DSS LP policy init failed:%d at %#x\n",ret,bad);
		else pr_info("lya-dss: native DSS LP policy source writes checked\n");
	}
	if (!ret && p->native_post_scf) {
		unsigned int bad = 0;
		ret = lya_boe_post_scf_initialize(&p->pipeline_io, &p->post_scf_state, &bad);
		if (ret) drm_err(&lya->sysfb.dev, "post-scaler init failed:%d at %#x\n", ret, bad);
		else pr_info("lya-dss: native post-scaler filters and geometry programming checked\n");
	}
	if (!ret) ret = lya_boe_dpp_dbuf_initialize(&p->pipeline_io, &p->pipeline_state);
	if (!ret && p->native_post_color) {
		unsigned int bad = 0;
		ret = lya_boe_post_color_initialize(&p->pipeline_io, &p->post_color_state, &bad);
		if (ret) drm_err(&lya->sysfb.dev, "CSC/dither init failed:%d at %#x\n", ret, bad);
		else pr_info("lya-dss: native CSC/dither programming profile checked\n");
	}
	if (!ret && p->native_hiace) {
  unsigned int bad=0;
  ret=lya_boe_hiace_initialize(&p->hiace_io,&p->hiace_state,&bad);
  if(ret) drm_err(&lya->sysfb.dev,"HIACE init failed:%d at %#x\n",ret,bad);
  else pr_info("lya-dss: native HIACE/NR bypass, geometry and gamma readiness checked\n");
 }
	if (!ret && p->native_color_lut) {
		unsigned int bad = 0;
		ret = lya_boe_color_initialize(&p->pipeline_io, &p->color_state, &bad);
		if (ret) drm_err(&lya->sysfb.dev, "color LUT init failed:%d at %#x expected=%#x got=%#x\n", ret, bad, p->color_state.failed_expected, p->color_state.failed_read);
		else pr_info("lya-dss: native gamma/degamma/GMP/XCC programming checked selectors=%u/%u/%u\n", p->color_state.selector[0], p->color_state.selector[1], p->color_state.selector[2]);
	}
 if (!ret && p->native_mctl) {
  unsigned int bad=0;
  ret=lya_boe_mctl_initialize(&p->pipeline_io,&p->mctl_state,&bad);
  if(ret) drm_err(&lya->sysfb.dev,"MCTL route init failed:%d at %#x got=%#x\n",ret,bad,bad?p->pipeline_io.read(p,bad):0);
  else pr_info("lya-dss: native MCTL0 D2->OVL0 route checked sel=%#x oen=%#x top=%#x\n",readl(lya->direct->mctl+0x180),readl(lya->direct->mctl+0x178),readl(lya->direct->mctl+0x850));
 }
 if (!ret && p->native_aif) {
  unsigned int bad=0;
  ret=lya_boe_aif_initialize(&p->pipeline_io,&p->aif_state,&bad);
  if(ret) drm_err(&lya->sysfb.dev,"D2 AIF route init failed:%d at %#x\n",ret,bad);
  else pr_info("lya-dss: native D2 AIF AXI1 route programming checked\n");
 }
 if (!ret && p->native_mif) {
  unsigned int bad=0;
  ret=lya_boe_mif_initialize(&p->pipeline_io,&p->mif_state,&bad);
  if(ret) drm_err(&lya->sysfb.dev,"D2 MIF init failed:%d at %#x got=%#x\n",ret,bad,bad?p->pipeline_io.read(p,bad):0);
  else pr_info("lya-dss: native D2 MIF physical-address controls and enable bits checked\n");
 }
 if (!ret && p->native_ovl) {
  unsigned int bad=0;
  ret=lya_boe_ovl_initialize(&p->pipeline_io,&p->ovl_state,&bad);
  if(ret) drm_err(&lya->sysfb.dev,"OVL0 init failed:%d at %#x got=%#x\n",ret,bad,bad?p->pipeline_io.read(p,bad):0);
  else pr_info("lya-dss: native OVL0 reset, opaque primary and unused layers checked\n");
 }
 if (!ret && p->native_rdma) {
  struct drm_gem_object *obj=p->park_fb?drm_gem_fb_get_obj(p->park_fb,0):NULL;
  struct lya_rdma_buffer park={0};
  unsigned int bad=0;
  if(!obj) ret=-EINVAL;
  else {
   park=(struct lya_rdma_buffer){to_drm_gem_dma_obj(obj)->dma_addr,obj->size,p->park_fb->pitches[0],0x30};
   if(park.address!=lya->frame) ret=-EIO;
   else if(p->native_channel_reset) ret=lya_boe_channel_initialize(&p->pipeline_io,&p->channel_state,&p->rdma_state,&p->dfc_state,&park,&bad);
   else ret=lya_boe_rdma_initialize(&p->pipeline_io,&p->rdma_state,&park,&bad);
  }
  if(ret) drm_err(&lya->sysfb.dev,"D2 RDMA init failed:%d at %#x got=%#x\n",ret,bad,bad?p->pipeline_io.read(p,bad):0);
  else pr_info("lya-dss: native D2 RDMA linear RGB geometry and pinned park checked\n");
 }
 if (!ret && p->native_dfc && !p->native_channel_reset) {
  unsigned int bad=0;
  ret=lya_boe_dfc_initialize(&p->pipeline_io,&p->dfc_state,&bad);
  if(ret) drm_err(&lya->sysfb.dev,"D2 DFC init failed:%d at %#x got=%#x\n",ret,bad,bad?p->pipeline_io.read(p,bad):0);
  else pr_info("lya-dss: native D2 DFC geometry, clipping and bit expansion checked\n");
 }
	if (!ret && (p->native_post_color || p->native_post_scf || p->native_color_lut || p->native_hiace || p->native_mctl || p->native_ovl || p->native_dfc || p->native_rdma || p->native_mif || p->native_aif)) lya->direct->pipeline_flush = true;
	p->pipeline_window = false;
	end = lya_dss_irq_gate_end(lya->dss_irq);
	if (!ret && !end) pr_info("lya-dss: native DPP/DBUF programming profile checked\n");
	return ret ? ret : end;
}

static int lya_panel_disable_locked(struct lya_boot_display *lya);
static int lya_panel_check_active(struct lya_boot_display *lya);

static int lya_panel_resume_locked(struct lya_boot_display *lya)
{
	struct lya_panel *p = lya->panel;
	int ret;

	if (!p)
		return LYA_BOE_FHD_SCANOUT ? -ENODEV : 0;
	if (LYA_BOE_FHD_SCANOUT && !lya->direct->fhd_active && !p->sleeping) {
		/* Adopt the bootloader's native scanout using the full-size park
		 * before reconstructing any source geometry or using a smaller BO. */
		ret = lya_panel_disable_locked(lya);
		if (ret)
			return ret;
	}
	if (!p->sleeping)
		return 0;
	if (READ_ONCE(lya->faulted))
		return -EIO;
	ret = p->native_power ? lya_dss_power_pin(lya->sysfb.dev.dev) : 0;
	if (ret) return ret;
#ifdef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	ret = lya_ldi_clock_acquire(lya);
#endif
	if (!ret && p->native_resources)
		ret = lya_panel_resources_wake(lya);
	if (!ret && p->native_pipeline)
		ret = lya_panel_pipeline_initialize(lya);
	if (!ret && p->native_ldi) {
		ret = lya_boe_ldi_initialize(&p->dsc_io);
		if (!ret) {
			p->ldi_pending_active = true;
			pr_info("lya-dss: native BOE LDI timing, TE and pixel division staged and checked\n");
		}
	}
	if (!ret && p->native_dsc) {
		ret = lya_dsc_init(&p->dsc_io);
		if (!ret)
			pr_info("lya-dss: native BOE DSC profile initialized and checked\n");
	}
	if (!ret)
		ret = lya_panel_power_on(p->power);
	if (!ret && p->native_dsi_host) {
		ret = lya_boe_dsi_host_configure(&p->io, 500, 0);
		if (!ret)
			pr_info("lya-dss: native BOE DSI packet, timing and timeout fields initialized and checked\n");
	}
	if (!ret && p->native_dphy) {
		ret = lya_boe_dphy_resume(&p->io, &p->ulps, 500);
		if (!ret)
			pr_info("lya-dss: native BOE DPHY reset, PLL/lane programming and packet restart checked\n");
	} else if (!ret && p->use_ulps)
		ret = lya_dsi_ulps_exit(&p->io, &p->ulps);
	if (!ret && p->native_pctrl)
		ret = lya_panel_pctrl_initialize(lya);
	if (!ret)
		ret = lya_dsi_sequence(&p->io, lya_boe_on, sizeof(lya_boe_on));
	if (!ret)
		ret = lya_panel_brightness_apply(&p->io, &p->brightness, p->brightness.target, false);
	if (ret)
		return ret;
	writel(p->native_ldi ? ((readl(lya->refresh + 0x24) & ~1U) | (p->ldi_ctrl & 1)) :
		p->ldi_ctrl, lya->refresh + 0x24);
	if ((readl(lya->refresh + 0x24) & 1) != (p->ldi_ctrl & 1))
		return -EIO;
	p->sleeping = false;
	p->resource_drained = false;
	if (LYA_BOE_FHD_SCANOUT) {
		if (!p->pipeline_state.staged || !lya->direct->pipeline_flush ||
		    !p->park_fb || lya->frame != lya->direct->last_frame.dma_address)
			return -EIO;
		ret = lya_diag_prepare_fb(&lya->plane, &p->park);
		if (ret)
			return ret;
		lya->direct->qualify_fhd = true;
		ret = lya_kms_direct_update_locked(lya, &p->park, false, NULL, NULL);
		lya->direct->qualify_fhd = false;
		lya_diag_cleanup_fb(&lya->plane, &p->park);
		if (!ret)
			ret = lya_panel_check_active(lya);
		if (ret)
			return ret;
		lya->direct->fhd_active = true;
		pr_info("lya-dss: 1080x2340 input to 1440x3120 panel checked on pinned park\n");
	}
	pr_info("lya-dss: BOE panel resumed; scanout remains parked (ulps=%u phy=%#x)\n",
		p->use_ulps, p->io.read(p, 0xb0));
	return 0;
}

static int lya_panel_check_active(struct lya_boot_display *lya)
{
	struct lya_panel *p = lya->panel;
	unsigned int bad = 0;
	int ret;

	if (!p) return 0;
	if (p->native_pipeline && p->pipeline_state.staged) {
		int end;
		ret = lya_dss_irq_gate_begin(lya->dss_irq);
		if (ret) return ret;
		p->pipeline_window = true;
		p->pipeline_active = true;
		ret = p->native_lp ? lya_boe_lp_policy_check(&p->lp_io,&p->lp_state,&bad) : 0;
		if (!ret) ret = lya_boe_dpp_dbuf_check_active(&p->pipeline_io, &p->pipeline_state, &bad);
		if (!ret && p->native_post_scf)
			ret = lya_boe_post_scf_check_active(&p->pipeline_io, &p->post_scf_state, &bad);
		if (!ret && p->native_post_color)
			ret = lya_boe_post_color_check_active(&p->pipeline_io, &p->post_color_state, &bad);
  if (!ret && p->native_channel_reset)
   ret=lya_boe_channel_check_active(&p->pipeline_io,&p->channel_state,&bad);
  if (!ret && p->native_aif)
   ret=lya_boe_aif_check_active(&p->pipeline_io,&p->aif_state,&bad);
  if (!ret && p->native_mif)
   ret=lya_boe_mif_check_active(&p->pipeline_io,&p->mif_state,&bad);
  if (!ret && p->native_rdma) {
   const struct lya_direct_frame *last=&lya->direct->last_frame;
   struct lya_rdma_buffer frame={last->dma_address,last->size,last->pitch,0};
   unsigned int dfc;
   ret=lya_dss_format_registers(last->fourcc,0,0,&frame.ctrl,&dfc);
   if(!ret && last->dma_address!=lya->frame) ret=-EIO;
   if(!ret) ret=lya_boe_rdma_check_active(&p->pipeline_io,&p->rdma_state,&frame,&bad);
  }
		if (!ret && p->native_dfc)
			ret = lya_boe_dfc_check_active(&p->pipeline_io, &p->dfc_state, &bad);
		if (!ret && p->native_ovl)
			ret = lya_boe_ovl_check_active(&p->pipeline_io, &p->ovl_state, &bad);
		if (!ret && p->native_mctl)
			ret = lya_boe_mctl_check_active(&p->pipeline_io, &p->mctl_state, &bad);
		if (!ret && p->native_hiace)
			ret = lya_boe_hiace_check_active(&p->hiace_io, &p->hiace_state, &bad);
		if (!ret && p->native_color_lut)
			ret = lya_boe_color_check_active(&p->pipeline_io, &p->color_state, &bad);
		p->pipeline_window = false;
		p->pipeline_active = false;
		end = lya_dss_irq_gate_end(lya->dss_irq);
		if (ret || end) {
			if (p->color_state.pipeline.faulted) drm_err(&lya->sysfb.dev, "color LUT active expected=%#x got=%#x\n", p->color_state.failed_expected, p->color_state.failed_read);
			drm_err(&lya->sysfb.dev, "DSS pipeline active profile failed:%d at %#x\n", ret ? ret : end, bad);
			return ret ? ret : end;
		}
		lya->direct->pipeline_flush = false;
		if (p->native_channel_reset) pr_info("lya-dss: D2 reset/rebuild checked after frame/drain reset_ctl=%#x reset_buf=%#x preserved_buf=%#x\n",p->channel_state.reset_ctrl,p->channel_state.reset_buffer,p->channel_state.buffer_ctrl);
		if (p->native_aif) pr_info("lya-dss: native D2 AIF route checked after completed frame/drain\n");
		if (p->native_mif) pr_info("lya-dss: native D2 MIF checked after completed frame/drain\n");
		if (p->native_rdma) pr_info("lya-dss: native D2 RDMA checked against submitted frame after completed frame/drain\n");
		if (p->native_dfc) pr_info("lya-dss: native D2 DFC checked after completed frame/drain\n");
		if (p->native_ovl) pr_info("lya-dss: native OVL0 opaque primary checked after completed frame/drain\n");
		if (p->native_mctl) pr_info("lya-dss: native MCTL0 D2->OVL0 route checked after completed frame/drain\n");
		if (p->native_hiace) pr_info("lya-dss: native HIACE/NR bypass profile checked after completed frame/drain\n");
		if (p->native_color_lut) pr_info("lya-dss: native gamma/degamma/GMP/XCC checked after completed frame/drain\n");
		if (p->native_post_scf) pr_info("lya-dss: native post-scaler filters and geometry checked after completed frame/drain\n");
		if (p->native_post_color) pr_info("lya-dss: native CSC/dither active profile checked after completed frame/drain\n");
		if (p->native_lp) pr_info("lya-dss: native DSS LP policy readback checked after completed frame/drain\n");
		pr_info("lya-dss: native DPP/DBUF active profile checked after completed frame/drain\n");
	}
	if (!p->ldi_pending_active) return 0;
	ret = lya_boe_ldi_check(&p->dsc_io, &bad);
	if (ret) {
		drm_err(&lya->sysfb.dev, "native BOE LDI active profile differs at %#x: value=%#x\n",
			bad, p->dsc_io.read(p, bad));
		return ret;
	}
	p->ldi_pending_active = false;
	pr_info("lya-dss: native BOE LDI active profile checked after completed frame\n");
	return 0;
}

static int lya_panel_disable_locked(struct lya_boot_display *lya)
{
	struct lya_panel *p = lya->panel;
	unsigned long flags;
	int ret = 0;

	if (!p)
		return 0;
	lockdep_assert_held(&lya->direct->commit_lock);
	if (p->sleeping)
		goto out;
	if (!lya_kms_direct_live_locked(lya)) {
		ret = -EIO;
		goto out;
	}
	if (p->hbm_exit) {
		ret = lya_ldi_clock_acquire(lya);
		if (!ret)
			ret = lya_panel_end_hbm(p);
		if (ret)
			goto out;
	}
	ret = lya_panel_allocate_park(lya);
	if (ret)
		goto out;
	/* Never leave RDMA configured with a released UI buffer. Programming
	 * black performs the ordinary ordered frame + NoC drain and retires
	 * its completed predecessors. Park itself remains pinned on every error.
	 */
	ret = lya_diag_prepare_fb(&lya->plane, &p->park);
	if (ret)
		goto out;
	ret = lya_kms_direct_update_locked(lya, &p->park, false, NULL, NULL);
	lya_diag_cleanup_fb(&lya->plane, &p->park);
	if (ret)
		goto out;
	ret = lya_dss_irq_gate_begin(lya->dss_irq);
	if (ret)
		goto out;
	spin_lock_irqsave(&lya->ldi_window_lock, flags);
	p->ldi_ctrl = readl(lya->refresh + 0x24);
	writel(p->ldi_ctrl & ~1U, lya->refresh + 0x24);
	ret = (readl(lya->refresh + 0x24) & 1) ? -EIO : 0;
	spin_unlock_irqrestore(&lya->ldi_window_lock, flags);
	if (!ret)
		ret = lya_panel_power_sleep_begin(p->power);
	if (!ret)
		ret = lya_dsi_sequence(&p->io, lya_boe_off, sizeof(lya_boe_off));
	if (!ret && p->use_ulps)
		ret = lya_dsi_ulps_enter(&p->io, &p->ulps);
	if (!ret && p->native_dsc) {
		ret = lya_dsc_reset(&p->dsc_io);
		if (!ret)
			pr_info("lya-dss: native BOE DSC compression fields cleared\n");
	}
	if (!ret && p->native_dphy) {
		ret = lya_boe_dphy_sleep(&p->io, &p->ulps);
		if (!ret)
			pr_info("lya-dss: native BOE DPHY held reset with packet engine off\n");
	}
	if (!ret && p->native_dsi_host) {
		ret = lya_boe_dsi_host_configure(&p->io, 500, 1);
		if (!ret)
			pr_info("lya-dss: native BOE DSI packet, timing and timeout fields cleared\n");
	}
	if (!ret) p->sleep_phy = p->io.read(p, 0xb0);
	if (!ret)
		ret = lya_panel_power_off(p->power);
	if (!ret && p->native_resources) {
		p->resource_drained = true;
		p->resource_window = true;
		ret = lya_dsi0_resources_sleep(lya->direct->ppll0, p,
			lya_panel_resource_ready, lya_panel_resource_quiet);
		p->resource_window = false;
	}
	/* The NoC bus remains active. IRQ owner can safely clear/rearm, even
	 * when a panel command failed. Failures never release park's fence. */
	{
		int end = lya_dss_irq_gate_end(lya->dss_irq);
		if (!ret)
			ret = end;
	}
	if (!ret) {
		p->sleeping = true;
		p->brightness.applied = 0;
		pr_info("lya-dss: BOE panel asleep; immutable black scanout pinned (ulps=%u phy=%#x)\n",
			p->ulps.active, p->sleep_phy);
	}
out:
	if (ret) {
		WRITE_ONCE(lya->faulted, true);
		drm_err(&lya->sysfb.dev, "panel disable failed: %d; buffers retained\n", ret);
	}
	return ret;
}

static int lya_panel_disable(struct lya_boot_display *lya)
{
	int ret;

	if (!lya->panel)
		return 0;
	mutex_lock(&lya->direct->commit_lock);
	ret = lya_panel_disable_locked(lya);
	mutex_unlock(&lya->direct->commit_lock);
	return ret;
}

static int lya_panel_prepare(struct platform_device *pdev, struct lya_boot_display *lya)
{
	struct lya_panel *p;
	if (!of_property_read_bool(pdev->dev.of_node, "huawei,experimental-boe-sleep"))
		return 0;
#ifndef CONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG
	return -EINVAL;
#else
	if (!lya->direct || !lya->direct->bus_drain || !lya->diag_hold)
		return -EINVAL;
	if (of_find_property(pdev->dev.of_node, "huawei,dss-power", NULL)) {
		int ret = lya_dss_power_pin(&pdev->dev);
		if (ret) return ret;
	}
	p = devm_kzalloc(&pdev->dev, sizeof(*p), GFP_KERNEL);
	if (!p)
		return -ENOMEM;
	p->lya = lya;
	p->native_power = of_find_property(pdev->dev.of_node, "huawei,dss-power", NULL) != NULL;
	p->dsi = devm_ioremap(&pdev->dev, 0xe8601000, 0x1000);
	if (!p->dsi)
		return -ENOMEM;
	p->io = (struct lya_dsi_io) {
		.ctx = p, .read = lya_panel_read, .write = lya_panel_write,
		.delay_us = lya_panel_delay,
	};
	p->use_ulps = of_property_read_bool(pdev->dev.of_node, "huawei,experimental-boe-ulps");
	p->power = lya_panel_power_get(&pdev->dev);
	if (IS_ERR(p->power))
		return PTR_ERR(p->power);
	if (p->power && !p->use_ulps)
		return -EINVAL;
	p->native_dsc = of_property_read_bool(pdev->dev.of_node, "huawei,native-boe-dsc");
	if (p->native_dsc) {
		unsigned int i;
		int ret;

		if (!p->power || !p->use_ulps)
			return -EINVAL;
		p->itf = lya->refresh;
		p->dsc_io = (struct lya_dsc_io) {
			.ctx = p, .read = lya_panel_dsc_read, .write = lya_panel_dsc_write,
		};
		ret = lya_dsc_check(&p->dsc_io);
		if (ret) {
			for (i = 0; i < ARRAY_SIZE(lya_boe_dsc_fields); i++) {
				const struct lya_dsc_field *f = &lya_boe_dsc_fields[i];

				dev_err(&pdev->dev, "DSC profile offset=%#x actual=%#x expected=%#x mask=%#x\n",
					f->offset, p->dsc_io.read(p, 0xc00 + f->offset),
					f->value, f->mask);
			}
			return dev_err_probe(&pdev->dev, ret, "BOE DSC adoption differs\n");
		}
		dev_info(&pdev->dev, "BOE DSC 1440x3120 dual 720x30 RGB8/8bpp profile adopted\n");
	}
	p->native_dphy = of_property_read_bool(pdev->dev.of_node, "huawei,native-boe-dphy");
	if (p->native_dphy) {
		int ret;

		if (!p->native_dsc)
			return -EINVAL;
		ret = lya_boe_dphy_adopt(&p->io, 500);
		if (ret)
			return dev_err_probe(&pdev->dev, ret,
				"BOE DPHY 500MHz host profile differs: clk=%#x if=%#x clk_time=%#x data_time=%#x rd=%#x mode=%#x rst=%#x\n",
				p->io.read(p, 8), p->io.read(p, 0xa4), p->io.read(p, 0x98),
				p->io.read(p, 0x9c), p->io.read(p, 0xf4), p->io.read(p, 0xfc), p->io.read(p, 0xa0));
		dev_info(&pdev->dev, "BOE DPHY 500MHz host timing profile adopted\n");
	}
	p->native_dsi_host = of_property_read_bool(pdev->dev.of_node, "huawei,native-boe-dsi-host");
	if (p->native_dsi_host) {
		struct lya_boe_dsi_host_profile profile;
		unsigned int bad = 0;
		int ret;

		if (!p->native_dphy)
			return -EINVAL;
		ret = lya_boe_dsi_host_calculate(500, &profile);
		if (!ret)
			ret = lya_boe_dsi_host_check(&p->io, &profile, &bad);
		if (ret)
			return dev_err_probe(&pdev->dev, ret,
				"BOE DSI host profile differs at %#x: value=%#x\n",
				bad, p->io.read(p, bad));
		dev_info(&pdev->dev, "BOE DSI packet/timing/timeout profile adopted\n");
	}
	p->native_ldi = of_property_read_bool(pdev->dev.of_node, "huawei,native-boe-ldi");
	if (p->native_ldi) {
		unsigned int bad = 0;
		int ret;

		if (!p->native_dsi_host)
			return -EINVAL;
		ret = lya_boe_ldi_check(&p->dsc_io, &bad);
		if (ret)
			return dev_err_probe(&pdev->dev, ret,
				"BOE LDI profile differs at %#x: value=%#x\n",
				bad, p->dsc_io.read(p, bad));
		dev_info(&pdev->dev, "BOE LDI timing/TE/pixel division profile adopted\n");
	}
	if (of_property_read_bool(pdev->dev.of_node, "huawei,pin-vivobus-dvfs")) {
		int ret = lya_vivobus_dvfs_pin(lya->direct->ldi_voltage);
		if (ret) return ret;
	}
	p->native_resources = of_property_read_bool(pdev->dev.of_node, "huawei,native-dsi0-resources");
	if (p->native_resources && (!p->native_power || !p->native_dsi_host)) return -EINVAL;
	p->native_pctrl = of_property_read_bool(pdev->dev.of_node, "huawei,native-dsi0-pctrl");
	if (p->native_pctrl && !p->native_resources) return -EINVAL;
	p->native_pipeline = of_property_read_bool(pdev->dev.of_node, "huawei,native-dpp-dbuf");
	if (p->native_pipeline) {
		if (!p->native_power || !p->native_resources || !p->native_ldi) return -EINVAL;
		p->dpp = devm_ioremap(&pdev->dev, 0xe8670000, 0x1000);
		p->dbuf = devm_ioremap(&pdev->dev, 0xe866d000, 0x1000);
		if (!p->dpp || !p->dbuf) return -ENOMEM;
		p->pipeline_io = (struct lya_pipeline_io){p, lya_panel_pipeline_read,
			lya_panel_pipeline_write, lya_panel_pipeline_ready};
	}
 p->native_mctl = of_property_read_bool(pdev->dev.of_node, "huawei,native-mctl-route");
 if(p->native_mctl && !p->native_pipeline) return -EINVAL;
 p->native_channel_reset=of_property_read_bool(pdev->dev.of_node,"huawei,native-channel-reset");
 p->native_aif = of_property_read_bool(pdev->dev.of_node,"huawei,native-aif");
 if(p->native_aif) {
  if(!of_property_read_bool(pdev->dev.of_node,"huawei,native-mif")) return -EINVAL;
  p->aif=devm_ioremap(&pdev->dev,0xe8607000,0x1000);
  if(!p->aif) return -ENOMEM;
 }
 p->native_mif = of_property_read_bool(pdev->dev.of_node,"huawei,native-mif");
 p->native_rdma = of_property_read_bool(pdev->dev.of_node,"huawei,native-rdma");
 p->native_dfc = of_property_read_bool(pdev->dev.of_node,"huawei,native-dfc");
 if(p->native_mif && (!p->native_rdma || !lya->direct->mif)) return -EINVAL;
 if(p->native_rdma && !p->native_dfc) return -EINVAL;
 if(p->native_channel_reset && (!p->native_rdma || !p->native_mif || !p->native_aif)) return -EINVAL;
 if(p->native_dfc && !p->native_mctl) return -EINVAL;
 p->native_ovl = of_property_read_bool(pdev->dev.of_node,"huawei,native-ovl");
 if(p->native_ovl) {
  if(!p->native_mctl) return -EINVAL;
  p->ovl=devm_ioremap(&pdev->dev,0xe8660000,0x1000);
  if(!p->ovl) return -ENOMEM;
 }
 p->native_hiace = of_property_read_bool(pdev->dev.of_node, "huawei,native-hiace");
 if(p->native_hiace) {
  if(!p->native_pipeline) return -EINVAL;
  p->hiace=devm_ioremap(&pdev->dev,0xe866f000,0x1000);
  if(!p->hiace) return -ENOMEM;
  p->hiace_io=(struct lya_hiace_io){p->pipeline_io,lya_panel_hiace_wait_gamma};
 }
	p->native_color_lut = of_property_read_bool(pdev->dev.of_node, "huawei,native-color-lut");
	if (p->native_color_lut) {
		if (!p->native_pipeline) return -EINVAL;
		p->color_gamma = devm_ioremap(&pdev->dev, 0xe8671000, 0x1000);
		p->color_degamma = devm_ioremap(&pdev->dev, 0xe8678000, 0x1000);
		p->color_gmp = devm_ioremap(&pdev->dev, 0xe86a0000, 0xa000);
		if (!p->color_gamma || !p->color_degamma || !p->color_gmp) return -ENOMEM;
	}
	p->native_post_scf = of_property_read_bool(pdev->dev.of_node, "huawei,native-post-scf");
	if (p->native_post_scf) {
		if (!p->native_pipeline) return -EINVAL;
		p->post_lut = devm_ioremap(&pdev->dev, 0xe867b000, 0x1000);
		if (!p->post_lut) return -ENOMEM;
	}
	p->native_post_color = of_property_read_bool(pdev->dev.of_node, "huawei,native-post-color");
	if (p->native_post_color && !p->native_pipeline) return -EINVAL;
	p->native_lp=of_property_read_bool(pdev->dev.of_node,"huawei,native-dss-lp-policy");
	if (p->native_lp) {
		if (!p->native_pipeline) return -EINVAL;
		p->lp_base=devm_ioremap(&pdev->dev,0xe8600000,0xc0000);
		if (!p->lp_base) return -ENOMEM;
		p->lp_io=(struct lya_pipeline_io){p,lya_panel_lp_read,lya_panel_lp_write,lya_panel_pipeline_ready};
	}
	lya->panel = p;
	lya->direct->resume_panel = lya_panel_resume_locked;
	lya->direct->check_panel_active = lya_panel_check_active;
	return lya_backlight_register(pdev, lya);
#endif
}
