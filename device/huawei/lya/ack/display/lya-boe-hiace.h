/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_HIACE_H
#define LYA_BOE_HIACE_H
#include "lya-boe-dpp-dbuf.h"
/* Newer V501 initialization for installed1440x3120 geometry. ACE and NR
 * remain source-bypassed; no histogram consumer owns the HIACE interrupt.
 * Keep it masked instead of copying Huawei's worker-dependent unmask. */
struct lya_hiace_field { unsigned int offset, mask, value; };
static const struct lya_hiace_field lya_boe_hiace_profile[] = {
	{0x6f008, 0x00000001, 0x00000001},
	{0x6f120, 0x00000001, 0x00000001},
	{0x6f010, 0x00000001, 0x00000001},
	{0x6f208, 0x00000001, 0x00000001},
	{0x6f030, 0xffffffff, 0x0c3005a0},
	{0x6f034, 0xffffffff, 0x01040078},
	{0x6f038, 0xffffffff, 0x29f82111},
	{0x6f03c, 0x00000007, 0x00000003},
	{0x6f220, 0xffffffff, 0x00000000},
	{0x6f100, 0x00000400, 0x00000000},
	{0x6f050, 0xffffffff, 0x4401e000},
	{0x6f054, 0xffffffff, 0x4408c050},
	{0x6f058, 0xffffffff, 0x440ff064},
	{0x6f05c, 0x000000ff, 0x00000080},
	{0x6f060, 0xffffffff, 0x0000f808},
	{0x6f020, 0x00000001, 0x00000001},
	{0x6f018, 0x00000001, 0x00000001},
	{0x6f000, 0xffffffff, 0x00000001},
	{0x6f004, 0x00000001, 0x00000000},
	{0x6f064, 0xffffffff, 0x00000000},
	{0x6f400, 0x00000001, 0x00000001},
	{0x6f410, 0xffffffff, 0x02800333},
	{0x6f414, 0xffffffff, 0x00cd0180},
	{0x6f418, 0xffffffff, 0x00000060},
	{0x6f420, 0xffffffff, 0x001f0016},
	{0x6f430, 0xffffffff, 0x1e1e1f1f},
	{0x6f434, 0xffffffff, 0x00001e1e},
	{0x6f440, 0xffffffff, 0x1e1e1f1f},
	{0x6f444, 0xffffffff, 0x00001e1e},
	{0x6f450, 0xffffffff, 0x1e1e1f1f},
	{0x6f454, 0xffffffff, 0x00001e1e},
	{0x6f460, 0xffffffff, 0x1e1e1f1f},
	{0x6f464, 0xffffffff, 0x00001e1e},
	{0x6f470, 0x0000001f, 0x00000014},
	{0x6f474, 0x000003ff, 0x00000128},
	{0x6f478, 0x00000003, 0x00000001},
	{0x6f480, 0xffffffff, 0x44019000},
	{0x6f484, 0xffffffff, 0x44078050},
	{0x6f488, 0xffffffff, 0x440ff078},
	{0x6f48c, 0x000000ff, 0x00000080},
	{0x6f400, 0x00000001, 0x00000001},
	{0x6f230, 0xffffffff, 0x00000000},
	{0x6f234, 0xffffffff, 0x00000000},
	{0x6f238, 0xffffffff, 0x44ab70da},
	{0x6f23c, 0xffffffff, 0x027c0052},
};
struct lya_hiace_state {
 struct lya_pipeline_state pipeline;
 unsigned int hist_shadow, gamma_shadow;
};
struct lya_hiace_io {
 struct lya_pipeline_io regs;
 int (*wait_gamma)(void *ctx);
};
static inline int lya_hiace_strobe(unsigned int off)
{
 return off==0x6f120 || off==0x6f010 || off==0x6f208 || off==0x6f000;
}
static inline int lya_boe_hiace_initialize(const struct lya_hiace_io *hi,
 struct lya_hiace_state *state, unsigned int *bad)
{
 const struct lya_pipeline_io *io;
 unsigned int i;
 int ret;
 if (!hi || !hi->wait_gamma || !state) return -EINVAL;
 if (state->pipeline.faulted) return -EIO;
 if (state->pipeline.staged) return -EBUSY;
 io=&hi->regs;
 ret=lya_pipeline_guard(io);if(ret) return ret;
 if ((io->read(io->ctx,0x7d024)&1) || (io->read(io->ctx,0x70000)&1)) return -EBUSY;
 state->pipeline.staged=1;
 io->write(io->ctx,0x6f004,io->read(io->ctx,0x6f004)&~1U);
 if (io->read(io->ctx,0x6f004)&1) {if(bad)*bad=0x6f004;ret=-EIO;goto fault;}
 for (i=0;i<sizeof(lya_boe_hiace_profile)/sizeof(lya_boe_hiace_profile[0]);i++) {
  const struct lya_hiace_field *f=&lya_boe_hiace_profile[i];
  unsigned int v=f->value;
  if (f->offset==0x6f020) {
   ret=hi->wait_gamma(io->ctx);
   if (!ret && (io->read(io->ctx,0x6f120)&1)) ret=-EIO;
   if(ret) {if(bad)*bad=0x6f120;goto fault;}
   state->hist_shadow=!io->read(io->ctx,0x6f024);
   state->gamma_shadow=!io->read(io->ctx,0x6f01c);
  }
  if (f->offset==0x6f020) v=state->hist_shadow;
  if (f->offset==0x6f018) v=state->gamma_shadow;
  io->write(io->ctx,f->offset,(io->read(io->ctx,f->offset)&~f->mask)|v);
  if (!lya_hiace_strobe(f->offset) && (io->read(io->ctx,f->offset)&f->mask)!=v) {
   if(bad)*bad=f->offset;
   ret=-EIO;goto fault;
  }
 }
 return 0;
fault:
 state->pipeline.faulted=1;
 return ret;
}
static inline int lya_boe_hiace_check_active(const struct lya_hiace_io *hi,
 struct lya_hiace_state *state, unsigned int *bad)
{
 const struct lya_pipeline_io *io;
 unsigned int i;
 int ret;
 if (!hi || !state) return -EINVAL;
 if (state->pipeline.faulted) return -EIO;
 if (!state->pipeline.staged) return -EINVAL;
 io=&hi->regs;ret=lya_pipeline_guard(io);if(ret)return ret;
 if (io->read(io->ctx,0x70000)&1) {state->pipeline.faulted=1;return -EIO;}
 for(i=0;i<sizeof(lya_boe_hiace_profile)/sizeof(lya_boe_hiace_profile[0]);i++) {
  const struct lya_hiace_field *f=&lya_boe_hiace_profile[i];
  unsigned int v=f->value;
  if (lya_hiace_strobe(f->offset)) continue;
  if (f->offset==0x6f020) v=state->hist_shadow;
  if (f->offset==0x6f018) v=state->gamma_shadow;
  if ((io->read(io->ctx,f->offset)&f->mask)!=v) {
   if(bad)*bad=f->offset;
   state->pipeline.faulted=1;return -EIO;
  }
 }
 state->pipeline.staged=0;
 return 0;
}
#endif
