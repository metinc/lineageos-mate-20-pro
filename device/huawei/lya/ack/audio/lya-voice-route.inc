/* SPDX-License-Identifier: GPL-2.0-only */
/* LYA stock 32 kHz earpiece route. The DSP owns the voice samples. */

#define HIFI_MODE_NORMAL 0
#define HIFI_MODE_IN_CALL 2
#define LYA_VOICE_SET_MUTE _IOW('L', 0x07, __u32)

static bool voice_muted = true;

static const struct voice_track {
	u8 channel;
	u8 port;
	u16 segment;
	CSMI_PresenceRate rate;
	bool uplink;
} voice_tracks[] = {
	{ 5, 8, 0x82e, CSMI_PR_32K, false },
	{ 6, 9, 0x834, CSMI_PR_32K, false },
	{ 9, 10, 0x02e, CSMI_PR_32K, true },
	{ 10, 11, 0x034, CSMI_PR_32K, true },
	{ 7, 12, 0x42e, CSMI_PR_32K, true },
	{ 8, 13, 0x434, CSMI_PR_32K, true },
	{ 12, 14, 0xc5a, CSMI_PR_48K, true },
	{ 13, 15, 0xc7a, CSMI_PR_48K, true },
	/* Stock PLAY48K in the 12.288 MHz call scene. */
	{ 1, 0, 0xc48, CSMI_PR_48K, false },
	{ 2, 1, 0xc68, CSMI_PR_48K, false },
};

/* The installed main-aux-mic and earpiece routes, including DAPM clocks. */
static const struct voice_codec_setting {
	u16 reg;
	u8 mask, value;
} voice_codec_settings[] = {
	{ HI6403_ANALOG_REG093, 0x1b, 0 },
	{ HI6403_ANALOG_REG089, 0x0f, 0 },
	{ HI6403_ANALOG_REG20, 0xff, 0xde },
	{ HI6403_ANALOG_REG21, 0xff, 0xde },
	{ HI6403_ANALOG_REG22, 0xff, 0x28 },
	{ HI6403_ANALOG_REG23, 0xff, 0x16 },
	{ HI6403_ANALOG_REG24, 0xff, 0 },
	{ HI6403_ANALOG_REG1, 0xff, 0 },
	{ HI6403_ADC_SOURCE_SEL, 0xff, 0x1f },
	{ HI6403_ADC0_MUX_SEL, 0x77, 0x13 },
	{ HI6403_ADC1_MUX_SEL, 0x77, 0x02 },
	{ HI6403_MIC12_MUX_SEL, 0x77, 0 },
	{ HI6403_MIC34_MUX_SEL, 0x77, 0x11 },
	{ HI6403_DIG_CLK_CFG_REG06, 0xc8, 0xc8 },
	{ HI6403_DIG_CLK_CFG_REG07, 0xc3, 0xc3 },
	{ HI6403_DIG_CLK_CFG_REG09, 0x0f, 0x0f },
	{ HI6403_S3_PGA_IL_GAIN_CFG_REG, 0xff, 0xfa },
	{ HI6403_S3_CLK_CFG_REG1, 0xff, 0x22 },
	{ HI6403_S3_CONTROL_REG, 0x0e, 0x04 },
	{ HI6403_S3_DSPIF_CONTROL_REG, 0x3f, 0x24 },
	{ HI6403_S3_PORT_CLKEN_REG, 0xc5, 0xc4 },
	{ HI6403_SLIM2_CLK_CFG_REG, 0xff, 0x22 },
	{ HI6403_SLIM4_CLK_CFG_REG, 0xff, 0x22 },
	{ HI6403_SLIM5_CLK_CFG_REG, 0xff, 0x22 },
	{ HI6403_U3_SRC_MODE_CFG_REG, 0x07, 0x04 },
	{ HI6403_U4_SRC_MODE_CFG_REG, 0x07, 0x04 },
	{ HI6403_S4_PORT_CLKEN_REG, 0xc3, 0xc3 },
	{ HI6403_SLIM_UP_EN2, BIT(HI6403_SLIMBUS_UP56_DATA_SEL), 0 },
	{ HI6403_SLIM_UP_CLKEN_REG, 0xfc, 0xfc },
	{ HI6403_DAC_SRC_MUX_SEL, BIT(HI6403_DACL_SRC_MUX_BIT) | BIT(HI6403_DACR_SRC_MUX_BIT),
	  BIT(HI6403_DACL_SRC_MUX_BIT) | BIT(HI6403_DACR_SRC_MUX_BIT) },
	{ HI6403_DACSL_SRC_MIXER_SEL, 0x60, 0x40 },
	{ HI6403_DACSR_SRC_MIXER_SEL, 0x60, 0x40 },
	{ HI6403_DIG_CLK_CFG_REG12, 0x03, 0x03 },
	{ HI6403_M1_MUX_SEL, 0x77, 0x33 },
	{ HI6403_S4_CLK_CFG_REG, BIT(HI6403_S4_CLKEN_BIT), BIT(HI6403_S4_CLKEN_BIT) },
	{ HI6403_S4_CFG_REG, 0x03, 0x03 },
};

