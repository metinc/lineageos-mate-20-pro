// SPDX-License-Identifier: GPL-2.0
/* Temporary read-only register observer for the exact working Huawei4.9 kernel. */
#include <linux/atomic.h>
#include <linux/cred.h>
#include <linux/errno.h>
#include <linux/mm.h>
#include <linux/module.h>
#include <linux/preempt.h>
#include <linux/proc_fs.h>
#include <linux/sched.h>
#include <linux/seq_file.h>
#include <linux/smp.h>
#include <asm/memory.h>
#include <asm/sysreg.h>

#define LYA_REF_PROC "lya_reference_mm"

struct lya_ref_snapshot {
	u64 mm, pgd_phys, context_before, context_after;
	u64 current_el, ttbr0, ttbr1, tcr, sctlr, contextidr;
	u64 midr, mmfr0, mmfr2;
	unsigned int cpu, pid, tgid;
};

/* Caller owns current->mm lifetime. No allocation, output or MMU writes here. */
static int lya_ref_capture(struct lya_ref_snapshot *sample)
{
	struct mm_struct *mm;

	if (!uid_eq(current_euid(), GLOBAL_ROOT_UID))
		return -EACCES;
	preempt_disable();
	mm = current->mm;
	if (!mm) {
		preempt_enable();
		return -EINVAL;
	}
	sample->cpu = raw_smp_processor_id();
	sample->pid = task_pid_nr(current);
	sample->tgid = task_tgid_nr(current);
	sample->mm = (unsigned long)mm;
	sample->pgd_phys = __pa(mm->pgd);
	sample->context_before = atomic64_read(&mm->context.id);
	/* Compiler barriers only: bracket the MRS group with both context reads. */
	barrier();
	sample->current_el = read_sysreg(CurrentEL);
	sample->ttbr0 = read_sysreg(ttbr0_el1);
	sample->ttbr1 = read_sysreg(ttbr1_el1);
	sample->tcr = read_sysreg(tcr_el1);
	sample->sctlr = read_sysreg(sctlr_el1);
	sample->contextidr = read_sysreg(contextidr_el1);
	sample->midr = read_sysreg(midr_el1);
	sample->mmfr0 = read_sysreg(id_aa64mmfr0_el1);
	sample->mmfr2 = read_sysreg_s(SYS_ID_AA64MMFR2_EL1);
	barrier();
	sample->context_after = atomic64_read(&mm->context.id);
	preempt_enable();
	return 0;
}

static int lya_ref_show(struct seq_file *stream, void *unused)
{
	struct lya_ref_snapshot sample = { };
	int error = lya_ref_capture(&sample);

	if (error)
		return error;
	seq_puts(stream, "LYA_REFERENCE_MM schema=1\n");
	seq_printf(stream, "pid=%u tgid=%u cpu=%u\n", sample.pid, sample.tgid, sample.cpu);
	seq_printf(stream, "mm=%016llx pgd_phys=%016llx\n", sample.mm, sample.pgd_phys);
	seq_printf(stream, "context_before=%016llx context_after=%016llx stable=%u\n",
		   sample.context_before, sample.context_after,
		   sample.context_before == sample.context_after);
	seq_printf(stream, "CurrentEL=%016llx\n", sample.current_el);
	seq_printf(stream, "TTBR0_EL1=%016llx\n", sample.ttbr0);
	seq_printf(stream, "TTBR1_EL1=%016llx\n", sample.ttbr1);
	seq_printf(stream, "TCR_EL1=%016llx\n", sample.tcr);
	seq_printf(stream, "SCTLR_EL1=%016llx\n", sample.sctlr);
	seq_printf(stream, "CONTEXTIDR_EL1=%016llx\n", sample.contextidr);
	seq_printf(stream, "MIDR_EL1=%016llx\n", sample.midr);
	seq_printf(stream, "ID_AA64MMFR0_EL1=%016llx\n", sample.mmfr0);
	seq_printf(stream, "ID_AA64MMFR2_EL1=%016llx\n", sample.mmfr2);
	seq_printf(stream, "context_asid16=%04llx ttbr0_asid16=%04llx ttbr1_asid16=%04llx\n",
		   sample.context_before & 0xffff, sample.ttbr0 >> 48, sample.ttbr1 >> 48);
	seq_printf(stream, "tcr_a1=%llu tcr_as=%llu ttbr0_cnp=%llu ttbr1_cnp=%llu\n",
		   (sample.tcr >> 22) & 1, (sample.tcr >> 36) & 1,
		   sample.ttbr0 & 1, sample.ttbr1 & 1);
	return 0;
}

static int lya_ref_open(struct inode *inode, struct file *file)
{
	if (!uid_eq(current_euid(), GLOBAL_ROOT_UID))
		return -EACCES;
	return single_open(file, lya_ref_show, NULL);
}

static const struct file_operations lya_ref_fops = {
	.owner = THIS_MODULE,
	.open = lya_ref_open,
	.read = seq_read,
	.llseek = seq_lseek,
	.release = single_release,
};

static struct proc_dir_entry *lya_ref_entry;

static int __init lya_ref_init(void)
{
	lya_ref_entry = proc_create(LYA_REF_PROC, 0400, NULL, &lya_ref_fops);
	return lya_ref_entry ? 0 : -ENOMEM;
}

static void __exit lya_ref_exit(void)
{
	proc_remove(lya_ref_entry);
}

module_init(lya_ref_init);
module_exit(lya_ref_exit);
MODULE_LICENSE("GPL");
MODULE_DESCRIPTION("Read-only caller MM and EL1 register sampling for Huawei LYA");
MODULE_AUTHOR("LYA kernel bring-up");
