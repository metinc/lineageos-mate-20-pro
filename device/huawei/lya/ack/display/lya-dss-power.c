// SPDX-License-Identifier: GPL-2.0-only
#include <linux/arm-smccc.h>
#include <linux/capability.h>
#include <linux/clk.h>
#include <linux/clk-provider.h>
#include <linux/delay.h>
#include <linux/hwspinlock.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_platform.h>
#include <linux/platform_device.h>
#include <linux/soc/hisilicon/lya-usb-gates.h>
#include <linux/soc/hisilicon/lya-usb-voltage.h>
#include <linux/lya-vivobus-dvfs.h>
#ifdef LYA_HISP200_BOOT_TRIAL
#include <linux/firmware.h>
#include <linux/fs.h>
#include <linux/jiffies.h>
#include <linux/unaligned.h>
#include <linux/vmalloc.h>
#ifdef LYA_HISP200_VIDEO
#include <linux/kthread.h>
#include <linux/sched/task.h>
#include <media/v4l2-device.h>
#include <media/v4l2-ioctl.h>
#include <media/videobuf2-v4l2.h>
#include <media/videobuf2-vmalloc.h>
#endif
#include "lya-hisp200-memory.h"
#endif
#ifdef LYA_IMX600_SENSOR_TRIAL
#include <linux/gpio/consumer.h>
#include <linux/pinctrl/consumer.h>
#include <linux/regulator/consumer.h>
#endif
#include "lya-dss-power.h"
#include "lya-dss-power-chain.h"
struct lya_dss_power {
	struct device *dev;
	void __iomem *sctrl,*media;
	struct hwspinlock *lock;
	struct clk *ppll0, *ppll2, *sysbus;
	struct lya_dss_clocks *clocks;
	bool native_clocks;
	struct lya_usb_voltage *ipc;
	struct mutex mutex;
#ifdef LYA_HISP200_VIDEO
	struct mutex camera_stream;
#endif
	struct lya_dss_chain_state state;
	bool parents_held;
#ifdef LYA_HISP200_CLOCK_AUDIT
	void __iomem *pericrg;
#endif
#ifdef LYA_HISP200_CLOCK_TRIAL
	void __iomem *pmctrl;
	bool isp_clock_faulted;
#endif
#ifdef LYA_HISP200_BOOT_TRIAL
	void __iomem *isp_core, *isp_noc;
	struct lya_hisp200_memory *isp_retained_memory;
	void *isp_boot_log;
	bool isp_boot_log_valid;
	void *isp_preview;
	size_t isp_preview_bytes;
#endif
};
static struct lya_dss_power *lya_power_owner;
static int power_ready(void *ctx)
{
	return smp_load_acquire(&lya_power_owner)==ctx ? 0 : -EAGAIN;
}
static int lock(void *ctx) { return hwspin_lock_timeout(((struct lya_dss_power *)ctx)->lock,20); }
static void unlock(void *ctx) { hwspin_unlock(((struct lya_dss_power *)ctx)->lock); }
static unsigned int rs(void *ctx,unsigned int off) { return readl(((struct lya_dss_power *)ctx)->sctrl+off); }
static void ws(void *ctx,unsigned int off,unsigned int val) { writel(val,((struct lya_dss_power *)ctx)->sctrl+off); }
static unsigned int rm(void *ctx,unsigned int off) { return readl(((struct lya_dss_power *)ctx)->media+off); }
static void wm(void *ctx,unsigned int off,unsigned int val) { writel(val,((struct lya_dss_power *)ctx)->media+off); }
static void delay(void *ctx) { udelay(1); }
static int smc(void *ctx,unsigned int domain)
{
	struct arm_smccc_res result;
	if(domain!=0 && domain!=2) return -EINVAL;
	arm_smccc_smc(0xc500fff0,domain,1,0,0,0,0,0,&result);
	dev_info(((struct lya_dss_power *)ctx)->dev, "ATF power enable domain=%u result=%#lx\n", domain, result.a0);
	return result.a0 ? -EIO : 0;
}
static int parents_pin(void *ctx)
{
	struct lya_dss_power *p=ctx;
	int ret=clk_prepare_enable(p->ppll0);
	if(ret) return ret;
	/* Retain the CCF lease if IPC completion is uncertain. */
	ret=lya_vivobus_dvfs_pin(p->ipc);
	if(!ret) p->parents_held=true;
	return ret;
}
static int parents_health(void *ctx)
{
	struct lya_dss_power *p=ctx;
	unsigned long rate;
	if (!p->parents_held || lya_usb_clocks_health(p->ppll0)) return -EIO;
	rate = clk_get_rate(p->ppll0);
	return rate >= 1659000000 && rate <= 1661000000 ? 0 : -ERANGE;
}
#include "lya-dss-clocks.inc"
int lya_dss_power_pin(struct device *consumer)
{
	struct lya_dss_power *p=smp_load_acquire(&lya_power_owner);
	struct device_node *np;
	int ret;
	if(!p) return -EPROBE_DEFER;
	np=of_parse_phandle(consumer->of_node,"huawei,dss-power",0);
	if(!np) return -EINVAL;
	ret=np==p->dev->of_node ? 0 : -EINVAL;
	of_node_put(np);
	if(ret) return ret;
	if(!device_link_add(consumer,p->dev,DL_FLAG_AUTOREMOVE_CONSUMER)) return -ENOMEM;
	{
		const struct lya_dss_chain_io io={
			.power={p,power_ready,lock,unlock,rs,ws,rm},
			.parents_pin=parents_pin,.parents_health=parents_health,
			.smc_enable=smc,.write_media=wm,.delay_us=delay,
		};
		mutex_lock(&p->mutex);
		ret=lya_dss_chain_pin(&io,&p->state);
		if (!ret && p->native_clocks) ret=dm_pin(p);
		dev_info(p->dev,"DSS power pin ret=%d held=%#x attempted=%#x parents=%u faulted=%u votes=%#x\n",
			 ret,p->state.held,p->state.attempted,p->state.parents,p->state.faulted,rs(p,0x438));
		mutex_unlock(&p->mutex);
	}
	return ret;
}
EXPORT_SYMBOL_GPL(lya_dss_power_pin);
int lya_dss_power_clocks_pin(struct device *consumer)
{
	struct lya_dss_power *p=smp_load_acquire(&lya_power_owner);
	if (!p) return -EPROBE_DEFER;
	if (!p->native_clocks) return -ENODEV;
	return lya_dss_power_pin(consumer);
}
EXPORT_SYMBOL_GPL(lya_dss_power_clocks_pin);

