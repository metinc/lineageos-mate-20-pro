/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_ACK_BOOT_CAPTURE_H
#define LYA_ACK_BOOT_CAPTURE_H
#ifdef CONFIG_HUAWEI_LYA_DIAG
#define LYA_BC_TABLES_ACK 1
#include "lya-boot-capture-tables.h"
#include "lya-boot-capture-asm.h"
/* ACK has one virtual entry. Slot5 instead measures the first SCTLR write
 * before the same-level ERET. The shared binary field/slot layout stays v1.
 * Slot4 (Huawei4.9 pre-KASLR) remains unvisited in this ACK profile.
 */
#define LYA_ACK_POST_INITIAL_SCTLR LYA_BC_FINAL_VIRTUAL
#endif
#endif
