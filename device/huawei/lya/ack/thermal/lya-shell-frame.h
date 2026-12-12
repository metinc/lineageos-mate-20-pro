/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_SHELL_FRAME_H
#define LYA_SHELL_FRAME_H

#define LYA_SHELL_INTERVAL_MS 5000
#define LYA_SHELL_SAMPLES 5

enum lya_shell_sensor {
	LYA_SHELL_USB_PORT,
	LYA_SHELL_BATTERY,
	LYA_SHELL_SYSTEM_H,
	LYA_SHELL_CHARGER,
	LYA_SHELL_RFBOARD,
	LYA_SHELL_IR,
	LYA_SHELL_SENSOR_COUNT,
};

/* ADC inputs and coefficients from the installed LYA shell_frame DT. */
static const unsigned int lya_shell_adc_channel[LYA_SHELL_SENSOR_COUNT] = {
	[LYA_SHELL_USB_PORT] = 3,
	[LYA_SHELL_SYSTEM_H] = 7,
	[LYA_SHELL_CHARGER] = 4,
	[LYA_SHELL_RFBOARD] = 8,
	[LYA_SHELL_IR] = 12,
};

static const int lya_shell_coeff[LYA_SHELL_SENSOR_COUNT][LYA_SHELL_SAMPLES] = {
	[LYA_SHELL_USB_PORT] = { -14195, -9920, -6189, -1029, 1834 },
	[LYA_SHELL_BATTERY] = { -3115, -675, -461, -271, 844 },
	[LYA_SHELL_SYSTEM_H] = { 23364, 14436, 6550, 1868, 25087 },
	[LYA_SHELL_CHARGER] = { -5997, -1203, 1032, -255, 3257 },
	[LYA_SHELL_RFBOARD] = { 13730, 13518, 13803, 13445, 14297 },
	[LYA_SHELL_IR] = { -14493, -2629, -6539, -7415, 28466 },
};

struct lya_shell_history {
	int readings[LYA_SHELL_SAMPLES][LYA_SHELL_SENSOR_COUNT];
	unsigned int next;
	unsigned int count;
	int temperature;
};

static inline int lya_shell_frame_sample(struct lya_shell_history *history,
					const int readings[LYA_SHELL_SENSOR_COUNT])
{
	unsigned int slot = history->next;
	unsigned int previous = (slot + LYA_SHELL_SAMPLES - 1) % LYA_SHELL_SAMPLES;
	bool was_full = history->count == LYA_SHELL_SAMPLES;
	s64 sum = 50000 * 1000;
	unsigned int sensor, lag;
	int temperature;

	for (sensor = 0; sensor < LYA_SHELL_SENSOR_COUNT; sensor++) {
		if (readings[sensor] < -20000 || readings[sensor] > 80000)
			return -ERANGE;
	}
	for (sensor = 0; sensor < LYA_SHELL_SENSOR_COUNT; sensor++) {
		int last = history->readings[previous][sensor];
		int sample = readings[sensor];

		/* Stock divides by the interval in ms before comparing mC/s. */
		if (history->count && abs(sample - last) / LYA_SHELL_INTERVAL_MS > 2)
			sample = last;
		history->readings[slot][sensor] = sample;
	}
	if (!was_full)
		history->count++;
	history->next = (slot + 1) % LYA_SHELL_SAMPLES;
	if (history->count < LYA_SHELL_SAMPLES) {
		history->temperature = readings[LYA_SHELL_BATTERY];
		return 0;
	}

	for (lag = 0; lag < LYA_SHELL_SAMPLES; lag++) {
		unsigned int index = (slot + LYA_SHELL_SAMPLES - lag) % LYA_SHELL_SAMPLES;

		for (sensor = 0; sensor < LYA_SHELL_SENSOR_COUNT; sensor++)
			sum += (s64)lya_shell_coeff[sensor][lag] * history->readings[index][sensor];
	}
	temperature = sum / 100000;
	if (was_full && history->temperature) {
		int change = temperature - history->temperature;

		/* A 2 C jump in one 5 s window is limited to 1 C. */
		if (change >= 2000)
			temperature = history->temperature + 1000;
		else if (change <= -2000)
			temperature = history->temperature - 1000;
	}
	history->temperature = temperature;
	return 0;
}

#endif