#ifdef LYA_HISP200_CLOCK_AUDIT
/* Sample the ISP fields under the same MEDIA1 lease and lock as the display. */
static ssize_t hisp200_clocks_show(struct device *dev, struct device_attribute *attr, char *buf)
{
	static const u16 media_offsets[] = {
		0x008, 0x00c, 0x018, 0x01c, 0x038, 0x044,
		0x060, 0x06c, 0x070, 0x074, 0x078, 0x084, 0x088, 0x164,
	};
	struct lya_dss_power *p = dev_get_drvdata(dev);
	u32 power, votes, crg_pll_status, media_pll_status, tcxo_latch, tcxo_status;
	u32 media[ARRAY_SIZE(media_offsets)];
	ssize_t len;
	int ret;
	unsigned int i;

	mutex_lock(&p->mutex);
	if (!p->state.dss.held || !p->parents_held || p->state.faulted) {
		ret = -EAGAIN;
		goto unlock;
	}
	ret = hwspin_lock_timeout(p->lock, 20);
	if (ret)
		goto unlock;
	power = readl(p->pericrg + 0x158);
	votes = readl(p->sctrl + 0x438);
	/* MEDIA1 and VIVOBUS must both be leased before touching MEDIA1 MMIO. */
	if (!(power & BIT(5)) || (votes & (BIT(0) | BIT(2))) != (BIT(0) | BIT(2))) {
		ret = -EAGAIN;
		goto release;
	}
	crg_pll_status = readl(p->pericrg + 0x41c);
	tcxo_latch = readl(p->pericrg + 0x048);
	tcxo_status = readl(p->pericrg + 0x04c);
	media_pll_status = readl(p->sctrl + 0x1bc);
	for (i = 0; i < ARRAY_SIZE(media_offsets); i++)
		media[i] = readl(p->media + media_offsets[i]);
release:
	hwspin_unlock(p->lock);
unlock:
	mutex_unlock(&p->mutex);
	if (ret)
		return ret;

	len = sysfs_emit(buf, "power=%08x votes=%08x pericrg_41c=%08x sctrl_1bc=%08x\n",
			 power, votes, crg_pll_status, media_pll_status);
	len += sysfs_emit_at(buf, len, "pericrg_048=%08x pericrg_04c=%08x\n",
			     tcxo_latch, tcxo_status);
	for (i = 0; i < ARRAY_SIZE(media_offsets); i++)
		len += sysfs_emit_at(buf, len, "media1_%03x=%08x\n", media_offsets[i], media[i]);
	return len;
}
static DEVICE_ATTR_RO(hisp200_clocks);
#endif

#ifdef LYA_HISP200_CLOCK_TRIAL
enum hisp200_clock_profile {
	HISP200_CLOCK_INHERITED,
	HISP200_CLOCK_STOCK_IDLE,
	HISP200_CLOCK_WIDE,
};

/* MEDIA1 high-word divider fields. The wide profile uses the functional
 * dividers measured during stock Wide preview and the existing CPU /4.
 */
static const struct {
	u16 offset, mask, value[3];
} hisp200_dividers[] = {
	{ 0x070, 0x003f, { 0x000f, 0x0003, 0x0003 } }, /* CPU */
	{ 0x06c, 0x003f, { 0x000f, 0x0009, 0x0005 } }, /* FUNC /6 for Wide */
	{ 0x088, 0xfff0, { 0x3cf0, 0x2490, 0x1c60 } }, /* FUNC2 /7, FUNC3 /8 */
	{ 0x074, 0xfc00, { 0x3c00, 0x2400, 0x2000 } }, /* FUNC4 /9 */
};

#define HISP200_MEDIA1_POWER BIT(5)
#define HISP200_TOP_POWER BIT(0)
#define HISP200_ISP_POWER (HISP200_TOP_POWER | GENMASK(25, 22))
#define HISP200_CPU_AND_GATE BIT(5)
#define HISP200_CPU_LEAF_GATE BIT(12)
#define HISP200_ISP_AND_GATES (BIT(0) | BIT(1) | BIT(2) | HISP200_CPU_AND_GATE | BIT(6))
/* ATF also toggles the FDAI, JPEG and FD functional AND gates. */
#define HISP200_CAMERA_AND_GATES (HISP200_ISP_AND_GATES | BIT(10) | BIT(12) | BIT(13))
#define HISP200_ISP_LEAF_GATES (BIT(5) | HISP200_CPU_LEAF_GATE | BIT(13) | BIT(21) | BIT(22))
#define HISP200_ISP_AUX_GATES (BIT(9) | BIT(11))
#define HISP200_MEDIA_TCXO BIT(6)
#define HISP200_AUTODOWN_GATE BIT(4)
#define HISP200_AUTODOWN_BYPASS BIT(0)
#define HISP200_ATF_REGULATOR 0xc500fff0
#define HISP200_ATF_TOP_ON 0xc500ab30
#define HISP200_ATF_TOP_OFF 0xc500ab31
#define HISP200_CLOCKDEP 5
#define HISP200_CORE 10

