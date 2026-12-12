/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_TRUSTEDCORE_CFC_LDS_H
#define LYA_TRUSTEDCORE_CFC_LDS_H

#ifdef CONFIG_HUAWEI_LYA_TC_CFC
/* Keep the measured DMSS granularity and the original marker-first order.
 * The audit interval can be empty while the actual client is not ported.
 * Such an image must not register this range with TrustedCore.
 */
#define LYA_TC_CFC_TEXT \
	.cfc.text ALIGN(0x80000) : { \
		__cfc_area_start = .; \
		__cfc_audit_start = .; \
		KEEP(*(.cfc.entries.text)) \
		__cfc_audit_stop = .; \
		KEEP(*(.cfc.text .cfc.text.*)) \
		__cfc_code_end = .; \
		. = ALIGN(0x80000); \
		__cfc_area_stop = .; \
	} \
	ASSERT(__cfc_area_stop - __cfc_area_start == 0x80000, \
	       "LYA CFC protected code must fit the measured 512-KiB region")

/* RO/NX in the normal kernel mapping. Secure-world seqlock updates use
 * the physical registration; Linux must never write an active rules page.
 * Leave the rules interval empty until the real client markers exist.
 */
#define LYA_TC_CFC_DATA \
	.cfc.data ALIGN(PAGE_SIZE) : { \
		__cfc_rules_start = .; \
		KEEP(*(.cfc.auditrules)) \
		__cfc_rules_stop = .; \
	} \
	ASSERT((__cfc_rules_stop == __cfc_rules_start) || \
	       (__cfc_rules_stop - __cfc_rules_start == 784), \
	       "Unexpected LYA CFC rules layout")
#else
#define LYA_TC_CFC_TEXT
#define LYA_TC_CFC_DATA
#endif
#endif
