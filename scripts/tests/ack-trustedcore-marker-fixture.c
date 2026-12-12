/* SPDX-License-Identifier: GPL-2.0-only */
/* Linked only by the host verifier, never by the phone kernel. */
#include "lya-trustedcore-cfc-markers.h"

LYA_TC_CFC_DEFINE_DATA(fixture_data_marker, lya_fixture_value)

LYA_TC_CFC_MARKER_FN u64 marker_fixture(u64 value, u64 pid)
{
	LYA_TC_CFC_RAW_MARK(LYA_TC_CFC_ENTRY_SYM(lya_fixture));
	fixture_data_marker(value, pid);
	LYA_TC_CFC_RAW_MARK(LYA_TC_CFC_SUCC_SYM(lya_fixture, 0));
	return value ^ pid;
}