static bool hisp200_parents_valid(struct lya_dss_power *p)
{
	const u32 ppll3_vote = BIT(10);

	return (readl(p->pmctrl + 0x510) & GENMASK(26, 2)) == 0x04901f04 &&
	       (readl(p->pmctrl + 0x514) & GENMASK(25, 0)) == 0x02400000 &&
	       (readl(p->pericrg + 0x954) & ppll3_vote) &&
	       (readl(p->pericrg + 0x958) & ppll3_vote) &&
	       !(readl(p->pericrg + 0x95c) & ppll3_vote) &&
	       (readl(p->pericrg + 0x418) & BIT(28)) &&
	       (readl(p->pericrg + 0x41c) & BIT(28)) &&
	       (readl(p->sctrl + 0x1b8) & BIT(6)) &&
	       (readl(p->sctrl + 0x1bc) & BIT(6));
}

static bool hisp200_dividers_match(struct lya_dss_power *p, enum hisp200_clock_profile profile)
{
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(hisp200_dividers); i++) {
		u32 value = readl(p->media + hisp200_dividers[i].offset) & hisp200_dividers[i].mask;
		u32 expected = hisp200_dividers[i].value[profile];

		if (value != expected)
			return false;
	}
	return true;
}

static void hisp200_set_dividers(struct lya_dss_power *p, enum hisp200_clock_profile profile)
{
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(hisp200_dividers); i++) {
		u32 mask = hisp200_dividers[i].mask;
		u32 value = hisp200_dividers[i].value[profile];

		writel((mask << 16) | value, p->media + hisp200_dividers[i].offset);
	}
}

static int hisp200_wait_gates(void __iomem *latch, u32 gates, bool on)
{
	u32 expected = on ? gates : 0;
	u32 value;

	return read_poll_timeout_atomic(readl, value,
		(value & gates) == expected &&
		(readl(latch + 4) & gates) == expected,
		1, 100, false, latch);
}

static int hisp200_preflight(struct lya_dss_power *p, u32 gates)
{
	u32 power = readl(p->pericrg + 0x158);
	u32 votes = readl(p->sctrl + 0x438);

	if (!(power & HISP200_MEDIA1_POWER) || power & HISP200_ISP_POWER ||
	    (votes & 0x5) != 0x5 || !hisp200_parents_valid(p))
		return -EAGAIN;
	if ((readl(p->media + 0x060) & 0x3c00) != 0x0800 ||
	    (readl(p->media + 0x06c) & 0x3fc0) != 0x0880 ||
	    (readl(p->media + 0x070) & 0x3c00) != 0x0800 ||
	    (readl(p->media + 0x078) & 0x0078) != 0x0010 ||
	    (readl(p->media + 0x084) & HISP200_ISP_AND_GATES) ||
	    !hisp200_dividers_match(p, HISP200_CLOCK_INHERITED) || hisp200_wait_gates(p->media + 0x008, gates, false))
		return -EBUSY;
	return 0;
}

static int hisp200_clocks_enable(struct lya_dss_power *p, u32 gates,
				  enum hisp200_clock_profile profile)
{
	const u32 and_mask = HISP200_ISP_AND_GATES << 16;
	int ret;

	hisp200_set_dividers(p, profile);
	if (!hisp200_dividers_match(p, profile))
		return -EIO;
	writel(and_mask | HISP200_ISP_AND_GATES, p->media + 0x084);
	if ((readl(p->media + 0x084) & HISP200_ISP_AND_GATES) != HISP200_ISP_AND_GATES)
		return -EIO;
	writel(gates, p->media + 0x000);
	ret = hisp200_wait_gates(p->media + 0x008, gates, true);
	if (!ret && (!hisp200_parents_valid(p) || !hisp200_dividers_match(p, profile)))
		ret = -EIO;
	return ret;
}

static int hisp200_clock_requests_clear(struct lya_dss_power *p, u32 gates)
{
	u32 value;

	writel(gates, p->media + 0x004);
	return readl_poll_timeout_atomic(p->media + 0x008, value, !(value & gates), 1, 100);
}

static int hisp200_clocks_restore(struct lya_dss_power *p, u32 gates)
{
	if (hisp200_wait_gates(p->media + 0x008, gates, false))
		return -EIO;
	writel(HISP200_ISP_AND_GATES << 16, p->media + 0x084);
	if (readl(p->media + 0x084) & HISP200_ISP_AND_GATES)
		return -EIO;
	hisp200_set_dividers(p, HISP200_CLOCK_INHERITED);
	return hisp200_dividers_match(p, HISP200_CLOCK_INHERITED) ? 0 : -EIO;
}

static int hisp200_clock_pulse_locked(struct lya_dss_power *p)
{
	int ret = hisp200_preflight(p, HISP200_ISP_LEAF_GATES);

	if (ret)
		return ret;
	ret = hisp200_clocks_enable(p, HISP200_ISP_LEAF_GATES, HISP200_CLOCK_STOCK_IDLE);
	if (hisp200_clock_requests_clear(p, HISP200_ISP_LEAF_GATES) ||
	    hisp200_clocks_restore(p, HISP200_ISP_LEAF_GATES)) {
		p->isp_clock_faulted = true;
		return -EIO;
	}
	return ret;
}

static int hisp200_atf(struct lya_dss_power *p, u32 fn, u32 domain, bool enable)
{
	struct arm_smccc_res result;

	arm_smccc_smc(fn, domain, enable, 0, 0, 0, 0, 0, &result);
	if (result.a0)
		dev_err(p->dev, "HISP200 ATF fn=%#x domain=%u enable=%u result=%#lx\n",
			fn, domain, enable, result.a0);
	return result.a0 ? -EIO : 0;
}

static int hisp200_autodown(struct lya_dss_power *p, bool gate, bool bypass)
{
	u32 value;

	if (!gate) {
		writel(HISP200_AUTODOWN_GATE, p->media + 0x014);
		if (hisp200_wait_gates(p->media + 0x018, HISP200_AUTODOWN_GATE, false))
			return -EIO;
	}
	value = readl(p->media + 0x164) & ~HISP200_AUTODOWN_BYPASS;
	if (bypass)
		value |= HISP200_AUTODOWN_BYPASS;
	writel(value, p->media + 0x164);
	if ((readl(p->media + 0x164) & HISP200_AUTODOWN_BYPASS) !=
	    (value & HISP200_AUTODOWN_BYPASS))
		return -EIO;
	if (gate) {
		writel(HISP200_AUTODOWN_GATE, p->media + 0x010);
		/* Check the monitor request here and sample effective status separately. */
		return readl_poll_timeout_atomic(p->media + 0x018, value,
			value & HISP200_AUTODOWN_GATE, 1, 100);
	}
	return 0;
}