/* The installed call-earpiece-common uses PLAY48K and the S1 stereo mixer. */
static const struct voice_codec_setting voice_s1_settings[] = {
	{ HI6403_S1_PORT_CLKEN_REG, 0x03, 0x03 },
	{ HI6403_DACL_MIXER_SEL_0, 0xe0, 0xc0 },
	{ HI6403_DACL_MIXER_SEL_1, BIT(HI6403_DACL_MIXER_S1R_BIT), 0 },
	{ HI6403_DACR_MIXER_SEL_0, 0xe0, 0xc0 },
	{ HI6403_DACR_MIXER_SEL_1, BIT(HI6403_DACR_MIXER_S1L_BIT), 0 },
};

/* The local 32 kHz probe uses the codec's separate S3 modem input path. */
static const struct voice_codec_setting voice_s3_settings[] = {
	{ HI6403_S3_PORT_CLKEN_REG, 0x01, 0x01 },
	/* Installed s3_downlink path: S3L -> MDM -> both DAC mixers.
	 * The right DAC supplies the receiver's I2S slot. */
	{ HI6403_MDM_MUX_SEL, BIT(HI6403_MDM_MUX_BIT), 0 },
	{ HI6403_DACL_MIXER_SEL_0, 0xe0, 0x60 },
	{ HI6403_DACL_MIXER_SEL_1, BIT(HI6403_DACL_MIXER_S1R_BIT),
	  BIT(HI6403_DACL_MIXER_S1R_BIT) },
	{ HI6403_DACR_MIXER_SEL_0, 0xe0, 0x60 },
	{ HI6403_DACR_MIXER_SEL_1, BIT(HI6403_DACR_MIXER_S1L_BIT),
	  BIT(HI6403_DACR_MIXER_S1L_BIT) },
};
static u8 voice_codec_saved[ARRAY_SIZE(voice_codec_settings)];
static u8 voice_s1_saved[ARRAY_SIZE(voice_s1_settings)];
static u8 voice_s3_saved[ARRAY_SIZE(voice_s3_settings)];

static void voice_apply_settings(const struct voice_codec_setting *settings,
				 u8 *saved, unsigned int count)
{
	for (unsigned int i = 0; i < count; i++) {
		const struct voice_codec_setting *step = &settings[i];
		u8 before = codec_read(step->reg);

		saved[i] = before;
		codec_write(step->reg, (before & ~step->mask) | step->value);
	}
}

static void voice_restore_settings(const struct voice_codec_setting *settings,
				    const u8 *saved, unsigned int count)
{
	while (count) {
		count--;
		codec_write(settings[count].reg, saved[count]);
	}
}

static void voice_codec_enable(bool s3)
{
	voice_apply_settings(voice_codec_settings, voice_codec_saved, ARRAY_SIZE(voice_codec_settings));
	if (s3)
		voice_apply_settings(voice_s3_settings, voice_s3_saved, ARRAY_SIZE(voice_s3_settings));
	else
		voice_apply_settings(voice_s1_settings, voice_s1_saved, ARRAY_SIZE(voice_s1_settings));
}

