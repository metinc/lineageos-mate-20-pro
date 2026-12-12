/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_POWER_VOTE_H
#define LYA_DSS_POWER_VOTE_H
/* Boot-powered DSS adoption from both Huawei get_softreset_state paths.
 * resources_ready() must prove held MEDIA1/VIVOBUS parent leases and one local DSS power
 * broker before MEDIA1 CRG access. lock/unlock use the existing hwspinlock29
 * provider. Never infer those parent leases from SCTRL vote snapshots.
 * This pins the DSS AP vote for the driver's lifetime; cold power-up/down and
 * clearing votes require a full regulator/ATF broker, not this adoption path.
 */
struct lya_dss_power_io {
	void *ctx;
	int (*resources_ready)(void *);
	int (*lock)(void *);
	void (*unlock)(void *);
	unsigned int (*read_sctrl)(void *, unsigned int);
	void (*write_sctrl)(void *, unsigned int, unsigned int);
	unsigned int (*read_media)(void *, unsigned int);
};
struct lya_dss_power_state { unsigned int held, faulted; };

static inline int lya_dss_power_adopt(const struct lya_dss_power_io *io,
				     struct lya_dss_power_state *state)
{
	unsigned int before, after;
	int ret;

	if (!state || !io || !io->resources_ready || !io->lock || !io->unlock ||
	    !io->read_sctrl || !io->write_sctrl || !io->read_media) return -EINVAL;
	if (state->faulted) return -EIO;
	ret = io->resources_ready(io->ctx);
	if (ret) return ret < 0 ? ret : -EIO;
	ret = io->lock(io->ctx);
	if (ret) return ret < 0 ? ret : -EIO;
	/* A negative lock result is an error, never a truthy 'already on'. */
	if (io->read_media(io->ctx, 0x38) & 0xc0) {
		ret = state->held ? -EIO : -EAGAIN;
		if (state->held) state->faulted = 1;
		goto out;
	}
	before = io->read_sctrl(io->ctx, 0x438);
	if (state->held && !(before & (1U << 4))) {
		state->faulted = 1;
		ret = -EIO;
		goto out;
	}
	if (!(before & (1U << 4)))
		io->write_sctrl(io->ctx, 0x438, before | (1U << 4));
	after = io->read_sctrl(io->ctx, 0x438);
	if (after != (before | (1U << 4)) || (io->read_media(io->ctx, 0x38) & 0xc0)) {
		state->faulted = 1;
		ret = -EIO;
		goto out; /* Never clear an uncertain vote or drop parent leases. */
	}
	state->held = 1;
	ret = 0;
out:
	io->unlock(io->ctx);
	return ret;
}
#endif