static int hisp200_settle_cpu_gate(struct lya_dss_power *p, u32 gates,
				  u32 reset0, u32 reset1)
{
	const u32 mask = HISP200_CPU_AND_GATE << 16;
	u32 status = readl(p->media + 0x00c);
	int ret = -EIO;

	if (!(status & gates))
		return 0;
	if ((status & gates) != HISP200_CPU_LEAF_GATE ||
	    (readl(p->media + 0x008) & gates) ||
	    (readl(p->media + 0x084) & HISP200_CPU_AND_GATE) ||
	    (readl(p->pericrg + 0x158) & (HISP200_ISP_POWER | HISP200_MEDIA1_POWER)) !=
		    HISP200_MEDIA1_POWER ||
	    readl(p->media + 0x038) != reset0 || readl(p->media + 0x044) != reset1 ||
	    (readl(p->media + 0x060) & 0x3c00) != 0x0800 ||
	    (readl(p->media + 0x070) & 0x3f) != 3 || !hisp200_parents_valid(p))
		return -EIO;

	/* Supply the gate with its original trial clock for the off handshake.
	 * The CPU leaf request stays off and the ISP domains stay powered down.
	 */
	writel(mask | HISP200_CPU_AND_GATE, p->media + 0x084);
	if (readl(p->media + 0x084) & HISP200_CPU_AND_GATE) {
		writel(HISP200_CPU_LEAF_GATE, p->media + 0x004);
		ret = hisp200_wait_gates(p->media + 0x008, gates, false);
	}
	writel(mask, p->media + 0x084);
	if (readl(p->media + 0x084) & HISP200_CPU_AND_GATE)
		ret = -EIO;
	dev_info(p->dev, "HISP200 power pulse CPU gate status before=%08x after=%08x ret=%d\n",
		 status, readl(p->media + 0x00c), ret);
	return ret;
}

struct hisp200_boot_trial;
#ifdef LYA_HISP200_BOOT_TRIAL
#include "lya-hisp200-boot.inc"
#endif

/* The firmware path may release reset after the stock power sequence. */
static int hisp200_power_pulse_locked(struct lya_dss_power *p,
				     struct hisp200_boot_trial *boot, bool *locked)
{
	const u32 gates = HISP200_ISP_LEAF_GATES | HISP200_ISP_AUX_GATES;
	enum hisp200_clock_profile profile = HISP200_CLOCK_STOCK_IDLE;
	u32 clockdep_power = 0, core_power = 0, top_power = 0, value;
	u32 initial_and_gates, monitor_latch = 0, monitor_status = 0;
	u32 tcxo_latch = 0, tcxo_status = 0, leaf_latch = 0, leaf_status = 0;
	u32 shutdown_leaves = 0;
	u32 reset0, reset1;
	bool autodown_gate, bypass, tcxo, clockdep = false, clocks = false;
	bool core = false, top = false;
	int ret, restore = 0;
	const char *stage = "monitor-bypass";
#ifdef LYA_HISP200_BOOT_TRIAL
	int noc_restore = 0;

	if (boot && boot->mode == HISP200_TRIAL_WIDE_PREVIEW)
		profile = HISP200_CLOCK_WIDE;
#endif

	ret = hisp200_preflight(p, gates);
	if (ret)
		return ret;
	/* ispi2c must still select the 19.2 MHz path used at stock idle. */
	if (readl(p->media + 0x078) & BIT(2))
		return -EBUSY;
	reset0 = readl(p->media + 0x038);
	reset1 = readl(p->media + 0x044);
	initial_and_gates = readl(p->media + 0x084) & HISP200_CAMERA_AND_GATES;
	tcxo = readl(p->pericrg + 0x048) & HISP200_MEDIA_TCXO;
	autodown_gate = readl(p->media + 0x018) & HISP200_AUTODOWN_GATE;
	bypass = readl(p->media + 0x164) & HISP200_AUTODOWN_BYPASS;
	if (hisp200_wait_gates(p->pericrg + 0x048, HISP200_MEDIA_TCXO, tcxo) ||
	    (!autodown_gate && hisp200_wait_gates(p->media + 0x018, HISP200_AUTODOWN_GATE, false)))
		return -EBUSY;

	ret = hisp200_autodown(p, false, true);
	if (ret)
		goto restore_autodown;
	stage = "clockdep";
	clockdep = true;
	ret = hisp200_atf(p, HISP200_ATF_REGULATOR, HISP200_CLOCKDEP, true);
	clockdep_power = readl(p->pericrg + 0x158);
	if (ret)
		goto power_down;
	stage = "monitor-enable";
	ret = hisp200_autodown(p, true, false);
	monitor_latch = readl(p->media + 0x018);
	monitor_status = readl(p->media + 0x01c);
	if (ret)
		goto power_down;

