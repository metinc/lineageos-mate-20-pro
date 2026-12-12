/* SPDX-License-Identifier: GPL-2.0 */
#ifndef _LINUX_LYA_SCREEN_CONSOLE_H
#define _LINUX_LYA_SCREEN_CONSOLE_H
#include <linux/init.h>
#include <linux/types.h>
#ifdef CONFIG_HUAWEI_LYA_EARLY_RAM_CONSOLE
void __init lya_screen_console_init(void);
void lya_screen_console_stop(void);
bool lya_screen_console_holds_display(void);
#else
static inline void lya_screen_console_init(void) { }
static inline void lya_screen_console_stop(void) { }
static inline bool lya_screen_console_holds_display(void) { return false; }
#endif
#endif
