// SPDX-License-Identifier: GPL-2.0-only
/* Read only fixed reference-kernel metadata; no TEE calls or mailbox reads. */
#include <linux/init.h>
#include <linux/kallsyms.h>
#include <linux/module.h>
#include <linux/uaccess.h>

static int cfc_enabled = -1;
static unsigned long code_bytes;
static unsigned long rules_bytes;
static unsigned long code_alignment_remainder;
module_param(cfc_enabled, int, 0444);
module_param(code_bytes, ulong, 0444);
module_param(rules_bytes, ulong, 0444);
module_param(code_alignment_remainder, ulong, 0444);

static int __init lya_tc_reference_state_init(void)
{
	unsigned long flag = kallsyms_lookup_name("cfc_is_enabled");
	unsigned long begin = kallsyms_lookup_name("__cfc_area_start");
	unsigned long end = kallsyms_lookup_name("__cfc_area_stop");
	unsigned long rules_begin = kallsyms_lookup_name("__cfc_rules_start");
	unsigned long rules_end = kallsyms_lookup_name("__cfc_rules_stop");
	unsigned char value;

	if (!flag || !begin || end <= begin || !rules_begin || rules_end <= rules_begin)
		return -ENOENT;
	if (probe_kernel_read(&value, (const void *)flag, sizeof(value)))
		return -EFAULT;
	if (value > 1)
		return -EPROTO;
	cfc_enabled = value;
	code_bytes = end - begin;
	rules_bytes = rules_end - rules_begin;
	code_alignment_remainder = begin & ((1UL << 19) - 1);
	pr_info("LYA_TC_REFERENCE cfc_enabled=%d code_bytes=%lu rules_bytes=%lu code_alignment_remainder=%lu\n",
		cfc_enabled, code_bytes, rules_bytes, code_alignment_remainder);
	return 0;
}

static void __exit lya_tc_reference_state_exit(void)
{
	pr_info("LYA_TC_REFERENCE reader removed\n");
}

module_init(lya_tc_reference_state_init);
module_exit(lya_tc_reference_state_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Read fixed TrustedCore CFC state from the known LYA reference kernel");
