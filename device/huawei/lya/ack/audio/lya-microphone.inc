/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by lya-speaker.c to share its codec, bus and wake source. */

#define MIC_CHANNELS 2
#define MIC_PERIOD_FRAMES 256
#define MIC_PERIODS 64
#define MIC_RING_FRAMES (MIC_PERIOD_FRAMES * MIC_PERIODS)
#define MIC_PERIOD_BYTES (MIC_PERIOD_FRAMES * sizeof(u32))
#define MIC_RING_BYTES (MIC_RING_FRAMES * sizeof(u32))
#define MIC_DMA_FIRST 7
#define MIC_DMA_MASK (BIT(MIC_DMA_FIRST) | BIT(MIC_DMA_FIRST + 1))
#define MIC_DMA_REGS(ch) (0x800 + (ch) * 0x40)
#define MIC_DMA_CONFIG(i) (0x43322027 + (i) * 0x10)
#define MIC_BIAS_MASK (BIT(HI6403_MIC3_PD_BIT) | BIT(HI6403_MIC4_PD_BIT))
#define MIC_DISCHARGE_MASK (BIT(HI6403_MIC3_DISCHG_EN_BIT) | BIT(HI6403_MIC4_DISCHG_EN_BIT))
#define MIC_ADC_CLK_MASK (BIT(HI6403_ADC0L_CLKEN_BIT) | BIT(HI6403_ADC0R_CLKEN_BIT))
#define MIC_PGA_CLK_MASK (BIT(HI6403_ADC0L_PGA_CLKEN_BIT) | BIT(HI6403_ADC0R_PGA_CLKEN_BIT))
#define MIC_UP_CLK_MASK (BIT(HI6403_SLIM_UP_CLKEN_1_BIT) | BIT(HI6403_SLIM_UP_CLKEN_2_BIT))
#define MIC_UNUSED_ADC_PD (BIT(HI6403_ADC0L_PD_BIT) | BIT(HI6403_ADC0R_PD_BIT))
#define MIC_LINE_ADC_PD (BIT(HI6403_ADC1L_PD_BIT) | BIT(HI6403_ADC1R_PD_BIT))
#define MIC_LINE_PD_MASK (BIT(HI6403_LINEINL_PGA_PD_BIT) | BIT(HI6403_LINEINR_PGA_PD_BIT))
#define MIC_LINE_MUTE_MASK (BIT(HI6403_LINEINL_MUTE1_BIT) | BIT(HI6403_LINEINR_MUTE1_BIT))

struct mic_dma_lli {
 __le32 next;
 __le32 reserved[3];
 __le32 count, source, dest, config;
} __aligned(32);

static struct {
 struct mic_dma_lli (*lli)[MIC_PERIODS];
 dma_addr_t lli_dma, ring_dma;
 u32 (*ring)[MIC_RING_FRAMES];
 unsigned int producer[MIC_CHANNELS];
 unsigned int hw_period[MIC_CHANNELS];
 unsigned int consumed, offset;
 unsigned int peak[MIC_CHANNELS];
 u32 sample_bits[MIC_CHANNELS];
 ktime_t last_sample;
} mic;

