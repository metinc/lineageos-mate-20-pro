/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_LDI_WINDOW_H
#define LYA_DSS_LDI_WINDOW_H

/* Caller serializes every operation with the same IRQ-safe spinlock. This
 * state machine controls one programming opportunity, not DMA retirement. */
struct lya_ldi_window {
	bool armed;
	bool stopped;
};

static inline bool lya_ldi_window_arm(struct lya_ldi_window *w)
{
	if (!w || w->armed || w->stopped)
		return false;
	w->armed = true;
	return true;
}

/* Called after the stop write and its readback, while the lock is held. */
static inline bool lya_ldi_window_stopped(struct lya_ldi_window *w)
{
	if (!w || !w->armed || w->stopped)
		return false;
	w->armed = false;
	w->stopped = true;
	return true;
}

/* Cancelling an armed request prevents a late IRQ from stopping the LDI.
 * If already stopped, the caller must restart it after releasing the lock. */
static inline bool lya_ldi_window_cancel(struct lya_ldi_window *w)
{
	bool restart;

	if (!w)
		return false;
	restart = w->stopped;
	w->armed = false;
	w->stopped = false;
	return restart;
}
#endif
