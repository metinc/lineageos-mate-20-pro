/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_UFS_SEQUENCE_H
#define LYA_UFS_SEQUENCE_H

/* Experiment-only abstraction; no MMIO or PMIC backend is provided here. */
enum lya_ufs_space { LYA_UFS_SCTRL, LYA_UFS_SYS, LYA_UFS_PMIC };
struct lya_ufs_io {
	int (*write)(void *ctx, enum lya_ufs_space space, unsigned int reg,
		     unsigned int value);
	int (*update)(void *ctx, enum lya_ufs_space space, unsigned int reg,
		      unsigned int clear, unsigned int set);
	int (*delay_us)(void *ctx, unsigned int usec);
	int (*conditional_vcc_cycle)(void *ctx);
	int (*read)(void *ctx, enum lya_ufs_space space, unsigned int reg,
		    unsigned int *value);
	int (*subsystem_clock_init)(void *ctx);
};

/* Only the captured internal-MPHY path; no link startup or HCI probe. */
int lya_ufs_cancer_soc_init(const struct lya_ufs_io *io, void *ctx);
#endif