static void microphone_power_on(void)
{
 /* Installed media-main-mic: MIC4 -> LINEINR -> ADC0L -> U1,
  *                     and MIC3 -> LINEINL -> ADC0R -> U2. */
 codec_write(HI6403_MIC_3_4_CONFIG_REG, 0xbb);
 /* Match the stock analogue chopper initialization. The line-in
  * chopper stays in circuit while the PGAs are powered. */
 codec_bits(HI6403_ANALOG_REG13, 3 << HI6403_DAC_CHOP_CLK_SEL_BIT, 0);
 codec_bits(HI6403_ANALOG_REG14, 0x3f << HI6403_CHOPPER_BIT, 0x3f << HI6403_CHOPPER_BIT);
 codec_bits(HI6403_ANALOG_REG15, BIT(HI6403_LI_CHOP_BPS_BIT) | BIT(HI6403_POP_CLK_PD_BIT), 0);
 codec_write(HI6403_ANALOG_REG30, 0x38);
 codec_write(HI6403_ANALOG_REG32, 0x38);
 codec_write(HI6403_ANALOG_REG33, 0x38);
 codec_write(HI6403_ANALOG_REG35, 0x38);
 codec_bits(HI6403_ANALOG_REG093, MIC_DISCHARGE_MASK, 0);
 codec_bits(HI6403_ANALOG_REG089, MIC_BIAS_MASK, 0);
 /* The stock LYA capture mixer selects gain 0xf for MIC3 and MIC4. */
 codec_bits(HI6403_ANALOG_REG20, GENMASK(7, 1),
            (3 << HI6403_LINEINL_SEL_BIT) | (0xf << HI6403_LINEINL_PGA_GAIN_BIT));
 codec_bits(HI6403_ANALOG_REG21, GENMASK(7, 1),
            (3 << HI6403_LINEINR_SEL_BIT) | (0xf << HI6403_LINEINR_PGA_GAIN_BIT));
 codec_bits(HI6403_ANALOG_REG1, MIC_LINE_PD_MASK, 0);
 codec_bits(HI6403_ANALOG_REG24, MIC_LINE_MUTE_MASK, 0);
 codec_bits(HI6403_ANALOG_REG20, BIT(HI6403_LINEINL_MUTE2_BIT), 0);
 codec_bits(HI6403_ANALOG_REG21, BIT(HI6403_LINEINR_MUTE2_BIT), 0);
 /* The ADC0 mux names are digital. LINEINL/R use the analogue ADC1
  * blocks, as shown by HI6403's LINEIN PGA power events. */
 codec_bits(HI6403_ANALOG_REG1, MIC_UNUSED_ADC_PD | MIC_LINE_ADC_PD, MIC_UNUSED_ADC_PD);
 /* Both Huawei init sequences set the ADC source in addition to
  * selecting the per-channel ADC0 analogue mux. */
 codec_write(HI6403_ADC_SOURCE_SEL, 0x1f);
 codec_write(HI6403_ADC0_MUX_SEL, (2 << HI6403_ADCR0_MUX_BIT) | (3 << HI6403_ADCL0_MUX_BIT));
 codec_write(HI6403_ADC0L_05PGA_GAIN_REG, 0x78);
 codec_write(HI6403_ADC0R_05PGA_GAIN_REG, 0x78);
 codec_write(HI6403_PGA_BYPASS_REG0, 0x33);
 codec_write(HI6403_PGA_BYPASS_REG1, 0x30);
 codec_write(HI6403_PGA_BYPASS_REG2, 0);
 codec_bits(HI6403_DIG_CLK_CFG_REG09, MIC_ADC_CLK_MASK, MIC_ADC_CLK_MASK);
 codec_bits(HI6403_DIG_CLK_CFG_REG06, MIC_PGA_CLK_MASK, MIC_PGA_CLK_MASK);
 codec_write(HI6403_SLIM3_CLK_CFG_REG, 0x44);
 /* Both muxes use selector 0 for their respective ADC0 channel. */
 codec_write(HI6403_MIC12_MUX_SEL, 0);
 /* Clear the two uplink SRC FIFOs before enabling U1/U2, as in HI6403
  * and DA combine v3 initialization. */
 codec_write(HI6403_MIC1_SRCDN_CTRL, BIT(3));
 codec_write(HI6403_MIC1_SRCDN_CTRL, 0);
 codec_write(HI6403_MIC2_SRCDN_CTRL, BIT(3));
 codec_write(HI6403_MIC2_SRCDN_CTRL, 0);
 codec_bits(HI6403_SLIM_UP_EN2, BIT(HI6403_SLIMBUS_UP12_DATA_SEL), 0);
 codec_bits(HI6403_SLIM_UP_CLKEN_REG, MIC_UP_CLK_MASK, MIC_UP_CLK_MASK);
 msleep(10);
}

