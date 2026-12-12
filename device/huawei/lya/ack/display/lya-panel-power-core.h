/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_PANEL_POWER_CORE_H
#define LYA_PANEL_POWER_CORE_H
/* Installed BOE stage triples, excluding touch notifications and DSI packets.
 * DSI sleep/ULPS must precede off(); on() precedes ULPS exit/panel commands.
 * Caller serializes the entire panel/scanout transaction. No error rollback:
 * an uncertain rail/GPIO transition must stop all subsequent programming.
 */
enum lya_panel_rail { LYA_PANEL_AOD, LYA_PANEL_IOVCC, LYA_PANEL_VCI,
	LYA_PANEL_RESET, LYA_PANEL_VDD };
enum lya_panel_power_state { LYA_PANEL_OFF, LYA_PANEL_ON, LYA_PANEL_POWER_FAULT };
struct lya_panel_power_io {
	void *ctx;
	int (*set)(void *, unsigned int, unsigned int);
	void (*delay)(void *, unsigned int);
};
struct lya_panel_power_step { unsigned int rail, value, ms; };
static inline int lya_panel_power_sequence(const struct lya_panel_power_io *io,
					 enum lya_panel_power_state *state,
					 const struct lya_panel_power_step *seq,
					 unsigned int n)
{
	unsigned int i;
	int ret;
	if (*state == LYA_PANEL_POWER_FAULT)
		return -EIO;
	for (i = 0; i < n; i++) {
		ret = io->set(io->ctx, seq[i].rail, seq[i].value);
		if (ret) {
			*state = LYA_PANEL_POWER_FAULT;
			return ret;
		}
		if (seq[i].ms)
			io->delay(io->ctx, seq[i].ms);
	}
	return 0;
}
static inline int lya_panel_power_run(const struct lya_panel_power_io *io,
				    enum lya_panel_power_state *state, int on)
{
	static const struct lya_panel_power_step up[] = {
		{ LYA_PANEL_AOD, 0, 1 }, { LYA_PANEL_IOVCC, 1, 5 },
		{ LYA_PANEL_VCI, 1, 5 }, { LYA_PANEL_RESET, 1, 5 },
		{ LYA_PANEL_VDD, 1, 5 },
	};
	static const struct lya_panel_power_step down[] = {
		{ LYA_PANEL_RESET, 0, 10 }, { LYA_PANEL_VDD, 0, 5 },
		{ LYA_PANEL_VCI, 0, 1 }, { LYA_PANEL_IOVCC, 0, 1 },
	};
	int ret;
	if (*state == (on ? LYA_PANEL_ON : LYA_PANEL_OFF))
		return 0;
	ret = lya_panel_power_sequence(io, state, on ? up : down, on ? 5 : 4);
	if (!ret)
		*state = on ? LYA_PANEL_ON : LYA_PANEL_OFF;
	return ret;
}
#endif