static void voice_codec_restore(bool s3)
{
	if (s3)
		voice_restore_settings(voice_s3_settings, voice_s3_saved, ARRAY_SIZE(voice_s3_settings));
	else
		voice_restore_settings(voice_s1_settings, voice_s1_saved, ARRAY_SIZE(voice_s1_settings));
	voice_restore_settings(voice_codec_settings, voice_codec_saved,
			       ARRAY_SIZE(voice_codec_settings));
}

static int voice_check_downlink(bool s3)
{
	u32 clock = codec_read(s3 ? HI6403_S3_PORT_CLKEN_REG : HI6403_S1_PORT_CLKEN_REG);
	u32 left = codec_read(HI6403_DACL_MIXER_SEL_0);
	u32 right = codec_read(HI6403_DACR_MIXER_SEL_0);
	u32 src = codec_read(HI6403_DAC_SRC_MUX_SEL);
	u32 mixer = s3 ? 0x60 : 0xc0;
	u32 clock_mask = s3 ? 0x01 : 0x03;

	dev_info(sp.dev, "voice downlink S%u=%02x DAC=%02x/%02x SRC=%02x\n",
		 s3 ? 3 : 1, clock, left, right, src);
	if ((clock & clock_mask) != clock_mask ||
	    (left & 0xe0) != mixer || (right & 0xe0) != mixer ||
	    (src & 0x88) != 0x88)
		return -EIO;
	return 0;
}

static void voice_set_mute(bool mute)
{
	const u32 first = BIT(HI6403_MAIN_MUTE1_BIT) | BIT(HI6403_LINEINL_MUTE1_BIT) |
			  BIT(HI6403_LINEINR_MUTE1_BIT);
	const u32 aux = BIT(HI6403_AUX_MUTE1_BIT) | BIT(HI6403_AUX_MUTE2_BIT);

	codec_bits(HI6403_ANALOG_REG24, first, mute ? first : 0);
	codec_bits(HI6403_ANALOG_REG22, aux, mute ? aux : 0);
	codec_bits(HI6403_ANALOG_REG23, BIT(HI6403_MAIN_MUTE2_BIT),
		   mute ? BIT(HI6403_MAIN_MUTE2_BIT) : 0);
	codec_bits(HI6403_ANALOG_REG20, BIT(HI6403_LINEINL_MUTE2_BIT),
		   mute ? BIT(HI6403_LINEINL_MUTE2_BIT) : 0);
	codec_bits(HI6403_ANALOG_REG21, BIT(HI6403_LINEINR_MUTE2_BIT),
		   mute ? BIT(HI6403_LINEINR_MUTE2_BIT) : 0);
	WRITE_ONCE(voice_muted, mute);
}

static int voice_bus_tracks(bool enable, const struct voice_track *tracks, unsigned int count)
{
	int ret = 0;

	if (enable) {
		for (unsigned int i = 0; i < count; i++) {
			const struct voice_track *track = &tracks[i];

			ret |= sp.bus->msgConnectSource(sp.bus_priv, track->uplink ? 0xd1 : 0xd0,
						      track->port, track->channel);
			ret |= sp.bus->msgConnectSink(sp.bus_priv, track->uplink ? 0xd0 : 0xd1,
						    track->port, track->channel);
		}
	}
	ret |= sp.bus->msgBeginReconfiguration(sp.bus_priv);
	if (enable) {
		ret |= sp.bus->msgNextClockGear(sp.bus_priv, CSMI_CG_9);
		ret |= sp.bus->msgNextSubframeMode(sp.bus_priv, CSMI_SM_8_CSW_32_SL);
	}
	for (unsigned int i = 0; i < count; i++) {
		const struct voice_track *track = &tracks[i];

		if (enable) {
			ret |= sp.bus->msgNextDefineChannel(sp.bus_priv, track->channel,
							  CSMI_TP_ISOCHRONOUS,
							  track->segment, 6);
			ret |= sp.bus->msgNextDefineContent(sp.bus_priv, track->channel, false,
							  track->rate, 0, 0, false, 6);
			ret |= sp.bus->msgNextActivateChannel(sp.bus_priv, track->channel);
		} else {
			ret |= sp.bus->msgNextRemoveChannel(sp.bus_priv, track->channel);
		}
	}
	ret |= sp.bus->msgReconfigureNow(sp.bus_priv);
	usleep_range(1500, 2500);
	if (ret || READ_ONCE(sp.bus_fault))
		return -EIO;

	for (unsigned int i = 0; i < count; i++) {
		const struct voice_track *track = &tracks[i];
		CSMI_DataPortStatus status = {};

		if (sp.bus->getDataPortStatus(sp.bus_priv, track->port, &status) ||
		    status.active != enable ||
		    (enable && (status.sink != track->uplink ||
				status.presenceRate != track->rate || status.dataLength != 6))) {
			dev_err(sp.dev, "voice port %u active=%u sink=%u rate=%u length=%u\n",
				track->port, status.active, status.sink, status.presenceRate,
				status.dataLength);
			return -EIO;
		}
	}
	return 0;
}