static void microphone_power_off(void)
{
 codec_bits(HI6403_SLIM_UP_CLKEN_REG, MIC_UP_CLK_MASK, 0);
 codec_bits(HI6403_SLIM_UP_EN2, BIT(HI6403_SLIMBUS_UP12_DATA_SEL), BIT(HI6403_SLIMBUS_UP12_DATA_SEL));
 codec_bits(HI6403_DIG_CLK_CFG_REG06, MIC_PGA_CLK_MASK, 0);
 codec_bits(HI6403_DIG_CLK_CFG_REG09, MIC_ADC_CLK_MASK, 0);
 codec_bits(HI6403_ANALOG_REG1, MIC_LINE_ADC_PD, MIC_LINE_ADC_PD);
 codec_bits(HI6403_ANALOG_REG20, BIT(HI6403_LINEINL_MUTE2_BIT), BIT(HI6403_LINEINL_MUTE2_BIT));
 codec_bits(HI6403_ANALOG_REG21, BIT(HI6403_LINEINR_MUTE2_BIT), BIT(HI6403_LINEINR_MUTE2_BIT));
 codec_bits(HI6403_ANALOG_REG24, MIC_LINE_MUTE_MASK, MIC_LINE_MUTE_MASK);
 codec_bits(HI6403_ANALOG_REG1, MIC_LINE_PD_MASK, MIC_LINE_PD_MASK);
 codec_bits(HI6403_ANALOG_REG089, MIC_BIAS_MASK, MIC_BIAS_MASK);
 codec_bits(HI6403_ANALOG_REG093, MIC_DISCHARGE_MASK, MIC_DISCHARGE_MASK);
 msleep(10);
 codec_bits(HI6403_ANALOG_REG093, MIC_DISCHARGE_MASK, 0);
}

static void microphone_dma_start(void)
{
 for (int i = 0; i < MIC_CHANNELS; i++) {
  void __iomem *regs = sp.dma + MIC_DMA_REGS(MIC_DMA_FIRST + i);
  u32 fifo = 0xe8051080 + i * 0x40;
  u32 ring = lower_32_bits(mic.ring_dma + i * MIC_RING_BYTES);
  u32 lli = lower_32_bits(mic.lli_dma + i * sizeof(*mic.lli));

  for (int n = 0; n < MIC_PERIODS; n++) {
   unsigned int next = (n + 1) % MIC_PERIODS;

   mic.lli[i][n] = (struct mic_dma_lli) {
    .next = cpu_to_le32((lli + next * sizeof(struct mic_dma_lli)) | 2),
    .count = cpu_to_le32(MIC_PERIOD_BYTES),
    .source = cpu_to_le32(fifo),
    .dest = cpu_to_le32(ring + n * MIC_PERIOD_BYTES),
    .config = cpu_to_le32(MIC_DMA_CONFIG(i)),
   };
  }
  dma_wmb();
  writel(0, regs + 0x1c);
  writel(0, regs + 0x04); /* No B/C address strides or C count. */
  writel(0, regs + 0x08);
  writel(0, regs + 0x0c);
  writel(le32_to_cpu(mic.lli[i][0].count), regs + 0x10);
  writel(fifo, regs + 0x14);
  writel(ring, regs + 0x18);
  writel(le32_to_cpu(mic.lli[i][0].next), regs);
  mic.hw_period[i] = 0;
  mic.producer[i] = 0;
  mic.peak[i] = 0;
  mic.sample_bits[i] = 0;
 }
 /* Poll capture position and errors without enabling AP DMA IRQs. */
 for (int reg = 0x18; reg <= 0x28; reg += 4)
  writel(readl(sp.dma + reg) & ~MIC_DMA_MASK, sp.dma + reg);
 for (int reg = 0x600; reg <= 0x620; reg += 8)
  writel(MIC_DMA_MASK, sp.dma + reg);
 mic.consumed = 0;
 mic.offset = 0;
 mic.last_sample = ktime_get();
 for (int i = 0; i < MIC_CHANNELS; i++)
  writel(MIC_DMA_CONFIG(i), sp.dma + MIC_DMA_REGS(MIC_DMA_FIRST + i) + 0x1c);
}