	stage = "tcxo";
	clocks = true;
	if (!tcxo)
		writel(HISP200_MEDIA_TCXO, p->pericrg + 0x040);
	ret = hisp200_wait_gates(p->pericrg + 0x048, HISP200_MEDIA_TCXO, true);
	tcxo_latch = readl(p->pericrg + 0x048);
	tcxo_status = readl(p->pericrg + 0x04c);
	if (ret)
		goto power_down;
#ifdef LYA_HISP200_BOOT_TRIAL
	if (boot && hisp200_trial_uses_sensor(boot->mode)) {
		stage = "sensor-i2c-clock";
		ret = hisp200_sensor_i2c_clock_on(p, boot);
		if (ret)
			goto power_down;
	}
#endif
	stage = "leaf-clocks";
	ret = hisp200_clocks_enable(p, gates, profile);
	if (!ret && profile == HISP200_CLOCK_WIDE)
		dev_info(p->dev, "HISP200 Wide dividers applied: FUNC=%#x FUNC2/3=%#x FUNC4=%#x\n",
			 readl(p->media + 0x06c) & 0x003f, readl(p->media + 0x088) & 0xfff0,
			 readl(p->media + 0x074) & 0xfc00);
	leaf_latch = readl(p->media + 0x008);
	leaf_status = readl(p->media + 0x00c);
	if (ret)
		goto power_down;
	stage = "core";
	core = true;
	ret = hisp200_atf(p, HISP200_ATF_REGULATOR, HISP200_CORE, true);
	core_power = readl(p->pericrg + 0x158);
	if (ret)
		goto power_down;
	stage = "top";
	top = true;
	ret = hisp200_atf(p, HISP200_ATF_TOP_ON, 0, false);
	if (!ret)
		ret = readl_poll_timeout_atomic(p->pericrg + 0x158, top_power,
			(top_power & (HISP200_MEDIA1_POWER | HISP200_TOP_POWER)) ==
			(HISP200_MEDIA1_POWER | HISP200_TOP_POWER), 1, 100);
#ifdef LYA_HISP200_BOOT_TRIAL
	if (boot && !ret) {
		stage = "firmware";
		ret = hisp200_firmware_release(p, boot);
		if (!ret) {
			hwspin_unlock(p->lock);
			*locked = false;
			ret = hisp200_firmware_wait(p, boot, NULL, 0, 0, NULL);
			if (!ret)
				ret = hisp200_firmware_run_camera_trial(p, boot);
			if (hwspin_lock_timeout(p->lock, 20))
				goto fault;
			*locked = true;
		}
	}
#endif

power_down:
#ifdef LYA_HISP200_BOOT_TRIAL
	if (boot)
		noc_restore = hisp200_restore_noc(p, boot);
#endif
	if (top && hisp200_atf(p, HISP200_ATF_TOP_OFF, 0, false))
		goto fault;
	if (core && hisp200_atf(p, HISP200_ATF_REGULATOR, HISP200_CORE, false))
		goto fault;
	if (!(readl(p->pericrg + 0x158) & HISP200_MEDIA1_POWER))
		goto fault;
	/* Firmware can keep the CPU gate effective after the AP request clears. */
	if (clocks && hisp200_clock_requests_clear(p, gates))
		goto fault;
	shutdown_leaves = readl(p->media + 0x00c);
	if (clockdep) {
		if (hisp200_autodown(p, false, true) ||
		    hisp200_atf(p, HISP200_ATF_REGULATOR, HISP200_CLOCKDEP, false))
			goto fault;
	}
	restore = readl_poll_timeout_atomic(p->pericrg + 0x158, value,
		(value & (HISP200_MEDIA1_POWER | HISP200_ISP_POWER)) == HISP200_MEDIA1_POWER,
		1, 100);
	if (restore)
		goto fault;
#ifdef LYA_HISP200_BOOT_TRIAL
	if (boot && boot->memory->table->published) {
		if (hisp200_restore_firmware_reset(p, reset0, reset1))
			goto fault;
		boot->memory->table->published = false;
	}
	if (boot && hisp200_sensor_i2c_clock_restore(p, boot))
		goto fault;
#endif
	if (clocks) {
		if (hisp200_settle_cpu_gate(p, gates, reset0, reset1) ||
		    hisp200_clocks_restore(p, gates))
			goto fault;
		if (!tcxo)
			writel(HISP200_MEDIA_TCXO, p->pericrg + 0x044);
	}
	/* Restore ATF's camera clock side effects after the domains are off. */
	writel((HISP200_CAMERA_AND_GATES << 16) | initial_and_gates, p->media + 0x084);
	if ((readl(p->media + 0x084) & HISP200_CAMERA_AND_GATES) != initial_and_gates ||
	    !hisp200_dividers_match(p, HISP200_CLOCK_INHERITED) ||
	    hisp200_wait_gates(p->media + 0x008, gates, false) ||
	    hisp200_wait_gates(p->pericrg + 0x048, HISP200_MEDIA_TCXO, tcxo))
		goto fault;
restore_autodown:
	if (hisp200_autodown(p, autodown_gate, bypass))
		goto fault;
#ifdef LYA_HISP200_BOOT_TRIAL
	if (noc_restore)
		goto fault;
#endif
	goto report;
fault:
	p->isp_clock_faulted = true;
	restore = -EIO;
report:
	dev_info(p->dev, "HISP200 power pulse clockdep=%#010x core=%#010x top=%#010x final=%#010x ret=%d restore=%d\n",
		 clockdep_power, core_power, top_power, readl(p->pericrg + 0x158), ret, restore);
	dev_info(p->dev, "HISP200 power pulse stage=%s monitor=%08x/%08x tcxo=%08x/%08x leaves=%08x/%08x shutdown_leaves=%08x\n",
		 stage, monitor_latch, monitor_status, tcxo_latch, tcxo_status, leaf_latch,
		 leaf_status, shutdown_leaves);
	return restore ?: ret;
}

static ssize_t hisp200_pulse_store(struct device *dev, const char *buf, size_t count, bool power)
{
	struct lya_dss_power *p = dev_get_drvdata(dev);
	bool locked = true;
	int ret;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	if (!sysfs_streq(buf, "1"))
		return -EINVAL;
	mutex_lock(&p->mutex);
	if (!p->state.dss.held || !p->parents_held || p->state.faulted || p->isp_clock_faulted) {
		ret = -EAGAIN;
		goto out;
	}
	ret = parents_health(p);
	if (ret)
		goto out;
	ret = hwspin_lock_timeout(p->lock, 20);
	if (!ret) {
		ret = power ? hisp200_power_pulse_locked(p, NULL, &locked) :
			      hisp200_clock_pulse_locked(p);
		if (locked)
			hwspin_unlock(p->lock);
	}
out:
	dev_info(dev, "HISP200 %s request ret=%d restore_fault=%d\n",
		 power ? "power pulse" : "clock pulse", ret, p->isp_clock_faulted);
	mutex_unlock(&p->mutex);
	return ret ? ret : count;
}

