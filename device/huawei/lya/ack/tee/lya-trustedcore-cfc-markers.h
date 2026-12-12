/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_CFC_MARKERS_H
#define LYA_TRUSTEDCORE_CFC_MARKERS_H

#include <linux/types.h>

/* Raw ARM64 marker encoding from Huawei cfc.h. A caller must already hold
 * the CFC trace guard and implement the original firmware seqlock/retry.
 * Marker-containing functions must be noinline to avoid duplicate global
 * symbols. These macros do not authorize a session or turn off CFC checks.
 */
#define LYA_TC_CFC_MARKER_FN __attribute__((__noinline__, __section__(".cfc.text")))
#define __LYA_CFC_STRING1(x) #x
#define __LYA_CFC_STRING(x) __LYA_CFC_STRING1(x)
#define LYA_TC_CFC_ENTRY_SYM(name) __cfc_enter_##name
#define LYA_TC_CFC_SUCC_SYM(name, extra) __cfc_ret_##name##_succ##extra
#define LYA_TC_CFC_FAIL_SYM(name, extra) __cfc_ret_##name##_fail##extra
#define LYA_TC_CFC_DATA_START(name) __cfc_send_##name##_start
#define LYA_TC_CFC_DATA_STOP(name) __cfc_send_##name##_stop

#define LYA_TC_CFC_RAW_MARK(symbol) \
	asm volatile( \
		".pushsection .cfc.entries.text, \"ax\"\n" \
		".balign 4\n" \
		".type " __LYA_CFC_STRING(symbol) ", @function\n" \
		".global " __LYA_CFC_STRING(symbol) "\n" \
		__LYA_CFC_STRING(symbol) ":\n" \
		"1: b 2f\n" \
		".popsection\n" \
		"b 1b\n" \
		"2:\n" ::: "memory")

#define LYA_TC_CFC_RAW_DATA(name, value, restore_context) \
	asm volatile( \
		".pushsection .cfc.entries.text, \"ax\"\n" \
		".balign 4\n" \
		".global " __LYA_CFC_STRING(LYA_TC_CFC_DATA_START(name)) "\n" \
		".global " __LYA_CFC_STRING(LYA_TC_CFC_DATA_STOP(name)) "\n" \
		"1: isb\n" \
		__LYA_CFC_STRING(LYA_TC_CFC_DATA_START(name)) ":\n" \
		"isb\n" \
		"msr contextidr_el1, %x[data]\n" \
		"isb\n" \
		__LYA_CFC_STRING(LYA_TC_CFC_DATA_STOP(name)) ":\n" \
		"msr contextidr_el1, %x[restore]\n" \
		"b 2f\n" \
		".popsection\n" \
		"b 1b\n" \
		"2:\n" \
		:: [data] "r" ((u64)(value)), [restore] "r" ((u64)(restore_context)) \
		: "memory")

/* Callback for lya_tc_cfc_record(). Defined once at the owning client. */
#define LYA_TC_CFC_DEFINE_MARKER(fn, symbol) \
	static LYA_TC_CFC_MARKER_FN void fn(u32 value, u32 caller) \
	{ \
		(void)value; \
		(void)caller; \
		LYA_TC_CFC_RAW_MARK(symbol); \
	}

#define LYA_TC_CFC_DEFINE_DATA(fn, name) \
	static LYA_TC_CFC_MARKER_FN void fn(u32 value, u32 caller) \
	{ \
		LYA_TC_CFC_RAW_DATA(name, value, caller); \
	}

#endif