static void microphone_dma_stop(void)
{
 u32 state;

 for (int i = 0; i < MIC_CHANNELS; i++)
  writel(0, sp.dma + MIC_DMA_REGS(MIC_DMA_FIRST + i) + 0x1c);
 if (readl_poll_timeout(sp.dma + 0x690, state, !(state & MIC_DMA_MASK), 100, 10000))
  dev_err(sp.dev, "microphone DMA did not stop: %#x\n", state);
}

static void microphone_log_route(void)
{
 dev_info(sp.dev,
          "microphone route pd=%02x bias=%02x chop=%02x line=%02x/%02x mute=%02x adc=%02x/%02x mux=%02x source=%02x up=%02x/%02x\n",
          codec_read(HI6403_ANALOG_REG1), codec_read(HI6403_ANALOG_REG089),
          codec_read(HI6403_ANALOG_REG14), codec_read(HI6403_ANALOG_REG20),
          codec_read(HI6403_ANALOG_REG21), codec_read(HI6403_ANALOG_REG24),
          codec_read(HI6403_DIG_CLK_CFG_REG09), codec_read(HI6403_DIG_CLK_CFG_REG06),
          codec_read(HI6403_ADC0_MUX_SEL), codec_read(HI6403_ADC_SOURCE_SEL),
          codec_read(HI6403_SLIM_UP_CLKEN_REG), codec_read(HI6403_SLIM_UP_EN2));
 for (int channel = 0; channel < MIC_CHANNELS; channel++) {
  CSMI_DataPortStatus status = {};
  int port = 2 + channel;

  if (!sp.bus->getDataPortStatus(sp.bus_priv, port, &status))
   dev_info(sp.dev, "microphone port=%d active=%u sink=%u interval=%u rate=%u length=%u\n",
            port, status.active, status.sink, status.segmentInterval,
            status.presenceRate, status.dataLength);
 }
}

static int microphone_open(struct inode *inode, struct file *file)
{
 u32 state;
 int ret;

 if (!audio_endpoint_allowed(false))
  return -EPERM;
 mutex_lock(&audio_lock);
 if (sp.recording || sp.voice_active || (sp.playing && sp.play_receiver)) {
  ret = -EBUSY;
  goto unlock;
 }
 if (!sp.playing) {
  pm_stay_awake(sp.dev);
  ret = prepare_codec();
  if (ret)
   goto failed;
 }
 ret = readl_poll_timeout(sp.dma + 0x690, state, !(state & MIC_DMA_MASK), 100, 10000);
 if (ret)
  goto failed;
 microphone_power_on();
 /* Arm DMA before activating the bus source so the FIFOs can drain
  * as soon as the first samples arrive. */
 microphone_dma_start();
 ret = bus_tracks(sp.playing, true);
 if (ret) {
  microphone_dma_stop();
  bus_tracks(sp.playing, false);
  microphone_power_off();
  goto failed;
 }
 microphone_log_route();
 WRITE_ONCE(sp.recording, true);
 ret = stream_open(inode, file);
 goto unlock;

failed:
 idle_codec();
 dev_err(sp.dev, "microphone prepare failed: %d\n", ret);
unlock:
 mutex_unlock(&audio_lock);
 return ret;
}

/* The programmed destination identifies the active descriptor. Sample it
 * often enough to disambiguate wraps, and copy only completed periods. */
static int microphone_update_position(void)
{
 ktime_t now = ktime_get();
 u32 errors = readl(sp.dma + 0x610) | readl(sp.dma + 0x618) | readl(sp.dma + 0x620);

 if (READ_ONCE(sp.bus_fault) || (errors & MIC_DMA_MASK))
  return -EIO;
 if (ktime_ms_delta(now, mic.last_sample) >= 300)
  return -EPIPE; /* 64 periods at 48 kHz wrap in 341 ms. */
 for (int i = 0; i < MIC_CHANNELS; i++) {
  u32 base = lower_32_bits(mic.ring_dma + i * MIC_RING_BYTES);
  u32 offset = readl(sp.dma + MIC_DMA_REGS(MIC_DMA_FIRST + i) + 0x18) - base;
  unsigned int period;

  if (offset >= MIC_RING_BYTES || offset % MIC_PERIOD_BYTES)
   return -EIO;
  period = offset / MIC_PERIOD_BYTES;
  mic.producer[i] += (period - mic.hw_period[i]) % MIC_PERIODS;
  mic.hw_period[i] = period;
  if (mic.producer[i] - mic.consumed >= MIC_PERIODS)
   return -EPIPE;
 }
 mic.last_sample = now;
 return 0;
}

