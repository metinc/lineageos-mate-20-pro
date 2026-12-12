// SPDX-License-Identifier: GPL-2.0-only
/* LYA 48-kHz speaker and built-in microphone PCM.
 * Board setup follows Huawei's HI6403/SLIMbus drivers. */
#include <linux/arm-smccc.h>
#include <linux/capability.h>
#include <linux/delay.h>
#include <linux/dma-mapping.h>
#include <linux/fs.h>
#include <linux/gpio/consumer.h>
#include <linux/interrupt.h>
#include <linux/ktime.h>
#include <linux/io.h>
#include <linux/iopoll.h>
#include <linux/miscdevice.h>
#include <linux/module.h>
#include <linux/mutex.h>
#include <linux/of.h>
#include <linux/of_reserved_mem.h>
#include <linux/platform_device.h>
#include <linux/pm_wakeup.h>
#include <linux/sched/signal.h>
#include <linux/slab.h>
#include <linux/spmi.h>
#include <linux/uaccess.h>
#include "csmi.h"
#include "slimbus_drv.h"
#include "hi6403_regs.h"
#include "lya-usb-voltage.h"

static DEFINE_MUTEX(audio_lock);
static DEFINE_MUTEX(capture_io_lock);
static DEFINE_SPINLOCK(bus_lock);
spinlock_t slimbus_spinlock;
int slimbus_irq_state;
static int bus_irq_number;
static u32 ssi_selected_page = ~0U;
#ifndef LYA_FRAMEWORK_AUDIO
#define LYA_FRAMEWORK_AUDIO 0
#endif
/* Use the tested 40% native gain for the Android mixer. */
static unsigned int volume_basis_points = LYA_FRAMEWORK_AUDIO ? 4000 : 625;

static bool audio_endpoint_allowed(bool diagnostic)
{
 /* The Android endpoints use device-node ownership and SELinux. */
 return (LYA_FRAMEWORK_AUDIO && !diagnostic) || capable(CAP_SYS_RAWIO);
}

#define SPEAKER_ADDR 0x50
#define RECEIVER_ADDR 0x52
static int speaker_volume_set(const char *value, const struct kernel_param *kp)
{
 unsigned int percent;
 int ret = kstrtouint(value, 10, &percent);
 if (ret) return ret;
 if (percent > 100) return -ERANGE;
 WRITE_ONCE(*(unsigned int *)kp->arg, percent * 100);
 return 0;
}
static int speaker_volume_get(char *value, const struct kernel_param *kp)
{
 unsigned int level = READ_ONCE(*(unsigned int *)kp->arg);
 return scnprintf(value, 32, "%u.%02u\n", level / 100, level % 100);
}
static const struct kernel_param_ops speaker_volume_ops = {
 .set = speaker_volume_set, .get = speaker_volume_get,
};
module_param_cb(volume_percent, &speaker_volume_ops, &volume_basis_points, 0600);
MODULE_PARM_DESC(volume_percent, "Native speaker digital volume, 0 through 100 percent");
spinlock_t *slimbus_drv_get_spinlock(void) { return &bus_lock; }
bool slimbus_int_need_clear_get(void) { return true; }

static struct {
 struct device *dev;
 struct spmi_device *pmic;
 void __iomem *asp, *ssi, *dma, *sctrl, *crg, *ioc, *ioc_main, *speaker_gpio;
 CSMI_OBJ *bus;
 void *bus_priv;
 unsigned int framers, interfaces, generics;
 u8 codec_framer_la, soc_framer_la;
 bool codec_seen, bus_fault, bus_started;
 bool playing, recording, voice_active, play_track, capture_track, normal_scene;
 bool play_receiver, play_s3;
 u64 frames;
 u32 *samples;
 dma_addr_t samples_dma;
 struct miscdevice misc, mic_misc, receiver_misc, receiver_s3_misc;
} sp;

static int voice_pcm_test_prepare(bool s3);
static void voice_pcm_test_finish(bool s3);

