// SPDX-License-Identifier: GPL-2.0-only
/* Internal-MPHY setup derived from Kirin980 ufs-cancer.c; no registration. */
#include "lya-ufs-mphy-setup.h"
#ifdef __KERNEL__
#include <linux/errno.h>
#else
#include <errno.h>
#endif
#define TRY(expr) do { int ret = (expr); if (ret) return ret > 0 ? -EREMOTEIO : ret; } while (0)
#define SET(a,s,v) TRY(ops->set(ctx,(a),(s),(v)))
#define GET(a,s,v) TRY(ops->get(ctx,(a),(s),(v)))
#define CRW(a,v) TRY(ops->cr_write(ctx,(a),(v)))
#define CRR(a,v) TRY(ops->cr_read(ctx,(a),(v)))

static int amplitude(const struct lya_mphy_setup_ops *ops, void *ctx)
{
	static const unsigned int table[11][2] = {
		{252,3},{252,3},{252,3},{255,3},{255,6},{1020,6},
		{1020,6},{1023,6},{1023,6},{4092,6},{4092,7},
	};
	static const unsigned int zero[] = { 0x10a4,0x11a4,0x10a5,0x11a5,0x10a7,0x11a7,0x10a8,0x11a8 };
	unsigned int code, pull, post, i;

	CRR(0x200c, &code);
	code &= 15;
	if (code >= 11)
		code = 0;
	pull = table[code][0] << 1;
	post = table[code][1];
	CRW(0x10a3,pull); CRW(0x11a3,pull);
	CRW(0x10a6,post); CRW(0x11a6,post);
	for (i=0;i<sizeof(zero)/sizeof(zero[0]);++i)
		CRW(zero[i],0);
	pull |= 0x8000;
	CRW(0x10a3,pull); CRW(0x11a3,pull);
	CRW(0x10a3,pull|1); CRW(0x11a3,pull|1);
	CRW(0x10a3,pull); CRW(0x11a3,pull);
	return 0;
}

int lya_mphy_setup(const struct lya_mphy_setup_ops *ops, void *ctx,
		   const struct lya_mphy_setup_options *opt)
{
	static const unsigned int timing[][3] = {
		{0x0092,4,0xa},{0x0092,5,0xa},{0x008f,4,0xa},{0x008f,5,0xa},
		{0x0095,4,0x4f},{0x0095,5,0x4f},{0x0094,4,0x4f},{0x0094,5,0x4f},
		{0x008b,4,0x4f},{0x008b,5,0x4f},{0x000f,0,5},{0x000f,1,5},
	};
	unsigned int a,b,i,base;

	if (!ops || !opt || !ops->set || !ops->get || !ops->cr_write ||
	    !ops->cr_read || !ops->upload || !ops->wait_hibern8 ||
	    opt->rx_cannot_disable>1 || opt->rx_vco_vref>1 || opt->rhold>1)
		return -EINVAL;
	SET(0xd0c1,0,1);
	if (opt->rx_cannot_disable) {
		GET(0x800a,4,&a); GET(0x800a,5,&b);
		SET(0x800a,4,a|0x10); SET(0x800a,5,b|0x10);
	}
	SET(0x8013,4,opt->rhold?2:0); SET(0x8013,5,opt->rhold?2:0);
	SET(0xd085,0,1);
	SET(0x8132,0,0x80); SET(0xd085,0,1);
	SET(0x811f,0,1); SET(0xd085,0,1);
	CRW(0x203b,0x30);
	CRW(0x10e0,0x10); CRW(0x11e0,0x10);
	CRW(0x401c,4); CRW(0x411c,4);
	for (base=0x401e;base<=0x401f;++base) {
		CRR(base,&a); CRR(base+0x100,&b);
		CRW(base,a|1); CRW(base+0x100,b|1);
	}
	TRY(ops->upload(ctx));
	SET(0x156a,0,2); SET(0x8114,0,1); SET(0xd085,0,1);
	SET(0x8009,4,1); SET(0x8009,5,1); SET(0xd085,0,1);
	if (opt->rx_vco_vref)
		CRW(0x42,0x28);
	SET(0x8113,0,1); SET(0xd085,0,1);
	SET(0x008c,4,0xf); SET(0x008c,5,0xf); SET(0xd085,0,1);
	for (i=0;i<sizeof(timing)/sizeof(timing[0]);++i)
		SET(timing[i][0],timing[i][1],timing[i][2]);
	SET(0xd085,0,1); SET(0x8113,0,0); SET(0xd085,0,1);
	GET(0xd0c1,0,&a);
	if (a!=1)
		return -EPROTO;
	SET(0xd0c1,0,0);
	TRY(ops->wait_hibern8(ctx));
	TRY(amplitude(ops,ctx));
	CRW(0x203b,0);
	return 0;
}
