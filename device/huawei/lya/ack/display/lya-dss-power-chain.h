/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_POWER_CHAIN_H
#define LYA_DSS_POWER_CHAIN_H
#include "lya-dss-power-vote.h"
/* Boot-on DSS only. Parent enable follows Huawei ip_to_atf_enabled:
 * MEDIA1 vote/SMC, real PPLL0+manual DVFS pin, VIVOBUS autodown disable,
 * VIVOBUS vote/SMC, autodown enable, then checked boot-powered DSS adoption.
 * No release/cold DSS reset is permitted by this lifetime broker.
 */
struct lya_dss_chain_io {
	struct lya_dss_power_io power;
	int (*parents_pin)(void *);
	int (*parents_health)(void *);
	int (*smc_enable)(void *, unsigned int);
	void (*write_media)(void *, unsigned int, unsigned int);
	void (*delay_us)(void *);
};
struct lya_dss_chain_state {
	unsigned int held, attempted, faulted, parents;
	struct lya_dss_power_state dss;
};
static inline int lya_dss_chain_vote(const struct lya_dss_chain_io *io,
				   struct lya_dss_chain_state *s, unsigned int domain)
{
	const struct lya_dss_power_io *p = &io->power;
	unsigned int before, mask = 1U << domain;
	unsigned int others = domain ? ((1U << 3) | (1U << 31)) : ((1U << 1) | (1U << 30));
	int ret = p->lock(p->ctx);
	if (ret) return ret < 0 ? ret : -EIO;
	before = p->read_sctrl(p->ctx, 0x438);
	s->attempted |= mask;
	p->write_sctrl(p->ctx, 0x438, before | mask);
	if (p->read_sctrl(p->ctx, 0x438) != (before | mask)) ret = -EIO;
	else if (!(before & others)) ret = io->smc_enable(p->ctx, domain);
	if (!ret && p->read_sctrl(p->ctx, 0x438) != (before | mask)) ret = -EIO;
	if (!ret) s->held |= mask;
	p->unlock(p->ctx);
	return ret < 0 ? ret : ret ? -EIO : 0;
}
static inline int lya_vivobus_autodown(const struct lya_dss_chain_io *io, int on)
{
	const struct lya_dss_power_io *p = &io->power;
	unsigned int i, before;
	if (!on) {
		io->write_media(p->ctx, 0x14, 2);
		for (i=0;i<100;i++) {
			if (!(p->read_media(p->ctx,0x18)&2) && !(p->read_media(p->ctx,0x1c)&2)) break;
			io->delay_us(p->ctx);
		}
		if (i==100) return -ETIMEDOUT;
	}
	before=p->read_media(p->ctx,0x170);
	io->write_media(p->ctx,0x170,on ? before&~1U : before|1U);
	if (p->read_media(p->ctx,0x170)!=(on ? before&~1U : before|1U)) return -EIO;
	if (on) {
		io->write_media(p->ctx,0x10,2);
		for(i=0;i<100;i++) {
			if ((p->read_media(p->ctx,0x18)&2) && (p->read_media(p->ctx,0x1c)&2)) break;
			io->delay_us(p->ctx);
		}
		if(i==100) return -ETIMEDOUT;
	}
	return 0;
}
static inline int lya_dss_chain_pin(const struct lya_dss_chain_io *io,
				  struct lya_dss_chain_state *s)
{
	const struct lya_dss_power_io *p;
	unsigned int vote;
	int ret;
	if (!io || !s || !io->parents_pin || !io->parents_health || !io->smc_enable ||
	    !io->write_media || !io->delay_us) return -EINVAL;
	p=&io->power;
	if (!p->resources_ready || !p->lock || !p->unlock || !p->read_sctrl || !p->write_sctrl || !p->read_media) return -EINVAL;
	if(s->faulted) return -EIO;
	ret=p->resources_ready(p->ctx);
	if(ret) return ret<0 ? ret : -EIO;
	if(s->dss.held) {
		ret=io->parents_health(p->ctx);
		if(ret) goto fault;
		ret=p->lock(p->ctx);
		if(ret) return ret<0 ? ret : -EIO;
		vote=p->read_sctrl(p->ctx,0x438);
		ret=(vote&0x15)==0x15 && !(p->read_media(p->ctx,0x38)&0xc0) ? 0 : -EIO;
		p->unlock(p->ctx);
		if(ret) goto fault;
		return 0;
	}
	ret=lya_dss_chain_vote(io,s,0);
	if(ret) { if(!s->attempted) return ret; goto fault; }
	/* Only MEDIA1's firmware lease permits the following MEDIA1 MMIO. */
	ret=io->parents_pin(p->ctx);
	if(ret) goto fault;
	s->parents=1;
	ret=lya_vivobus_autodown(io,0);
	if(ret) goto fault;
	ret=lya_dss_chain_vote(io,s,2);
	if(ret) goto fault;
	ret=lya_vivobus_autodown(io,1);
	if(ret) goto fault;
	ret=io->parents_health(p->ctx);
	if(ret) goto fault;
	ret=lya_dss_power_adopt(p,&s->dss);
	if(ret) goto fault;
	s->held|=1U<<4;
	return 0;
fault:
	s->faulted=1;
	return ret<0 ? ret : -EIO;
}
#endif
