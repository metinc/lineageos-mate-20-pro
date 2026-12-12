/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PANEL_BRIGHTNESS_H
#define LYA_PANEL_BRIGHTNESS_H
#include "lya-dsi-command.h"
/* Installed BOE R66451: DCS long write, big-endian 12-bit value, nonzero
 * minimum 0x79 and default 0x666. The caller owns the panel/commit mutex.
 */
struct lya_panel_brightness {
	unsigned int target, applied;
};

static inline int lya_panel_brightness_apply(const struct lya_dsi_io *io,
					   struct lya_panel_brightness *state,
					   unsigned int requested, int sleeping)
{
	unsigned char payload[3];
	int ret;
	if (requested > 0xfff)
		return -EINVAL;
	if (requested && requested < 0x79)
		requested = 0x79;
	if (!sleeping) {
		payload[0] = 0x51;
		payload[1] = requested >> 8;
		payload[2] = requested & 0xff;
		ret = lya_dsi_packet(io, 0x39, payload, sizeof(payload));
		if (ret)
			return ret;
	}
	state->target = requested;
	state->applied = sleeping ? 0 : requested;
	return 0;
}
#endif
