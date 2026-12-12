/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_CHANNEL_H
#define LYA_BOE_CHANNEL_H
#include "lya-boe-rdma.h"
#include "lya-boe-dfc.h"

/* V501 D2 reset, followed by the source-derived linear XRGB park profile.
 * Buffer policy comes from the checked silicon reset, not the firmware image.
 * The caller owns the immutable park allocation and the stopped/drained DSS.
 */
struct lya_channel_state {
 unsigned int buffer_ctrl, reset_ctrl, reset_buffer;
 int staged, faulted;
};

static inline int lya_boe_channel_initialize(const struct lya_pipeline_io *io,
 struct lya_channel_state *state, struct lya_pipeline_state *rdma,
 struct lya_pipeline_state *dfc, const struct lya_rdma_buffer *park,
 unsigned int *bad)
{
 unsigned int mutex, buffer, i;
 int ret, end;

 if (!state || !rdma || !dfc) return -EINVAL;
 if (state->faulted || rdma->faulted || dfc->faulted) return -EIO;
 if (state->staged || rdma->staged || dfc->staged) return -EBUSY;
 ret = lya_boe_rdma_buffer_valid(park);
 if (ret) return ret;
 if (park->ctrl != 0x30) return -EINVAL;
 ret = lya_pipeline_guard(io);
 if (ret) return ret;
 if ((io->read(io->ctx, 0x7d024) & 1) ||
     (io->read(io->ctx, 0x500d0) & 1)) return -EBUSY;
 mutex = io->read(io->ctx, 0x10804);
 if (mutex & 1) return -EBUSY;
 /* Prove ownership before discarding the previous register image. */
 if (io->read(io->ctx, 0x50060) != park->address ||
     io->read(io->ctx, 0x5001c) != 0x30 ||
     io->read(io->ctx, 0x5010c) != 0x8a ||
     io->read(io->ctx, 0x500d4) != 0xf001 ||
     io->read(io->ctx, 0x50020) || io->read(io->ctx, 0x500d8) ||
     (io->read(io->ctx, 0x50534) & 1) ||
     !(io->read(io->ctx, 0x80000) & 1) ||
     !(io->read(io->ctx, 0x80074) & 1)) return -ENODEV;
 state->staged = rdma->staged = dfc->staged = 1;
 io->write(io->ctx, 0x10804, mutex | 1);
 if (!(io->read(io->ctx, 0x10804) & 1)) {
  if (bad) *bad = 0x10804;
  ret = -EIO;
  goto restore;
 }
 /* Source pulse; read flushes the first request without assuming it stays set. */
 io->write(io->ctx, 0x50a00, 1);
 (void)io->read(io->ctx, 0x50a00);
 io->write(io->ctx, 0x50a00, 0);
 if (io->read(io->ctx, 0x50a00)) {
  if (bad) *bad = 0x50a00;
  ret = -EIO;
  goto restore;
 }
 ret = lya_pipeline_view(io, 0x500d0, 1);
 if (ret) { if (bad) *bad = 0x500d0; goto restore; }
 state->reset_ctrl = io->read(io->ctx, 0x500d4);
 state->reset_buffer = io->read(io->ctx, 0x50800);
 /* A write/readback of the request alone cannot prove a reset occurred. */
 if (io->read(io->ctx, 0x50060) || state->reset_ctrl != 0xf000 ||
     (io->read(io->ctx, 0x5011c) & 1) ||
     (io->read(io->ctx, 0x50534) & 1)) {
  if (bad) *bad = 0x50a00;
  ret = -EIO;
  goto restore;
 }
 /* Both vendor writers preserve this policy. On this LYA D2 block, a
  * verified channel reset produces 0xc. Require that board contract and use
  * the fresh reset value, so stale boot/previous-frame controls cannot leak in.
  */
 if (state->reset_buffer != 0xc) {
  if (bad) *bad = 0x50800;
  ret = -EIO;
  goto restore;
 }
 buffer = state->buffer_ctrl = state->reset_buffer;
 for (i = 0; i < sizeof(lya_boe_rdma_profile) / sizeof(lya_boe_rdma_profile[0]); i++) {
  const struct lya_rdma_field *f = &lya_boe_rdma_profile[i];
  unsigned int v = lya_boe_rdma_value(f->offset, f->value, park);
  io->write(io->ctx, f->offset, v);
  if (io->read(io->ctx, f->offset) != v) {
   if (bad) *bad = f->offset;
   ret = -EIO;
   goto restore;
  }
 }
 io->write(io->ctx, 0x50800, buffer);
 if (io->read(io->ctx, 0x50800) != buffer) {
  if (bad) *bad = 0x50800;
  ret = -EIO;
  goto restore;
 }
 for (i = 0; i < sizeof(lya_boe_dfc_profile) / sizeof(lya_boe_dfc_profile[0]); i++) {
  const struct lya_dfc_field *f = &lya_boe_dfc_profile[i];
  unsigned int v = f->offset == 0x5010c ? 0x8a : f->value;
  io->write(io->ctx, f->offset, v);
  if (io->read(io->ctx, f->offset) != v) {
   if (bad) *bad = f->offset;
   ret = -EIO;
   goto restore;
  }
 }
restore:
 end = lya_pipeline_view(io, 0x500d0, 0);
 if (end) { if (bad) *bad = 0x500d0; ret = end; }
 io->write(io->ctx, 0x10804, mutex & ~1U);
 if (io->read(io->ctx, 0x10804) & 1) {
  if (bad) *bad = 0x10804;
  ret = -EIO;
 }
 if (ret) state->faulted = rdma->faulted = dfc->faulted = 1;
 return ret;
}

static inline int lya_boe_channel_check_active(const struct lya_pipeline_io *io,
 struct lya_channel_state *state, unsigned int *bad)
{
 int ret;
 if (!state) return -EINVAL;
 if (state->faulted) return -EIO;
 if (!state->staged) return -EINVAL;
 ret = lya_pipeline_guard(io);
 if (ret) return ret;
 if ((io->read(io->ctx, 0x500d0) & 1) ||
     (io->read(io->ctx, 0x10804) & 1)) goto fail;
 if (io->read(io->ctx, 0x50800) != state->buffer_ctrl) {
  if (bad) *bad = 0x50800;
  goto fail;
 }
 if ((io->read(io->ctx, 0x50534) & 1) || io->read(io->ctx, 0x500d8)) {
  if (bad) *bad = 0x50534;
  goto fail;
 }
 state->staged = 0;
 return 0;
fail:
 state->faulted = 1;
 return -EIO;
}
#endif
