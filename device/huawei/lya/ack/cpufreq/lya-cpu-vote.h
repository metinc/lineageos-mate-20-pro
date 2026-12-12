/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_CPU_VOTE_H
#define LYA_CPU_VOTE_H
#ifdef __KERNEL__
#include <linux/errno.h>
#include <linux/types.h>
#else
#include <errno.h>
#include <stdint.h>
typedef uint32_t u32;
#endif

/* The captured reference DT and live Huawei frequency policies. Values are
 * kHz. Keep the device's filtered maxima: the unfiltered OPP table contains
 * unsupported speed bins, including a 2.7 GHz big-cluster entry.
 */
static const u32 lya_vote_freqs_little[] = {
	830000, 980000, 1056000, 1152000, 1248000, 1325000,
	1421000, 1517000, 1613000, 1709000, 1805000,
};
static const u32 lya_vote_freqs_middle[] = {
	826000, 903000, 1018000, 1114000, 1210000, 1306000,
	1402000, 1517000, 1594000, 1671000, 1805000, 1920000,
};
static const u32 lya_vote_freqs_big[] = {
	1460000, 1594000, 1671000, 1767000, 1863000, 1959000,
	2036000, 2112000, 2208000, 2304000, 2420000, 2496000, 2600000,
};

/* Huawei hw_vote.c writes a hardware write-enable mask in the upper bits,
 * not a read-modify-write. That preserves the separate vote-src-2 field.
 * Do not call this helper with arbitrary frequencies or unverified silicon.
 */
static inline int lya_cpu_vote_encode(unsigned int domain, u32 khz,
				      u32 *offset, u32 *encoded)
{
	const u32 *table;
	unsigned int count, i;
	u32 reg;

	if (!offset || !encoded)
		return -EINVAL;
	switch (domain) {
	case 0:
		table = lya_vote_freqs_little;
		count = sizeof(lya_vote_freqs_little) / sizeof(*table);
		reg = 0x280;
		break;
	case 1:
		table = lya_vote_freqs_middle;
		count = sizeof(lya_vote_freqs_middle) / sizeof(*table);
		reg = 0x260;
		break;
	case 2:
		table = lya_vote_freqs_big;
		count = sizeof(lya_vote_freqs_big) / sizeof(*table);
		reg = 0x270;
		break;
	default:
		return -EINVAL;
	}
	for (i = 0; i < count && table[i] != khz; i++)
		;
	if (i == count)
		return -ERANGE;
	/* Frequency vote register is in 16-MHz steps, rounded down exactly as
	 * Huawei's implementation does. The FDT write mask is 0x00ff0000.
	 */
	*offset = reg;
	*encoded = 0x00ff0000U | (khz / 16000U);
	return 0;
}

static inline int lya_cpu_vote_result(unsigned int domain, u32 reg, u32 *khz)
{
	static const unsigned int shifts[] = { 8, 24, 0 };

	if (domain >= 3 || !khz)
		return -EINVAL;
	*khz = ((reg >> shifts[domain]) & 0xffU) * 16000U;
	return 0;
}
#endif