static void ssi_page(u32 reg)
{
 if (ssi_selected_page == (reg & ~255U)) return;
 ssi_selected_page = reg & ~255U;
 writel((reg >> 8) & 255, sp.ssi + 0x1fd * 4);
 writel((reg >> 16) & 255, sp.ssi + 0x1fe * 4);
 writel(reg >> 24, sp.ssi + 0x1ff * 4);
}
static u32 codec_read(u32 reg)
{
 u32 value = 0;
 reg |= 0x20000000;
 ssi_page(reg);
 readl(sp.ssi + (reg & 255) * 4);
 value = readl(sp.ssi + (reg & 255) * 4) & 255;
 if (reg >= 0x20007000 && reg <= 0x20007fff) return value;
 /* 32-bit reads latch RAM2AXI bytes after an aligned target read. */
 ssi_page(0x20007023);
 for (int i = 3; i >= 0; i--) {
  readl(sp.ssi + (0x23 + i) * 4);
  value = (value << 8) | (readl(sp.ssi + (0x23 + i) * 4) & 255);
 }
 return value;
}
static void codec_write(u32 reg, u32 val)
{
 reg |= 0x20000000;
 ssi_page(reg);
 if (reg >= 0x20007000 && reg <= 0x20007fff) {
  writel(val & 255, sp.ssi + (reg & 255) * 4);
 } else {
  for (int i = 0; i < 4; i++) writel((val >> (i * 8)) & 255, sp.ssi + ((reg + i) & 255) * 4);
 }
}
static void codec_bits(u32 reg, u32 mask, u32 val)
{
 codec_write(reg, (codec_read(reg) & ~mask) | (val & mask));
}
static void codec_sequence_write(u32 reg, u32 *value, u32 mask, u32 bits)
{
 /* SSI can still return the previous value immediately after a write.
  * Keep all preceding edges when the next edge targets the same byte. */
 *value = (*value & ~mask) | bits;
 codec_write(reg, *value);
 usleep_range(50, 100);
}
static u8 assign_la(u64 ea, CSMI_DeviceClass dc)
{
 u8 la = 0xf0;
 if (dc == CSMI_DC_FRAMER && sp.framers < 2) la = 0x20 + sp.framers++;
 if (dc == CSMI_DC_FRAMER) {
  if ((ea & ~1ULL) == 0xaaaabbbb0500ULL) sp.codec_framer_la = la;
  if (ea == 0xaaaac1000100ULL) sp.soc_framer_la = la;
 }
 if (dc == CSMI_DC_INTERFACE && sp.interfaces < 2) la = 0x40 + sp.interfaces++;
 if (dc == CSMI_DC_GENERIC) {
  if (ea == 0xaaaac1000200ULL) la = 0xd0;
  else if ((ea & ~1ULL) == 0xaaaabbbb0600ULL) { la = 0xd1; sp.codec_seen = true; }
  else if (sp.generics < 16) la = 0x80 + sp.generics;
  sp.generics++;
 }
 dev_info(sp.dev, "enumerate ea=%012llx class=%u la=%02x\n", ea, dc, la);
 return la;
}
static CSMI_DeviceClass device_class(u8 la)
{
 if (la == 0x20 || la == 0x21) return CSMI_DC_FRAMER;
 if (la == 0x40 || la == 0x41) return CSMI_DC_INTERFACE;
 if (la == 0xff) return CSMI_DC_MANAGER;
 return CSMI_DC_GENERIC;
}
static void info_event(void *ctx, u8 la, struct CSMI_InformationElements *ie)
{
 if (ie->coreExError || ie->coreUnsprtdMsg || ie->coreReconfigObjection) {
  WRITE_ONCE(sp.bus_fault, true);
  dev_err(sp.dev, "SLIMbus error la=%02x execution=%u unsupported=%u objection=%u\n",
   la, ie->coreExError, ie->coreUnsprtdMsg, ie->coreReconfigObjection);
 }
}
static void bus_event(void *ctx, CSMI_Interrupt event)
{
 if ((READ_ONCE(sp.playing) || READ_ONCE(sp.recording)) && (event & CSMI_INT_SYNC_LOST)) {
  WRITE_ONCE(sp.bus_fault, true);
  dev_err(sp.dev, "SLIMbus lost synchronization: %08x\n", event);
 }
}
static irqreturn_t bus_irq(int irq, void *data)
{
 sp.bus->isr(sp.bus_priv);
 return IRQ_HANDLED;
}
static int bus_start(void)
{
 CSMI_Config cfg = { .regBase = (uintptr_t)(sp.asp + 0x2000),
  .eaProductId = 0xc100, .eaFramerId = 1, .eaGenericId = 2,
  .enumerateDevices = 1, .enableDevice = 1, .enableFramer = 1, .retryLimit = 4 };
 CSMI_Callbacks cb = { .onAssignLogicalAddress = assign_la,
  .onDeviceClassRequest = device_class, .onInformationElementReported = info_event, .onManagerInterrupt = bus_event };
 CSMI_FramerConfig fc = { .rootFrequenciesSupported = 0xffff, .quality = CSMI_FQ_LOW_JITTER };
 CSMI_GenericDeviceConfig gc = { .presenceRatesSupported = 0xffffff,
  .referenceClockSelector = CSMI_RC_CLOCK_GEAR_6, .transportProtocolIsochronous = 1,
  .transportProtocolPushed = 1, .transportProtocolPulled = 1,
  .dataPortClockPrescaler = 2, .dmaTresholdSink = 0x10, .dmaTresholdSource = 0x10 };
 CSMI_MessageCallbacks mc = {};
 u16 size;
 int ret;
 sp.bus = CSMI_GetInstance();
 ret = sp.bus->probe(&cfg, &size);
 if (ret || !size) return -EINVAL;
 sp.bus_priv = devm_kzalloc(sp.dev, size, GFP_KERNEL);
 if (!sp.bus_priv) return -ENOMEM;
 ret = devm_request_irq(sp.dev, bus_irq_number, bus_irq, 0, "lya-speaker-slimbus", &sp);
 if (ret) return ret;
 ret = sp.bus->init(sp.bus_priv, &cfg, &cb);
 if (!ret) ret = sp.bus->assignMessageCallbacks(sp.bus_priv, &mc);
 if (!ret) ret = sp.bus->setFramerConfig(sp.bus_priv, &fc);
 if (!ret) ret = sp.bus->setGenericDeviceConfig(sp.bus_priv, &gc);
 if (!ret) ret = sp.bus->start(sp.bus_priv);
 if (ret) return -EIO;
 sp.bus_started = true;
 /* Generic devices can enumerate before their framers/interfaces. Changing
  * gears at the first codec address races the remaining address messages. */
 for (int i = 0; i < 200; i++) {
  if (sp.codec_seen && sp.framers == 2 && sp.interfaces == 2) break;
  usleep_range(1000, 1200);
 }
 if (!sp.codec_seen || sp.framers != 2 || sp.interfaces != 2) return -ENODEV;
 usleep_range(2000, 2500);
 ret = sp.bus->msgBeginReconfiguration(sp.bus_priv);
 ret |= sp.bus->msgNextClockGear(sp.bus_priv, CSMI_CG_10);
 ret |= sp.bus->msgNextSubframeMode(sp.bus_priv, CSMI_SM_8_CSW_32_SL);
 ret |= sp.bus->msgReconfigureNow(sp.bus_priv);
 usleep_range(1000, 1500);
 return ret || READ_ONCE(sp.bus_fault) ? -EIO : 0;
}
static int bus_tracks(bool play, bool capture)
{
 static const u16 play_sd[] = { 0xc28, 0xc2e };
 static const u16 normal_sd[] = { 0xcc1, 0xce1, 0xc87, 0xca7 };
 bool active[] = { sp.play_track, sp.play_track, sp.capture_track, sp.capture_track };
 bool wanted[] = { play, play, capture, capture };
 /* Keep the normal scene until the last stream closes once capture has
  * changed the schedule. This avoids a second clock change during playback. */
 bool normal = capture || (play && sp.normal_scene);
 bool change_scene = normal != sp.normal_scene;
 int ret = 0;

 for (int port = 0; port < ARRAY_SIZE(wanted); port++) {
  u8 source = port < 2 ? 0xd0 : 0xd1;
  u8 sink = port < 2 ? 0xd1 : 0xd0;

  if (wanted[port] && !active[port]) {
   ret |= sp.bus->msgConnectSource(sp.bus_priv, source, port, port + 1);
   ret |= sp.bus->msgConnectSink(sp.bus_priv, sink, port, port + 1);
  }
 }
 ret |= sp.bus->msgBeginReconfiguration(sp.bus_priv);
 if ((play || capture) && (change_scene || (!sp.play_track && !sp.capture_track))) {
  ret |= sp.bus->msgNextClockGear(sp.bus_priv, normal ? CSMI_CG_10 : CSMI_CG_8);
  ret |= sp.bus->msgNextSubframeMode(sp.bus_priv,
    normal ? CSMI_SM_1_CSW_32_SL : CSMI_SM_8_CSW_32_SL);
 }
 for (int port = 0; port < ARRAY_SIZE(wanted); port++) {
  u8 channel = port + 1;

  if (wanted[port] && (!active[port] || change_scene)) {
   u16 distribution = normal ? normal_sd[port] : play_sd[port];

   ret |= sp.bus->msgNextDefineChannel(sp.bus_priv, channel, CSMI_TP_ISOCHRONOUS,
     distribution, 6);
   ret |= sp.bus->msgNextDefineContent(sp.bus_priv, channel, false, CSMI_PR_48K,
     0, 0, false, 6);
   ret |= sp.bus->msgNextActivateChannel(sp.bus_priv, channel);
  } else if (!wanted[port] && active[port]) {
   ret |= sp.bus->msgNextRemoveChannel(sp.bus_priv, channel);
  }
 }
 ret |= sp.bus->msgReconfigureNow(sp.bus_priv);
 usleep_range(1000, 1500);
 sp.play_track = play;
 sp.capture_track = capture;
 sp.normal_scene = normal;
 return ret || READ_ONCE(sp.bus_fault) ? -EIO : 0;
}
static int bus_framer(bool codec)
{
 bool fs = false, sf = false, ms = false, sfb = false, phase = false;
 u8 la = codec ? sp.codec_framer_la : sp.soc_framer_la;
 int ret;
 if (!la) return -ENODEV;
 ret = sp.bus->msgBeginReconfiguration(sp.bus_priv);
 ret |= sp.bus->msgNextClockGear(sp.bus_priv, CSMI_CG_10);
 /* Both Huawei generations use NCo=4, NCi=3 at 24.576 MHz. */
 ret |= sp.bus->msgNextActiveFramer(sp.bus_priv, la, 4, 3);
 ret |= sp.bus->msgReconfigureNow(sp.bus_priv);
 if (ret) return -EIO;
 usleep_range(300, 500);
 for (int i = 0; i < 20; i++) {
  ret = sp.bus->getStatusSynchronization(sp.bus_priv, &fs, &sf, &ms, &sfb, &phase);
  if (!ret && fs && sf && ms && sfb) {
   dev_info(sp.dev, "speaker framer=%s la=%02x synchronized=1 phase=%u\n", codec ? "codec" : "soc", la, phase);
   return 0;
  }
  usleep_range(1000, 1200);
 }
 dev_err(sp.dev, "speaker framer synchronization failed ret=%d sync=%u%u%u%u%u\n", ret, fs, sf, ms, sfb, phase);
 return -EIO;
}
/* Installed reference I2C4 is secure: use its firmware register ABI. */
static u32 i2c_read(u32 off)
{
 struct arm_smccc_res res;
 arm_smccc_smc(0xc5010000, off, 0, 0, 0, 0, 0, 0, &res);
 return res.a1;
}
static void i2c_write(u32 off, u32 val)
{
 struct arm_smccc_res res;
 arm_smccc_smc(0xc5010001, val, off, 0, 0, 0, 0, 0, &res);
}
static int amp_xfer(u8 address, u32 reg, u32 *val, bool read)
{
 u32 status;
 int ret;
 i2c_write(0x6c, 0);
 for (int i = 0; i < 100 && (i2c_read(0x9c) & 1); i++) udelay(10);
 if (i2c_read(0x9c) & 1) return -ETIMEDOUT;
 i2c_write(0, 0x63); /* master, standard speed, restart, slave disabled */
 /* Bound the bus to about 100 kHz at the installed 110-MHz input. */
 i2c_write(0x14, 540);
 i2c_write(0x18, 560);
 i2c_write(0x7c, 33);
 i2c_write(4, address);
 i2c_write(0x30, 0);
 i2c_read(0x54);
 i2c_write(0x6c, 1);
 for (int i = 3; i >= 0; i--) i2c_write(0x10, (reg >> (i * 8)) & 255);
 for (int i = 3; i >= 0; i--) i2c_write(0x10, (read ? BIT(8) : (*val >> (i * 8)) & 255) |
    (i == 0 ? BIT(9) : 0) | (read && i == 3 ? BIT(10) : 0));
 ret = read_poll_timeout(i2c_read, status, (status & (BIT(6) | BIT(9))), 50, 20000, false, 0x34);
 if (ret) return ret;
 if (status & BIT(6)) {
  dev_err(sp.dev, "I2C addr=%02x reg=%08x abort=%08x\n", address, reg, i2c_read(0x80));
  return -EIO;
 }
 if (read) {
  if (i2c_read(0x78) != 4) return -EIO;
  *val = 0;
  for (int i = 0; i < 4; i++) *val = (*val << 8) | (i2c_read(0x10) & 255);
 }
 i2c_read(0x60);
 return 0;
}
struct amp_setting { u32 reg, mask, value, delay, type; };
#include "lya-speaker-amp.inc"
static int amp_sequence(u8 addr, const struct amp_setting *seq, size_t count)
{
 int ret;
 for (size_t i = 0; i < count; i++) {
  u32 value = seq[i].value;
  if (seq[i].type) { if (seq[i].delay) msleep(seq[i].delay); continue; }
  /* VOICE_POWER_ON_R matches POWER_ON_L except gain and right slot setup. */
  if (addr == RECEIVER_ADDR && seq == amp_on_l) {
   switch (seq[i].reg) {
   case 0x6c04: value = 0x193; break;
   case 0x481c: value = 0x10003; break;
   case 0x482c: value = 1; break;
   }
  }
  if (seq[i].mask != 0xffffffff) {
   ret = amp_xfer(addr, seq[i].reg, &value, true);
   if (ret) return ret;
   value = (value & ~seq[i].mask) | (seq[i].value & seq[i].mask);
  }
  ret = amp_xfer(addr, seq[i].reg, &value, false);
  if (ret) return ret;
  if (seq[i].delay) msleep(seq[i].delay);
 }
 return 0;
}
/* DMA completion alone does not establish that the amplifier can play. */
static void speaker_status(u8 addr, const char *phase)
{
 const char *output = addr == RECEIVER_ADDR ? "receiver" : "speaker";
 static const u32 regs[] = {
  0x2014, 0x2018, 0x2024, 0x2c04, 0x4800, 0x4808,
  0x4818, 0x481c, 0x482c, 0x483c, 0x4c00, 0x6000,
  0xd00020, 0xd00024, 0xd00028, 0xd0002c,
 };
 for (size_t i = 0; i < ARRAY_SIZE(regs); i++) {
  u32 value = 0;
  int ret = amp_xfer(addr, regs[i], &value, true);
  dev_info(sp.dev, "%s %s amp[%08x]=%08x ret=%d\n",
   output, phase, regs[i], value, ret);
 }
}
static int codec_start(void)
{
 u8 mclk;
 u32 bias, pll;
 u32 vref = 3 << HI6403_VREFSEL_BIT;
 int ret = spmi_ext_register_readl(sp.pmic, 0x42, &mclk, 1);
 if (ret) return ret;
 dev_info(sp.dev, "codec MCLK gate before=%02x\n", mclk);
 mclk |= 1;
 ret = spmi_ext_register_writel(sp.pmic, 0x42, &mclk, 1);
 if (ret) return ret;
 ret = spmi_ext_register_readl(sp.pmic, 0x42, &mclk, 1);
 if (ret || !(mclk & 1)) return ret ?: -EIO;
 usleep_range(1000, 1500);
 u32 id = codec_read(HI64xx_VERSION_REG);
 dev_info(sp.dev, "codec version=%02x PLL=%02x\n", id, codec_read(HI6403_PLL_STATUS_REG));
 if (id != HI6403_VERSION_VALUE) return -ENODEV;
 dev_info(sp.dev, "codec analogue isolation before=%02x PLL cfg1 before=%02x\n",
  codec_read(HI6403_ANALOG_REG97), codec_read(HI6403_MAIN1_PLL_CFG_REG1));
 /* Release the analogue 1.8/3.3-V isolation before requesting the PLL. */
 codec_bits(HI6403_ANALOG_REG97, 3 << HI6403_ISO_A33_BIT, 3 << HI6403_ISO_A33_BIT);
 /* Configure the codec SSI/SLIMbus pad and register clocks before PLL
  * startup, as init_chip does before the resource manager requests it. */
 codec_write(HI6403_SSI_DATA_IOSHARE_REG, 1);
 codec_write(HI6403_SSI_DATA_IOS_IOM_CTRL, 0x109);
 codec_write(HI6403_IRQ_IOSHARE_REG, BIT(HI6403_IRQ_EN_BIT));
 codec_write(HI6403_IRQN_IOCONFIG_REG, 0x84);
 codec_write(HI6403_AUDIO_CLK_CFG_REG, 3);
 codec_write(HI6403_PATH_CLK_SEL_REG, 0);
 codec_bits(HI6403_S1_DSPIF_CONTROL_REG, 0xc0, 0xc0);
 codec_bits(HI6403_S4_DSPIF_CONTROL_REG, 0xc0, 0xc0);
 codec_write(HI6403_S1_PGA_IL_GAIN_CFG_REG, 0);
 codec_write(HI6403_S1_PGA_IR_GAIN_CFG_REG, 0);
 codec_write(HI6403_I2S4_SYNC_IOSHARE_REG, BIT(HI6403_I2S4_SYNC_EN_BIT));
 codec_write(HI6403_I2S4_CLK_IOSHARE_REG, BIT(HI6403_I2S4_CLK_EN_BIT));
 codec_write(HI6403_I2S4_SDO_IOSHARE_REG, BIT(HI6403_I2S4_SDO_EN_BIT));
 codec_bits(HI6403_I2S4_SDO_IOCONFIG_REG, BIT(HI6403_I2S_SDO_INPUT_EN_BIT) | BIT(HI6403_I2S_SDO_OUTPUT_EN_BIT), BIT(HI6403_I2S_SDO_OUTPUT_EN_BIT));
 codec_bits(HI6403_SPK_CLK_IOCONFIG_REG, BIT(6), 0);
 codec_write(HI6403_DIG_PGA_FADE_MODE_CFG_REG, 0xf3);
 codec_bits(HI6403_CODEC_DPCLK_REG, BIT(HI6403_CODEC_DPCLK_BIT), BIT(HI6403_CODEC_DPCLK_BIT));
 codec_write(HI6403_I2S1_SYNC_IOSHARE_REG, BIT(HI6403_SLIM_DATA_EN_BIT));
 codec_write(HI6403_I2S1_CLK_IOSHARE_REG, BIT(HI6403_SLIM_CLK_EN_BIT));
 codec_write(HI6403_SLIM_CLK_DIV_REG, 0x53);
 codec_write(HI6403_CFG_CLK_CTRL, 3);
 codec_write(HI6403_SLIM_CTRL3, 0xbf);
 codec_bits(HI6403_SLIM_CLK_IOCONFIG_REG, (3 << HI6403_SLIM_SCHMITT_BIT) | BIT(HI6403_IOSHARE_PIN_PD) | (7 << HI6403_SLIM_CLK_IO_CURRENT_BIT),
   (1 << HI6403_SLIM_SCHMITT_BIT) | (2 << HI6403_SLIM_CLK_IO_CURRENT_BIT));
 codec_bits(HI6403_SLIM_DATA_IOCONFIG_REG, BIT(HI6403_IOSHARE_PIN_PD) | (7 << HI6403_SLIM_DATA_IO_CURRENT_BIT), 2 << HI6403_SLIM_DATA_IO_CURRENT_BIT);
 codec_bits(HI6403_S1_CLK_CFG_REG0, 7, 4);
 codec_write(HI6403_S1_CLK_CFG_REG1, 0x44);
 codec_write(HI6403_SLIM0_CLK_CFG_REG, 0x44);
 codec_write(HI6403_I2S_SLIM_SEL_REG, 0x33);
 /* Clear S4_TX_CLK_SEL for the native bypass. The vendor's 0x70 leaves
  * CS35L36 PLL-unlocked on this path despite successful SLIMbus DMA;
  * 0x30 clears that fault without changing word length or sample rate. */
 codec_write(HI6403_S4_CFG_REG_H, 0x30);
 codec_write(HI6403_S4_CLK_CFG_REG1, 0x44);
 codec_write(HI6403_S4_CLK_CFG_REG, 0x04);
 codec_bits(HI6403_S4_CFG_REG, BIT(HI6403_S4_RX_EN_BIT) | BIT(HI6403_S4_TX_EN_BIT),
   0);
 codec_bits(HI6403_S1_PORT_CLKEN_REG, BIT(HI6403_S1_IL_PGA_CLKEN_BIT) | BIT(HI6403_S1_IR_PGA_CLKEN_BIT),
   BIT(HI6403_S1_IL_PGA_CLKEN_BIT) | BIT(HI6403_S1_IR_PGA_CLKEN_BIT));
 /* Direct S1L/R -> M1L/R -> S4: no silent DSP IF8 output. */
 codec_bits(HI6403_M1_MUX_SEL, (7 << HI6403_M1L_MUX_BIT) | (7 << HI6403_M1R_MUX_BIT),
   (4 << HI6403_M1L_MUX_BIT) | (4 << HI6403_M1R_MUX_BIT));
 /* Huawei selects resistor bias only on EC revision bit0; earlier silicon
  * requires bandgap bias. Both EMUI9 and HarmonyOS4 agree. */
 /* main_pll_init() in HarmonyOS4; shared analogue bias/track setup. */
 codec_write(HI6403_ANALOG_REG196, 0x24);
 codec_write(HI6403_ANALOG_REG197, 0xc0);
 codec_write(HI6403_ANALOG_REG198, 0x88);
 codec_bits(HI6403_ANALOG_REG195, BIT(HI6403_PLL_IBIAS_GEN_BIT), 0);
 bias = codec_read(HI6403_ANALOG_REG0);
 codec_sequence_write(HI6403_ANALOG_REG0, &bias, BIT(HI6403_VREF_FAST_BIT), BIT(HI6403_VREF_FAST_BIT));
 codec_sequence_write(HI6403_ANALOG_REG0, &bias, vref, vref);
 if (codec_read(HI6403_EC_VERSION_REG) & 1) {
  msleep(30);
  codec_sequence_write(HI6403_ANALOG_REG0, &bias, BIT(HI6403_VREF_FAST_BIT), 0);
  codec_sequence_write(HI6403_ANALOG_REG0, &bias, vref, 1 << HI6403_VREFSEL_BIT);
 } else {
  usleep_range(10000, 11000);
  codec_sequence_write(HI6403_ANALOG_REG0, &bias, BIT(HI6403_VREF_FAST_BIT), 0);
  codec_sequence_write(HI6403_ANALOG_REG0, &bias, 0x61, 1);
 }
 codec_sequence_write(HI6403_ANALOG_REG0, &bias, BIT(HI6403_IBIAS_PD_BIT), 0);
 codec_bits(HI6403_AUDIO_CLK_CFG_REG, 3, 3);
 dev_info(sp.dev, "codec EC=%02x bias=%02x PLL bias=%02x\n", codec_read(HI6403_EC_VERSION_REG),
  codec_read(HI6403_ANALOG_REG0), codec_read(HI6403_ANALOG_REG195));
#include "lya-speaker-pll.inc"
 /* Shared PLL initialization also configures the idle MAD PLL. */
	codec_write(HI6403_MAD_PLL_CFG_REG10, 0x7);
	codec_write(HI6403_MAD_PLL_WORD_REG1, 0xBB);
	codec_write(HI6403_MAD_PLL_WORF_REG2, 0x80);
	codec_write(HI6403_MAD_PLL_CFG_REG1, 0xC7);
	codec_write(HI6403_MAD_PLL_CFG_REG2, 0x6);
	codec_write(HI6403_MAD_PLL_CFG_REG3, 0xC0);
	codec_write(HI6403_MAD_PLL_CFG_REG4, 0x18);
	codec_write(HI6403_MAD_PLL_CFG_REG5, 0x40);
	codec_write(HI6403_MAD_PLL_LOCK_CFG_REG, 0x40);
 codec_bits(HI6403_PLL_LOCK_CFG_REG, BIT(HI6403_PLL_LOCK_CLR_BIT) | BIT(HI6403_PLL_LOCK_CHECK_BIT), BIT(HI6403_PLL_LOCK_CLR_BIT) | BIT(HI6403_PLL_LOCK_CHECK_BIT));
 /* Preserve the separate Huawei transactions: RUN_START, PD, RST,
  * ISO18 then ISO12. Do not combine the power/reset/isolation edges. */
 pll = codec_read(HI6403_MAIN1_PLL_CFG_REG1);
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_PLL_PD_BIT), BIT(HI6403_MAIN1_PLL_PD_BIT));
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_ISO_18_BIT), 0);
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_ISO_12_BIT), 0);
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_PLL_RST_BIT), 0);
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_PLL_RUN_START_BIT), 0);
 usleep_range(5000, 5100);
 codec_write(HI6403_CFG_CLK_CTRL, 3);
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_PLL_RUN_START_BIT), BIT(HI6403_MAIN1_PLL_RUN_START_BIT));
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_PLL_PD_BIT), 0);
 udelay(20);
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_PLL_RST_BIT), BIT(HI6403_MAIN1_PLL_RST_BIT));
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_ISO_18_BIT), BIT(HI6403_MAIN1_ISO_18_BIT));
 codec_sequence_write(HI6403_MAIN1_PLL_CFG_REG1, &pll, BIT(HI6403_MAIN1_ISO_12_BIT), BIT(HI6403_MAIN1_ISO_12_BIT));
 for (int i = 0; i < 10; i++) {
  if (codec_read(HI6403_PLL_STATUS_REG) & BIT(HI6403_PLL48K_LOCK_BIT)) goto locked;
  usleep_range(200, 300);
 }
 for (u32 reg = HI6403_MAIN1_PLL_CFG_REG1; reg <= HI6403_MAIN1_PLL_PHASE_CFG_REG; reg++)
  dev_info(sp.dev, "PLL register %04x=%02x\n", reg, codec_read(reg));
 dev_err(sp.dev, "PLL failed status=%02x cfg1=%02x bias=%02x audio_clk=%02x\n",
   codec_read(HI6403_PLL_STATUS_REG), codec_read(HI6403_MAIN1_PLL_CFG_REG1),
   codec_read(HI6403_ANALOG_REG0), codec_read(HI6403_AUDIO_CLK_CFG_REG));
 return -ETIMEDOUT;
