/* Huawei HI6403 pll48k_config, compared with HarmonyOS da_combine_v3. */

	codec_write(HI6403_MAIN1_PLL_CFG_REG2, 0x7C);
	codec_write(HI6403_MAIN1_PLL_DIV_REG, 0x14);
	codec_write(HI6403_MAIN1_PLL_CFG_REG3, 0x4F);
	codec_write(HI6403_MAIN1_PLL_WORD_REG1, 0x5C);
	codec_write(HI6403_MAIN1_PLL_WORF_REG2, 0x24);
	codec_write(HI6403_MAIN1_PLL_FILTER_REG, 0x56);
	codec_write(HI6403_MAIN1_PLL_CFG_REG4, 0x59);
	codec_write(HI6403_MAIN1_PLL_CFG_REG5, 0x0);
	if (codec_read(HI6403_EC_VERSION_REG) & 0x1)
		codec_write(HI6403_MAIN1_PLL_CFG_REG6, 0x0);
	else
		codec_write(HI6403_MAIN1_PLL_CFG_REG6, 0x20);
	codec_write(HI6403_MAIN1_PLL_TRACK_REG1, 0x0);
	codec_write(HI6403_MAIN1_PLL_TRACK_REG2, 0x0);
	codec_write(HI6403_MAIN1_PLL_TRACK_REG3, 0x0);
	codec_write(HI6403_MAIN1_PLL_CFG_REG7, 0xA0);
	codec_write(HI6403_MAIN1_PLL_CFG_REG8, 0x40);
	codec_write(HI6403_MAIN1_PLL_CFG_REG9, 0x8);
	codec_write(HI6403_MAIN1_PLL_LOCK_CFG_REG, 0x40);
	codec_write(HI6403_MAIN1_PLL_PHASE_CFG_REG, 0x0);
	