static void voice_receiver_off(void)
{
	/* Leave the receiver in reset after the stock power-off sequence. */
	static const struct amp_setting off[] = {
		{ 0x2400, U32_MAX, 0x38, 0, 0 },
		{ 0x2018, 1, 0, 0, 0 },
		{ 0x2014, U32_MAX, 0, 0, 0 },
		{ 0x6c04, U32_MAX, 0x233, 0, 0 },
	};

	amp_sequence(RECEIVER_ADDR, off, ARRAY_SIZE(off));
	gpiod_set_value_cansleep(hifi_voice.receiver_reset, 1);
}

static int voice_receiver_on(void)
{
	u32 value = 0;
	int ret;

	amp_pins();
	ret = gpiod_direction_output(hifi_voice.receiver_reset, 1);
	if (ret)
		return ret;
	msleep(1);
	/* Installed GPIO32.1 sequence is high for 1 ms, then low for 1 ms. */
	ret = gpiod_set_value_cansleep(hifi_voice.receiver_reset, 0);
	if (ret)
		return ret;
	msleep(1);
	ret = amp_xfer(RECEIVER_ADDR, 0, &value, true);
	if (ret || value != 0x35a36) {
		dev_err(sp.dev, "voice receiver ID=%08x ret=%d\n", value, ret);
		return ret ?: -ENODEV;
	}
	ret = amp_sequence(RECEIVER_ADDR, amp_init_l, ARRAY_SIZE(amp_init_l));
	if (!ret)
		ret = amp_sequence(RECEIVER_ADDR, amp_on_l, ARRAY_SIZE(amp_on_l));
	if (ret)
		return ret;
	usleep_range(2000, 2500);
	ret = amp_xfer(RECEIVER_ADDR, 0xd0002c, &value, true);
	dev_info(sp.dev, "voice receiver PLL status=%08x ret=%d\n", value, ret);
	return ret ?: ((value & BIT(13)) ? -EIO : 0);
}

static int voice_test_tracks(bool enable, bool s3)
{
	const struct voice_track *tracks = s3 ? voice_tracks :
					       &voice_tracks[ARRAY_SIZE(voice_tracks) - 2];

	return voice_bus_tracks(enable, tracks, 2);
}

/* Select a local PCM source while keeping the DSP out of call mode. */
static int voice_pcm_test_prepare(bool s3)
{
	u32 dma_mask = s3 ? BIT(1) | BIT(2) : BIT(5) | BIT(6);
	int ret;

	if (readl(sp.dma + 0x690) & dma_mask)
		return -EBUSY;
	voice_codec_enable(s3);
	voice_set_mute(true);
	ret = voice_test_tracks(true, s3);
	codec_bits(HI6403_DIG_CLK_CFG_REG06, BIT(HI6403_VOICE_UP_RST_BIT), 0);
	if (!ret)
		ret = voice_check_downlink(s3);
	if (!ret) {
		ret = voice_receiver_on();
		if (ret)
			voice_receiver_off();
	}
	if (ret) {
		voice_test_tracks(false, s3);
		voice_codec_restore(s3);
	}
	return ret;
}

static void voice_pcm_test_finish(bool s3)
{
	voice_receiver_off();
	voice_test_tracks(false, s3);
	voice_codec_restore(s3);
}

