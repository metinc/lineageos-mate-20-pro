/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef _LINUX_LYA_IOMCU_MAILBOX_H
#define _LINUX_LYA_IOMCU_MAILBOX_H

#include <linux/types.h>

#define LYA_IOMCU_MBOX_WORDS	8

struct mbox_chan;
int lya_iomcu_mailbox_set_wake(struct mbox_chan *chan, bool enabled);

/* RX callbacks receive an array of LYA_IOMCU_MBOX_WORDS u32 values. */
struct lya_iomcu_tx_frame {
	u32 words[LYA_IOMCU_MBOX_WORDS];
	bool auto_ack;
};

#endif