static ssize_t hisp200_clock_pulse_store(struct device *dev, struct device_attribute *attr,
					const char *buf, size_t count)
{
	return hisp200_pulse_store(dev, buf, count, false);
}
static DEVICE_ATTR_WO(hisp200_clock_pulse);

static ssize_t hisp200_power_pulse_store(struct device *dev, struct device_attribute *attr,
					const char *buf, size_t count)
{
	return hisp200_pulse_store(dev, buf, count, true);
}
static DEVICE_ATTR_WO(hisp200_power_pulse);

#ifdef LYA_IMX600_CLOCK_TRIAL
#include "lya-imx600-clocks.inc"
#endif
#ifdef LYA_IMX600_SENSOR_TRIAL
#include "lya-imx600-sequence.inc"
#endif

#ifdef LYA_HISP200_BOOT_TRIAL
static int hisp200_run_firmware(struct lya_dss_power *p, void *data)
{
	struct hisp200_boot_trial *boot = data;
	bool locked = true;
	int ret = hwspin_lock_timeout(p->lock, 20);

	if (!ret) {
		ret = hisp200_power_pulse_locked(p, boot, &locked);
		if (locked)
			hwspin_unlock(p->lock);
	}
	return ret;
}

static int hisp200_firmware_trial_locked(struct lya_dss_power *p, struct hisp200_boot_trial *boot)
{
	static const char *const tuning_names[HISP200_CAMERA_COUNT] = {
		[HISP200_IMX600] = "lya/imx600-liteon-preview.bin",
		[HISP200_IMX576] = "lya/imx576-liteon-preview.bin",
		[HISP200_IMX350] = "lya/imx350t-liteon-preview-zoom.bin",
		[HISP200_OV08A10] = "lya/ov08a10-liteon-preview.bin",
	};
	struct device *dev = p->dev;
	enum hisp200_trial_mode mode = boot->mode;
	enum lya_hisp200_camera_id camera = hisp200_trial_camera(mode);
	bool preview = hisp200_trial_uses_preview(mode);
	const struct firmware *fw;
	const struct firmware *tuning = NULL, *primary_tuning = NULL;
	int ret;

	lockdep_assert_held(&p->mutex);
	p->isp_boot_log_valid = false;
	if (preview && !boot->capture)
		p->isp_preview_bytes = 0;
	if (p->isp_clock_faulted || p->state.faulted) {
		ret = -EIO;
		goto out;
	}
	if (!p->state.dss.held || !p->parents_held) {
		ret = -EAGAIN;
		goto out;
	}
	ret = parents_health(p);
	if (ret)
		goto out;
	if (preview && !boot->capture && !p->isp_preview) {
		void *frame = vzalloc(HISP200_PREVIEW_BYTES);

		if (!frame) {
			ret = -ENOMEM;
			goto out;
		}
		ret = devm_add_action_or_reset(dev, hisp200_free_boot_log, frame);
		if (ret)
			goto out;
		p->isp_preview = frame;
	}
	ret = request_firmware_direct(&fw, "lya/isp_firmware.bin", dev);
	if (ret)
		goto out;
	if (hisp200_trial_uses_tuning(mode)) {
		ret = request_firmware_direct(&tuning, tuning_names[camera], dev);
		if (ret) {
			release_firmware(fw);
			goto out;
		}
	}
	if (camera == HISP200_IMX350) {
		ret = request_firmware_direct(&primary_tuning, tuning_names[HISP200_IMX600], dev);
		if (ret) {
			release_firmware(tuning);
			release_firmware(fw);
			goto out;
		}
	}
	boot->memory = lya_hisp200_memory_prepare(dev, fw, camera, hisp200_trial_uses_pools(mode),
						tuning, primary_tuning, preview);
	release_firmware(primary_tuning);
	release_firmware(tuning);
	release_firmware(fw);
	if (IS_ERR(boot->memory)) {
		ret = PTR_ERR(boot->memory);
		goto out;
	}

#ifdef LYA_IMX600_SENSOR_TRIAL
	if (camera == HISP200_IMX576)
		ret = imx576_sensor_pulse(p, hisp200_run_firmware, boot);
	else if (camera == HISP200_OV08A10)
		ret = ov08a10_sensor_pulse(p, hisp200_run_firmware, boot);
	else if (hisp200_trial_uses_sensor(mode))
		ret = imx600_sensor_pulse(p, hisp200_run_firmware, boot);
	else
#endif
		ret = hisp200_run_firmware(p, boot);
	if (p->isp_boot_log && boot->release_attempted && !boot->memory->table->published)
		hisp200_snapshot_boot_log(p, boot->memory);
	if (!ret && boot->preview_bytes && !boot->memory->table->published) {
		dma_rmb();
		memcpy(p->isp_preview, boot->memory->regions[HISP200_PREVIEW].cpu, boot->preview_bytes);
		p->isp_preview_bytes = boot->preview_bytes;
	}
	if (boot->memory->table->published || lya_hisp200_memory_free(boot->memory)) {
		p->isp_retained_memory = boot->memory;
		p->isp_clock_faulted = true;
		ret = -EIO;
	}
out:
	dev_info(dev, "HISP200 firmware request ret=%d restore_fault=%d retained=%d\n",
		 ret, p->isp_clock_faulted, p->isp_retained_memory != NULL);
	return ret;
}


