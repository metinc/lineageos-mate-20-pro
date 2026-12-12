/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSI0_RESOURCES_H
#define LYA_DSI0_RESOURCES_H
struct clk;
/* One built-in DSI0 client, serialized by its commit lock. ready() proves
 * stopped/drained LDI, IRQ exclusion, parent power and voltage leases. quiet()
 * may inspect DSI only while the provider has verified all three clocks on.
 * Private CCF leaves share the existing provider's parents; no second MMIO
 * owner or generic firmware-clock API. Uncertain transitions retain parents.
 */
int lya_dsi0_resources_sleep(struct clk *provider, void *client,
		int (*ready)(void *), int (*quiet)(void *));
int lya_dsi0_resources_wake(struct clk *provider, void *client);
int lya_dsi0_pctrl_initialize(struct clk *provider, void *client);
#endif