locked:
 return 0;
}
static void dma_stop(unsigned int first)
{
 writel(0, sp.dma + 0x81c + first * 0x40);
 writel(0, sp.dma + 0x81c + (first + 1) * 0x40);
}
static void mute(u8 addr)
{
 u32 v = 0;
 amp_xfer(addr, 0x2014, &v, false);
}
static void speaker_reset(void)
{
 /* Installed smartpa@50: GPIO30.5, sequence <1 1 0 1>.
  * Board reset polarity is carried by that sequence, not inferred from
  * the amplifier's logical RESET pin name. Preserve every other GPIO. */
 writel(BIT(15), sp.sctrl + 0x1b0);
 writel(0, sp.ioc + 0xb4);
 writel(0, sp.ioc + 0x8e0);
 dev_info(sp.dev, "speaker reset before dir=%02x value=%02x\n",
  readl(sp.speaker_gpio + 0x400), readl(sp.speaker_gpio + (BIT(5) << 2)));
 writel(BIT(5), sp.speaker_gpio + (BIT(5) << 2));
 writel(readl(sp.speaker_gpio + 0x400) | BIT(5), sp.speaker_gpio + 0x400);
 msleep(1);
 writel(0, sp.speaker_gpio + (BIT(5) << 2));
 msleep(1);
}
static void amp_pins(void)
{
 /* I2C4 default pinctrl: GPIO29/30 alternate1, 4-mA drive. */
 writel(1, sp.ioc_main + 0x40);
 writel(1, sp.ioc_main + 0x44);
 writel(0x10, sp.ioc_main + 0x844);
 writel(0x10, sp.ioc_main + 0x848);
}
static int prepare_codec(void)
{
 struct arm_smccc_res res;
 int ret;

 /* A previous stream may have left the codec SSI page cache valid only
  * until the next power/reset sequence. */
 ssi_selected_page = ~0U;
 writel(BIT(26) | BIT(27), sp.crg + 0x20);
 writel(BIT(27), sp.crg + 0x7c);
 writel(BIT(4) | BIT(6), sp.sctrl + 0x170);
 arm_smccc_smc(0xc500fff0, 12, 1, 0, 0, 0, 0, 0, &res);
 dev_info(sp.dev, "ASP firmware power=%lx sctrl clock=%08x\n", res.a0, readl(sp.sctrl + 0x178));
 if (res.a0) return -EIO;
 /* Board SLIMbus pad drive, preserving other pins. */
 writel(1, sp.ioc + 0x34);
 writel(1, sp.ioc + 0x38);
 writel(0xa8, sp.ioc + 0x85c);
 writel(0xa3, sp.ioc + 0x860);
 /* Only audio blocks, not the DSP or USB H2X reset. */
 writel(BIT(14) | BIT(13) | BIT(8), sp.asp + 4);
 writel(0x1030800, sp.asp + 0xc);
 writel(0x0fff0fff, sp.asp + 0x5c);
 writel(readl(sp.asp + 0x1c) | 0x184, sp.asp + 0x1c);
 writel(0xf28fe9, sp.asp + 0x20); /* 24.576 MHz from 415 MHz */
 writel(0x700060, sp.asp + 0x38);
 writel(0xaaaa, sp.asp + 0x1b8);
 writel(readl(sp.asp + 0x68) | BIT(3), sp.asp + 0x68);
 ret = codec_start();
 if (ret) return ret;
 if (!sp.bus_started) { ret = bus_start(); if (ret) return ret; }
 return bus_framer(true);
}