static ssize_t hisp200_firmware_pulse(struct device *dev, const char *buf, size_t count,
				      enum hisp200_trial_mode mode)
{
	struct lya_dss_power *p = dev_get_drvdata(dev);
	struct hisp200_boot_trial boot = { .mode = mode };
	int ret;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	if (!sysfs_streq(buf, "1"))
		return -EINVAL;
	mutex_lock(&p->mutex);
	ret = hisp200_firmware_trial_locked(p, &boot);
	mutex_unlock(&p->mutex);
	return ret ? ret : count;
}

#ifdef LYA_HISP200_VIDEO
static int lya_camera_stream(struct lya_dss_power *p, struct lya_camera_capture *capture,
			     enum hisp200_trial_mode mode)
{
	struct hisp200_boot_trial boot = {
		.mode = mode,
		.capture = capture,
	};
	int ret;

	if (!mutex_trylock(&p->camera_stream))
		return -EBUSY;
	mutex_lock(&p->mutex);
	ret = hisp200_firmware_trial_locked(p, &boot);
	mutex_unlock(&p->mutex);
	mutex_unlock(&p->camera_stream);
	return ret;
}
#include "lya-hisp200-v4l2.inc"
#endif

static ssize_t hisp200_boot_pulse_store(struct device *dev, struct device_attribute *attr,
				       const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_BOOT);
}
static DEVICE_ATTR_WO(hisp200_boot_pulse);

static ssize_t hisp200_capability_pulse_store(struct device *dev, struct device_attribute *attr,
					     const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_ROUTE_VALIDATION);
}
static DEVICE_ATTR_WO(hisp200_capability_pulse);

#ifdef LYA_IMX600_SENSOR_TRIAL
static ssize_t hisp200_sensor_pulse_store(struct device *dev, struct device_attribute *attr,
					 const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_REAR_SENSOR);
}
static DEVICE_ATTR_WO(hisp200_sensor_pulse);

static ssize_t hisp200_front_sensor_pulse_store(struct device *dev, struct device_attribute *attr,
					      const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_FRONT_SENSOR);
}
static DEVICE_ATTR_WO(hisp200_front_sensor_pulse);

static ssize_t hisp200_acquire_pulse_store(struct device *dev, struct device_attribute *attr,
					  const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_ACQUIRE);
}
static DEVICE_ATTR_WO(hisp200_acquire_pulse);

static ssize_t hisp200_configure_pulse_store(struct device *dev, struct device_attribute *attr,
					    const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_CONFIGURE);
}
static DEVICE_ATTR_WO(hisp200_configure_pulse);

static ssize_t hisp200_preview_pulse_store(struct device *dev, struct device_attribute *attr,
					   const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_PREVIEW);
}
static DEVICE_ATTR_WO(hisp200_preview_pulse);

static ssize_t hisp200_front_preview_pulse_store(struct device *dev, struct device_attribute *attr,
					       const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_FRONT_PREVIEW);
}
static DEVICE_ATTR_WO(hisp200_front_preview_pulse);

static ssize_t hisp200_wide_preview_pulse_store(struct device *dev, struct device_attribute *attr,
					      const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_WIDE_PREVIEW);
}
static DEVICE_ATTR_WO(hisp200_wide_preview_pulse);

static ssize_t hisp200_tele_preview_pulse_store(struct device *dev, struct device_attribute *attr,
					      const char *buf, size_t count)
{
	return hisp200_firmware_pulse(dev, buf, count, HISP200_TRIAL_TELE_PREVIEW);
}
static DEVICE_ATTR_WO(hisp200_tele_preview_pulse);

static ssize_t hisp200_preview_read(struct file *file, struct kobject *kobj,
				   const struct bin_attribute *attr, char *buf,
				   loff_t off, size_t count)
{
	struct lya_dss_power *p = dev_get_drvdata(kobj_to_dev(kobj));
	ssize_t ret = -ENODATA;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	mutex_lock(&p->mutex);
	if (p->isp_preview_bytes)
		ret = memory_read_from_buffer(buf, count, &off, p->isp_preview, p->isp_preview_bytes);
	mutex_unlock(&p->mutex);
	return ret;
}
static BIN_ATTR_ADMIN_RO(hisp200_preview, HISP200_PREVIEW_BYTES);
#endif

static ssize_t hisp200_boot_log_read(struct file *file, struct kobject *kobj,
				    const struct bin_attribute *attr, char *buf,
				    loff_t off, size_t count)
{
	struct lya_dss_power *p = dev_get_drvdata(kobj_to_dev(kobj));
	ssize_t ret = -ENODATA;

	if (!capable(CAP_SYS_RAWIO))
		return -EPERM;
	mutex_lock(&p->mutex);
	if (p->isp_boot_log_valid)
		ret = memory_read_from_buffer(buf, count, &off, p->isp_boot_log, HISP200_RDR_BYTES);
	mutex_unlock(&p->mutex);
	return ret;
}
static BIN_ATTR_ADMIN_RO(hisp200_boot_log, HISP200_RDR_BYTES);

static const struct bin_attribute *const hisp200_diag_bin_attrs[] = {
	&bin_attr_hisp200_boot_log,
#ifdef LYA_IMX600_SENSOR_TRIAL
	&bin_attr_hisp200_preview,
#endif
	NULL,
};
#endif

static struct attribute *hisp200_diag_attrs[] = {
	&dev_attr_hisp200_clocks.attr,
	&dev_attr_hisp200_clock_pulse.attr,
	&dev_attr_hisp200_power_pulse.attr,
#ifdef LYA_IMX600_CLOCK_TRIAL
	&dev_attr_imx600_clock_pulse.attr,
#endif
#ifdef LYA_IMX600_SENSOR_TRIAL
	&dev_attr_imx600_power_pulse.attr,
#endif
#ifdef LYA_HISP200_BOOT_TRIAL
	&dev_attr_hisp200_boot_pulse.attr,
	&dev_attr_hisp200_capability_pulse.attr,
#ifdef LYA_IMX600_SENSOR_TRIAL
	&dev_attr_hisp200_sensor_pulse.attr,
	&dev_attr_hisp200_front_sensor_pulse.attr,
	&dev_attr_hisp200_acquire_pulse.attr,
	&dev_attr_hisp200_configure_pulse.attr,
	&dev_attr_hisp200_preview_pulse.attr,
	&dev_attr_hisp200_front_preview_pulse.attr,
	&dev_attr_hisp200_wide_preview_pulse.attr,
	&dev_attr_hisp200_tele_preview_pulse.attr,
#endif
#endif
	NULL,
};
static const struct attribute_group hisp200_diag_group = {
	.attrs = hisp200_diag_attrs,
#ifdef LYA_HISP200_BOOT_TRIAL
	.bin_attrs = hisp200_diag_bin_attrs,
#endif
};
#endif