static ssize_t microphone_read(struct file *file, char __user *data, size_t bytes, loff_t *pos)
{
 s16 pcm[MIC_PERIOD_FRAMES * MIC_CHANNELS];
 const size_t frame_bytes = MIC_CHANNELS * sizeof(s16);
 ktime_t deadline;
 unsigned int offset, frames, period;
 int ret;

 if (!bytes)
  return 0;
 if (bytes % frame_bytes)
  return -EINVAL;
 if (mutex_lock_interruptible(&capture_io_lock))
  return -ERESTARTSYS;

 deadline = ktime_add_ms(ktime_get(), 100);
 do {
  ret = microphone_update_position();
  if (ret)
   goto unlock;
  if (mic.producer[0] != mic.consumed && mic.producer[1] != mic.consumed)
   break;
  if (ktime_after(ktime_get(), deadline)) {
   ret = -ETIMEDOUT;
   goto unlock;
  }
  usleep_range(200, 400);
 } while (!signal_pending(current));
 if (signal_pending(current)) {
  ret = -ERESTARTSYS;
  goto unlock;
 }

 period = mic.consumed % MIC_PERIODS;
 offset = mic.offset;
 frames = min_t(size_t, bytes / frame_bytes, MIC_PERIOD_FRAMES - offset);
 dma_rmb();
 for (unsigned int i = 0; i < frames; i++) {
  unsigned int sample = period * MIC_PERIOD_FRAMES + offset + i;

  for (int channel = 0; channel < MIC_CHANNELS; channel++) {
   u32 word = READ_ONCE(mic.ring[channel][sample]);
   s16 value = word >> 16;

   pcm[MIC_CHANNELS * i + channel] = value;
   mic.peak[channel] = max(mic.peak[channel], (unsigned int)abs((int)value));
   mic.sample_bits[channel] |= word;
  }
 }
 /* A preemption while copying could have let DMA lap the reader. */
 ret = microphone_update_position();
 if (ret)
  goto unlock;
 if (copy_to_user(data, pcm, frames * frame_bytes)) {
  ret = -EFAULT;
  goto unlock;
 }
 mic.offset += frames;
 if (mic.offset == MIC_PERIOD_FRAMES) {
  mic.offset = 0;
  mic.consumed++;
 }
 ret = frames * frame_bytes;
unlock:
 mutex_unlock(&capture_io_lock);
 return ret;
}

static int microphone_release(struct inode *inode, struct file *file)
{
 mutex_lock(&audio_lock);
 microphone_dma_stop();
 bus_tracks(sp.playing, false);
 microphone_power_off();
 /* Keep only per-stream level and packing summaries for diagnosis. */
 dev_info(sp.dev, "microphone frames=%llu peak=%u/%u bits=%08x/%08x\n",
          (u64)mic.consumed * MIC_PERIOD_FRAMES + mic.offset,
          mic.peak[0], mic.peak[1], mic.sample_bits[0], mic.sample_bits[1]);
 WRITE_ONCE(sp.recording, false);
 idle_codec();
 mutex_unlock(&audio_lock);
 return 0;
}

static const struct file_operations microphone_ops = {
 .owner = THIS_MODULE,
 .open = microphone_open,
 .read = microphone_read,
 .release = microphone_release,
};

static int microphone_alloc(void)
{
 mic.ring = dmam_alloc_coherent(sp.dev, MIC_CHANNELS * sizeof(*mic.ring),
                               &mic.ring_dma, GFP_KERNEL);
 if (!mic.ring)
  return -ENOMEM;
 mic.lli = dmam_alloc_coherent(sp.dev, MIC_CHANNELS * sizeof(*mic.lli),
                               &mic.lli_dma, GFP_KERNEL);
 return mic.lli ? 0 : -ENOMEM;
}