static int prepare_playback(void)
{
 u32 value = 0;
 int ret;

 ret = bus_tracks(true, sp.recording);
 if (ret) return ret;
 /* Start the serial port only after the codec PLL and SLIMbus clocks. */
 codec_bits(HI6403_S4_CLK_CFG_REG, BIT(HI6403_S4_CLKEN_BIT), BIT(HI6403_S4_CLKEN_BIT));
 codec_bits(HI6403_S4_CFG_REG, 3, 3);
 amp_pins();
 speaker_reset();
 ret = amp_xfer(SPEAKER_ADDR, 0, &value, true);
 dev_info(sp.dev, "speaker amp ID=%08x ret=%d\n", value, ret);
 if (ret || value != 0x35a36) return ret ?: -ENODEV;
 ret = amp_sequence(SPEAKER_ADDR, amp_init_l, ARRAY_SIZE(amp_init_l));
 if (ret) return ret;
 ret = amp_sequence(SPEAKER_ADDR, amp_on_l, ARRAY_SIZE(amp_on_l));
 if (ret) { mute(SPEAKER_ADDR); return ret; }
 /* CS35L36 main_amp_event waits 2 ms before checking INT4_RAW_STATUS.
  * Refuse a silent transfer when the amplifier cannot lock to I2S. */
 usleep_range(2000, 2500);
 ret = amp_xfer(SPEAKER_ADDR, 0xd0002c, &value, true);
 if (ret || (value & BIT(13))) {
  dev_warn(sp.dev, "speaker amplifier PLL not locked status=%08x ret=%d\n", value, ret);
  mute(SPEAKER_ADDR);
  return ret ?: -EAGAIN;
 }
 speaker_status(SPEAKER_ADDR, "prepared");
 return 0;
}
static void idle_codec(void)
{
 if (sp.playing || sp.recording || sp.voice_active)
  return;
 if (sp.bus_started)
  bus_framer(false);
 pm_relax(sp.dev);
}