static int lya_dss_power_probe(struct platform_device *pdev)
{
	struct device *dev=&pdev->dev;
	struct lya_dss_power *p;
	struct resource *r;
	int id;
	if(!of_machine_is_compatible("huawei,lya")) return -ENODEV;
	if(smp_load_acquire(&lya_power_owner)) return -EBUSY;
	p=devm_kzalloc(dev,sizeof(*p),GFP_KERNEL);
	if(!p) return -ENOMEM;
	p->dev=dev;
	r=platform_get_resource_byname(pdev,IORESOURCE_MEM,"sctrl");
	if(!r || r->start!=0xfff0a000 || resource_size(r)!=0x1000) return -EINVAL;
	p->sctrl=devm_ioremap(dev,r->start,resource_size(r));
	r=platform_get_resource_byname(pdev,IORESOURCE_MEM,"media1");
	if(!r || r->start!=0xe87ff000 || resource_size(r)!=0x1000) return -EINVAL;
	p->media=devm_ioremap(dev,r->start,resource_size(r));
	if(!p->media || !p->sctrl) return -ENOMEM;
	id=of_hwspin_lock_get_id(dev->of_node,0);
	if(id<0) return dev_err_probe(dev,id,"hwspinlock provider not ready\n");
	if(id!=29) return -EINVAL;
	p->lock=devm_hwspin_lock_request_specific(dev,id);
	if(!p->lock) return dev_err_probe(dev,-EBUSY,"AOD hwspinlock29 unavailable\n");
	p->ppll0=devm_clk_get(dev,"ppll0");
	if(IS_ERR(p->ppll0)) return dev_err_probe(dev,PTR_ERR(p->ppll0),"PPLL0 owner not ready\n");
	p->native_clocks=of_property_read_bool(dev->of_node,"huawei,native-dss-clocks");
	if(p->native_clocks) {
		p->ppll2=devm_clk_get(dev,"ppll2");
		if(IS_ERR(p->ppll2)) return PTR_ERR(p->ppll2);
		p->sysbus=lya_dss_sysbus_clock_get(p->ppll0);
		if(IS_ERR(p->sysbus)) return PTR_ERR(p->sysbus);
		id=devm_add_action_or_reset(dev,dm_put,p->sysbus);
		if(id) return id;
	}
	p->ipc=devm_lya_ldi_voltage_get(dev);
	if(IS_ERR(p->ipc)) return dev_err_probe(dev,PTR_ERR(p->ipc),"IPC owner not ready\n");
	mutex_init(&p->mutex);
	platform_set_drvdata(pdev,p);
#ifdef LYA_HISP200_CLOCK_AUDIT
	r = platform_get_resource_byname(pdev, IORESOURCE_MEM, "pericrg");
	if (!r || r->start != 0xfff35000 || resource_size(r) != 0x1000)
		return -EINVAL;
	p->pericrg = devm_ioremap(dev, r->start, resource_size(r));
	if (!p->pericrg)
		return -ENOMEM;
#ifdef LYA_HISP200_CLOCK_TRIAL
	r = platform_get_resource_byname(pdev, IORESOURCE_MEM, "pmctrl");
	if (!r || r->start != 0xfff31000 || resource_size(r) != 0x1000)
		return -EINVAL;
	p->pmctrl = devm_ioremap(dev, r->start, resource_size(r));
	if (!p->pmctrl)
		return -ENOMEM;
#ifdef LYA_HISP200_BOOT_TRIAL
	p->isp_core = devm_platform_ioremap_resource_byname(pdev, "isp-core");
	if (IS_ERR(p->isp_core))
		return PTR_ERR(p->isp_core);
	p->isp_noc = devm_platform_ioremap_resource_byname(pdev, "isp-noc");
	if (IS_ERR(p->isp_noc))
		return PTR_ERR(p->isp_noc);
	id = dma_set_mask_and_coherent(dev, DMA_BIT_MASK(32));
	if (id)
		return id;
	if (!IS_ENABLED(LYA_HISP200_RELEASE)) {
		id = hisp200_alloc_boot_log(p);
		if (id)
			return id;
	}
#endif
	if (!IS_ENABLED(LYA_HISP200_RELEASE)) {
		id = devm_device_add_group(dev, &hisp200_diag_group);
		if (id)
			return id;
	}
#else
	id = device_create_file(dev, &dev_attr_hisp200_clocks);
	if (id)
		return id;
#endif
#endif
#ifdef LYA_HISP200_VIDEO
	mutex_init(&p->camera_stream);
	id = lya_camera_register(p, false);
	if (id)
		dev_err(dev, "rear camera capture registration failed: %d\n", id);
	else {
		id = lya_camera_register(p, true);
		if (id)
			dev_err(dev, "front camera capture registration failed: %d\n", id);
	}
#endif
	smp_store_release(&lya_power_owner,p);
	dev_info(dev,"DSS firmware power broker ready; no power/clock/MMIO changed at probe\n");
	return 0;
}
static const struct of_device_id match[]={ {.compatible="huawei,lya-dss-power"},{} };
static struct platform_driver lya_dss_power_driver={
	.probe=lya_dss_power_probe,
	.driver={.name="lya-dss-power",.of_match_table=match,.suppress_bind_attrs=true},
};
builtin_platform_driver(lya_dss_power_driver);
MODULE_LICENSE("GPL");
