/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_DIRECT_H
#define LYA_DSS_DIRECT_H
#include <linux/errno.h>
#include <linux/types.h>
#include "lya-dss-format.h"

/* Experimental register sequence only. The caller must serialize commits,
 * wait for the producer fence, prove that the whole buffer is physically
 * contiguous and pinned, and retain it until a verified display completion.
 * This code neither creates a DRM event nor releases any buffer. It is not
 * connected to a live driver and has not been validated on hardware.
 */
enum lya_direct_bank { LYA_DIRECT_RDMA, LYA_DIRECT_MCTL, LYA_DIRECT_SMMU,
		       LYA_DIRECT_LDI };
struct lya_direct_io {
	void *ctx;
	u32 (*read)(void *ctx, enum lya_direct_bank bank, u32 offset);
	void (*write)(void *ctx, enum lya_direct_bank bank, u32 offset, u32 value);
	void (*sync_io)(void *ctx);
};
struct lya_direct_frame {
	u64 dma_address;
	u64 physical_address;
	u64 size;
	u32 expected_current_address;
	u32 pitch;
	u32 fourcc;
	bool defer_refresh;
	bool flush_overlay;
	bool flush_pipeline;
	/* Qualify new geometry only on the current full-size pinned park. */
	bool fhd_active;
	bool qualify_fhd;
};
#ifdef __KERNEL__
int lya_dss_direct_execute(const struct lya_direct_io *io,
			   const struct lya_direct_frame *frame);
#endif

static inline bool lya_direct_geometry_matches(u32 x_end, u32 y_end, bool fhd)
{
	return fhd ? x_end == 269 && y_end == 2339 : x_end == 359 && y_end == 3119;
}

static inline int lya_direct_present(const struct lya_direct_io *io,
				     const struct lya_direct_frame *f)
{
	u32 ctrl, dfc, ctrl_new, dfc_new, mutex, chan, flush, ov_oen, ov_flush = 0;
	u64 needed;
	u32 x_end, y_end;
	bool small_buffer;

	if (!io || !f || !io->read || !io->write || !io->sync_io)
		return -EINVAL;
	if (f->qualify_fhd && (!f->flush_pipeline ||
	    f->dma_address != f->expected_current_address))
		return -EINVAL;
	small_buffer = f->fhd_active && !f->qualify_fhd;
	if (!f->pitch || (f->pitch & 15) || f->pitch < (small_buffer ? 1080U : 1440U) * 4U ||
	    f->pitch / 16U > 0xffffU || f->dma_address != f->physical_address ||
	    (f->dma_address & 15) || f->dma_address < 0x8000ULL)
		return -EINVAL;
	needed = (u64)f->pitch * (small_buffer ? 2340U : 3120U);
	if (f->size < needed || f->dma_address >= (1ULL << 32) ||
	    needed > (1ULL << 32) - f->dma_address)
		return -ERANGE;
	ctrl = io->read(io->ctx, LYA_DIRECT_RDMA, 0x1c);
	dfc = io->read(io->ctx, LYA_DIRECT_RDMA, 0x10c);
	if (lya_dss_format_registers(f->fourcc, ctrl, dfc, &ctrl_new, &dfc_new))
		return -EINVAL;
	/* Only the park can span the initial full-size to FHD latch. */
	x_end = io->read(io->ctx, LYA_DIRECT_RDMA, 0x08);
	y_end = io->read(io->ctx, LYA_DIRECT_RDMA, 0x0c);
	if (!lya_direct_geometry_matches(x_end, y_end, f->fhd_active) &&
	    !(f->qualify_fhd && lya_direct_geometry_matches(x_end, y_end, true)))
		return -ENODEV;
	if ((ctrl != 0x28 && ctrl != 0x30) || !f->expected_current_address ||
	    io->read(io->ctx, LYA_DIRECT_RDMA, 0x60) != f->expected_current_address ||
	    io->read(io->ctx, LYA_DIRECT_RDMA, 0x00) ||
	    io->read(io->ctx, LYA_DIRECT_RDMA, 0x04) ||
	    io->read(io->ctx, LYA_DIRECT_RDMA, 0xd4) != 0xf001 ||
	    io->read(io->ctx, LYA_DIRECT_RDMA, 0xd8))
		return -ENODEV;
	/* Diagnostic only: require both the global bypass bit and the bypass bit
	 * for the physical D2 channel's stream 21. Huawei's V501 table maps the
	 * observed RDMA at offset 0x50000 to row 6, which uses stream 21. Rows
	 * 0..3 belong to the different RDMA at offset 0x52000. Never assume the
	 * firmware's page tables map a newly allocated buffer.
	 */
	if (!(io->read(io->ctx, LYA_DIRECT_SMMU, 0x00) & 1) ||
	    !(io->read(io->ctx, LYA_DIRECT_SMMU, 0x74) & 1))
		return -ENODEV;
	mutex = io->read(io->ctx, LYA_DIRECT_MCTL, 0x804);
	chan = io->read(io->ctx, LYA_DIRECT_MCTL, 0x848);
	flush = io->read(io->ctx, LYA_DIRECT_MCTL, 0x118);
	ov_oen = io->read(io->ctx, LYA_DIRECT_MCTL, 0x178);
	if (f->flush_overlay || f->flush_pipeline)
		ov_flush = io->read(io->ctx, LYA_DIRECT_MCTL, 0x128);
	/* Both exact values retain OVL0 (bit 8). The working firmware was
	 * observed with 0x102; preserve bit 1 and never write this register.
	 */
	if ((mutex & 1) || !(chan & 1) || (ov_oen != 0x100 && ov_oen != 0x102))
		return -EBUSY;
	/* OVL0 MCTL lock -> D2 RDMA/DFC -> channel flush -> unlock -> refresh. */
	io->write(io->ctx, LYA_DIRECT_MCTL, 0x804, mutex | 1);
	io->sync_io(io->ctx);
	io->write(io->ctx, LYA_DIRECT_MCTL, 0x848, chan | 1);
	io->write(io->ctx, LYA_DIRECT_RDMA, 0x1c, ctrl_new);
	io->write(io->ctx, LYA_DIRECT_RDMA, 0x60, (u32)f->dma_address);
	io->write(io->ctx, LYA_DIRECT_RDMA, 0x64, f->pitch / 16U);
	io->write(io->ctx, LYA_DIRECT_RDMA, 0x10c, dfc_new);
	io->write(io->ctx, LYA_DIRECT_MCTL, 0x118, flush | 1);
	/* Huawei first-block pipeline flush is 0xd in the low nibble.
	 * Issue it under the same MCTL mutex as the first reconstructed frame.
	 * The separate overlay-only diagnostic retains its old bit0 request. */
	if (f->flush_overlay || f->flush_pipeline)
		io->write(io->ctx, LYA_DIRECT_MCTL, 0x128, f->flush_pipeline ? ((ov_flush & ~0xfU) | 0xdU) : (ov_flush | 1));
	io->sync_io(io->ctx);
	io->write(io->ctx, LYA_DIRECT_MCTL, 0x804, mutex & ~1U);
	io->sync_io(io->ctx);
	if (!f->defer_refresh) {
		io->write(io->ctx, LYA_DIRECT_LDI, 0x48,
			  io->read(io->ctx, LYA_DIRECT_LDI, 0x48) | 1);
		io->sync_io(io->ctx);
		io->write(io->ctx, LYA_DIRECT_LDI, 0x24,
			  io->read(io->ctx, LYA_DIRECT_LDI, 0x24) | 1);
		io->sync_io(io->ctx);
	}
	return 0;
}
#endif
