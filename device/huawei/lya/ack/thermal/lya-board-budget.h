/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOARD_BUDGET_H
#define LYA_BOARD_BUDGET_H

/* warm_shell and the default and screen-off policies from LYA EMUI 9. */
static inline unsigned int lya_board_budget(unsigned int *level, int frame_mc,
					    bool screen_on)
{
	static const int trip_mc[] = { 37000, 40000, 43000, 46000 };
	static const unsigned int foreground_mw[] = { 4500, 4500, 1000, 850, 700 };
	static const unsigned int screen_off_mw[] = { 4500, 250, 200, 200, 200 };
	const unsigned int trips = sizeof(trip_mc) / sizeof(trip_mc[0]);

	while (*level < trips && frame_mc >= trip_mc[*level])
		++*level;
	while (*level && frame_mc <= trip_mc[*level - 1] - 2000)
		--*level;
	return screen_on ? foreground_mw[*level] : screen_off_mw[*level];
}

#endif