static int speaker_open(struct inode *inode, struct file *file)
{
 bool s3 = file->private_data == &sp.receiver_s3_misc;
 bool receiver = s3 || file->private_data == &sp.receiver_misc;
 int ret;

 if (!audio_endpoint_allowed(receiver))
  return -EPERM;
 mutex_lock(&audio_lock);
 if (sp.playing || sp.voice_active || (receiver && sp.recording)) {
  ret = -EBUSY;
  goto unlock;
 }
 if (!sp.recording) {
  pm_stay_awake(sp.dev);
  ret = prepare_codec();
  if (ret)
   goto failed;
 }
 ret = receiver ? voice_pcm_test_prepare(s3) : prepare_playback();
 if (ret == -EAGAIN && !sp.recording && !receiver) {
  /* The cold amplifier retry has to release the codec framer first. */
  ret = bus_tracks(false, false);
  if (!ret)
   ret = bus_framer(false);
  if (!ret) {
   usleep_range(2000, 2500);
   ret = prepare_codec();
  }
  if (!ret)
   ret = prepare_playback();
 }
 if (ret)
  goto failed;
 sp.play_receiver = receiver;
 sp.play_s3 = s3;
 WRITE_ONCE(sp.playing, true);
 sp.frames = 0;
 goto unlock;

failed:
 if (sp.play_track)
  bus_tracks(false, sp.recording);
 idle_codec();
 dev_err(sp.dev, "speaker prepare failed: %d\n", ret);
unlock:
 mutex_unlock(&audio_lock);
 return ret == -EAGAIN ? -EIO : ret;
}
static ssize_t speaker_write(struct file *f, const char __user *data, size_t bytes, loff_t *pos)
{
 static s16 input[2048];
 u32 state;
 unsigned int volume = READ_ONCE(volume_basis_points);
 size_t frames = min(bytes / 4, (size_t)1024);
 unsigned int first, mask, port;
 int ret;
 if (!frames || bytes % 4) return -EINVAL;
 mutex_lock(&audio_lock);
 first = sp.play_s3 ? 1 : 5;
 port = sp.play_s3 ? 8 : 0;
 mask = BIT(first) | BIT(first + 1);
 if (sp.play_receiver)
  volume = min(volume, 2000U);
 if (copy_from_user(input, data, frames * 4)) {
  mutex_unlock(&audio_lock);
  return -EFAULT;
 }
 /* The ASP FIFO takes the 24-bit SLIMbus payload from bits31:8. Put S16
  * in bits31:16, then scale with wide arithmetic to preserve signed samples.
  * Right-justified S24 was 48 dB below the intended speaker level. */
 for (size_t i = 0; i < frames; i++) {
  sp.samples[i] = (s64)input[i * 2] * 65536 * volume / 10000;
  sp.samples[1024 + i] = (s64)input[i * 2 + 1] * 65536 * volume / 10000;
 }
 dma_wmb();
 for (unsigned int i = 0; i < 2; i++) {
  unsigned int ch = first + i;
  u32 off = 0x800 + ch * 0x40;
  writel(0, sp.dma + off + 0x1c);
  for (int r = 0x600; r <= 0x620; r += 8) writel(BIT(ch), sp.dma + r);
  writel(0, sp.dma + off);
  writel(frames * 4, sp.dma + off + 0x10);
  writel(lower_32_bits(sp.samples_dma) + i * 4096, sp.dma + off + 0x14);
  writel(0xe8051000 + (port + i) * 0x40, sp.dma + off + 0x18);
 }
 writel(0x83322007 + port * 0x10, sp.dma + 0x81c + first * 0x40);
 writel(0x83322017 + port * 0x10, sp.dma + 0x81c + (first + 1) * 0x40);
 ret = readl_poll_timeout(sp.dma + 0x600, state, (state & mask) == mask, 100, 100000);
 if (ret || READ_ONCE(sp.bus_fault) ||
     ((readl(sp.dma + 0x610) | readl(sp.dma + 0x618) | readl(sp.dma + 0x620)) & mask)) {
  dev_err(sp.dev, "speaker DMA failed ret=%d channels=%08x errors=%08x/%08x/%08x frames=%llu\n",
   ret, state, readl(sp.dma+0x610), readl(sp.dma+0x618), readl(sp.dma+0x620), sp.frames);
  dma_stop(first);
  mute(sp.play_receiver ? RECEIVER_ADDR : SPEAKER_ADDR);
  ret = -EIO;
 } else {
  sp.frames += frames;
  ret = frames * 4;
 }
 mutex_unlock(&audio_lock);
 return ret;
}
static int speaker_release(struct inode *inode, struct file *file)
{
 mutex_lock(&audio_lock);
 speaker_status(sp.play_receiver ? RECEIVER_ADDR : SPEAKER_ADDR, "finished");
 dma_stop(sp.play_s3 ? 1 : 5);
 if (sp.play_receiver) {
  voice_pcm_test_finish(sp.play_s3);
 } else {
  mute(SPEAKER_ADDR);
  bus_tracks(false, sp.recording);
 }
 WRITE_ONCE(sp.playing, false);
 idle_codec();
 dev_info(sp.dev, "speaker finished frames=%llu bus_fault=%u\n", sp.frames, READ_ONCE(sp.bus_fault));
 mutex_unlock(&audio_lock);
 return 0;
}
static const struct file_operations speaker_ops = { .owner = THIS_MODULE,
 .open = speaker_open, .write = speaker_write, .release = speaker_release };