static int voice_dsp_route(void)
{
	const u32 volume[] = { 12, 12 };
	u32 ready = 0;
	int ret;

	ret = hifi_send_audio_command(HIFI_VOICE_ROUTING, 0x1f54, &ready, 1);
	if (!ret)
		ret = hifi_send_audio_command(HIFI_VOICE_VOLUME, 1, volume, ARRAY_SIZE(volume));
	if (ret)
		return ret;
	ready = 1;
	ret = hifi_send_audio_command(HIFI_VOICE_ROUTING, 0x1f54, &ready, 1);
	if (!ret)
		ret = hifi_send_audio_command(HIFI_VOICE_VOLUME, 1, volume, ARRAY_SIZE(volume));
	return ret;
}

static int voice_open(struct inode *inode, struct file *file)
{
	int ret;

	if (!audio_endpoint_allowed(false))
		return -EPERM;
	mutex_lock(&audio_lock);
	if (sp.playing || sp.recording || sp.voice_active) {
		ret = -EBUSY;
		goto unlock;
	}
	if (!lya_modem_mailbox_ready()) {
		ret = -ENODEV;
		goto unlock;
	}
	pm_stay_awake(sp.dev);
	ret = hifi_set_audio_mode(HIFI_MODE_IN_CALL);
	if (ret)
		goto normal;
	ret = prepare_codec();
	if (ret)
		goto normal;
	voice_codec_enable(false);
	voice_set_mute(true);
	ret = voice_bus_tracks(true, voice_tracks, ARRAY_SIZE(voice_tracks));
	codec_bits(HI6403_DIG_CLK_CFG_REG06, BIT(HI6403_VOICE_UP_RST_BIT), 0);
	if (ret) {
		dev_err(sp.dev, "voice SLIMbus setup failed: %d\n", ret);
		goto stop_tracks;
	}
	ret = voice_check_downlink(false);
	if (ret)
		goto stop_tracks;
	ret = voice_receiver_on();
	if (ret)
		goto stop_receiver;
	ret = voice_dsp_route();
	if (ret)
		goto stop_receiver;
	WRITE_ONCE(sp.voice_active, true);
	dev_info(sp.dev, "voice route active, 32 kHz with four microphone ports\n");
	goto unlock;

stop_receiver:
	voice_receiver_off();
stop_tracks:
	voice_bus_tracks(false, voice_tracks, ARRAY_SIZE(voice_tracks));
	voice_codec_restore(false);
normal:
	hifi_set_audio_mode(HIFI_MODE_NORMAL);
	idle_codec();
	dev_err(sp.dev, "voice prepare failed: %d\n", ret);
unlock:
	mutex_unlock(&audio_lock);
	return ret;
}

static int voice_release(struct inode *inode, struct file *file)
{
	int ret;

	mutex_lock(&audio_lock);
	voice_set_mute(true);
	voice_receiver_off();
	if (voice_bus_tracks(false, voice_tracks, ARRAY_SIZE(voice_tracks)))
		dev_err(sp.dev, "voice SLIMbus teardown failed\n");
	voice_codec_restore(false);
	ret = hifi_set_audio_mode(HIFI_MODE_NORMAL);
	if (ret)
		dev_err(sp.dev, "voice DSP return to NORMAL failed: %d\n", ret);
	WRITE_ONCE(sp.voice_active, false);
	idle_codec();
	mutex_unlock(&audio_lock);
	return ret;
}

static long voice_ioctl(struct file *file, unsigned int request, unsigned long arg)
{
	u32 mute;

	if (request != LYA_VOICE_SET_MUTE)
		return -ENOTTY;
	if (copy_from_user(&mute, (void __user *)arg, sizeof(mute)))
		return -EFAULT;
	if (mute > 1)
		return -EINVAL;
	mutex_lock(&audio_lock);
	voice_set_mute(mute);
	mutex_unlock(&audio_lock);
	return 0;
}

static const struct file_operations voice_ops = {
	.owner = THIS_MODULE,
	.open = voice_open,
	.release = voice_release,
	.unlocked_ioctl = voice_ioctl,
};