#include "lya-microphone.inc"
#include "lya-hifi-voice.inc"

static int speaker_probe(struct platform_device *pdev)
{
 struct device_node *np;
 int ret;

 sp.dev = &pdev->dev;
 np = of_parse_phandle(pdev->dev.of_node, "hisilicon,pmic", 0);
 if (!np) return -EINVAL;
 sp.pmic = spmi_find_device_by_of_node(np);
 of_node_put(np);
 if (!sp.pmic) return -EPROBE_DEFER;
 bus_irq_number = platform_get_irq(pdev, 0);
 if (bus_irq_number < 0) return bus_irq_number;
 sp.asp = devm_ioremap(sp.dev, 0xe804e000, 0x4000);
 sp.ssi = devm_ioremap(sp.dev, 0xe82b9000, 0x800);
 sp.dma = devm_ioremap(sp.dev, 0xe804b000, 0x1000);
 sp.sctrl = devm_ioremap(sp.dev, 0xfff0a000, 0x1000);
 sp.crg = devm_ioremap(sp.dev, 0xfff35000, 0x1000);
 sp.ioc = devm_ioremap(sp.dev, 0xfff11000, 0x1000);
 sp.ioc_main = devm_ioremap(sp.dev, 0xe896c000, 0x1000);
 sp.speaker_gpio = devm_ioremap(sp.dev, 0xfff2b000, 0x1000);
 if (!sp.asp || !sp.ssi || !sp.dma || !sp.sctrl || !sp.crg || !sp.ioc || !sp.ioc_main || !sp.speaker_gpio) return -ENOMEM;
 if (dma_set_mask_and_coherent(sp.dev, DMA_BIT_MASK(32))) return -EIO;
 sp.samples = dmam_alloc_coherent(sp.dev, 8192, &sp.samples_dma, GFP_KERNEL);
 if (!sp.samples) return -ENOMEM;
 device_init_wakeup(sp.dev, true);
 sp.misc = (struct miscdevice){ .minor = MISC_DYNAMIC_MINOR, .name = "lya-speaker", .fops = &speaker_ops, .mode = 0600, .parent = sp.dev };
 ret = microphone_alloc();
 if (ret)
  return ret;
 ret = hifi_voice_probe(sp.dev);
 if (ret)
  return ret;
 ret = misc_register(&sp.misc);
 if (ret)
  return ret;
 sp.mic_misc = (struct miscdevice) {
  .minor = MISC_DYNAMIC_MINOR, .name = "lya-microphone",
  .fops = &microphone_ops, .mode = 0600, .parent = sp.dev,
 };
 ret = misc_register(&sp.mic_misc);
 if (!ret) {
  if (!hifi_voice.mailbox)
   return 0;
  ret = misc_register(&hifi_voice.misc);
  if (!ret) {
   sp.receiver_misc = (struct miscdevice) {
    .minor = MISC_DYNAMIC_MINOR, .name = "lya-receiver-test",
    .fops = &speaker_ops, .mode = 0600, .parent = sp.dev,
   };
   ret = misc_register(&sp.receiver_misc);
   if (!ret) {
    sp.receiver_s3_misc = (struct miscdevice) {
     .minor = MISC_DYNAMIC_MINOR, .name = "lya-receiver-s3-test",
     .fops = &speaker_ops, .mode = 0600, .parent = sp.dev,
    };
    ret = misc_register(&sp.receiver_s3_misc);
    if (!ret)
     return 0;
    misc_deregister(&sp.receiver_misc);
   }
   misc_deregister(&hifi_voice.misc);
  }
  misc_deregister(&sp.mic_misc);
 }
 misc_deregister(&sp.misc);
 return ret;
}
static const struct of_device_id speaker_match[] = {
 { .compatible = "huawei,lya-speaker" }, {}
};
static struct platform_driver speaker_driver = {
 .driver = { .name = "lya-speaker", .of_match_table = speaker_match,
             .suppress_bind_attrs = true },
 .probe = speaker_probe
};
builtin_platform_driver(speaker_driver);
