/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_MCTL_H
#define LYA_BOE_MCTL_H
#include "lya-boe-dpp-dbuf.h"
/* V501 direct command-panel MCTL0, single D2 input at OVL0 layer0.
 * OVL/RDMA geometry still needs separate ownership before cold reset.
 * The native path does not change the inherited low byte of D2 OV_OEN. */
struct lya_mctl_field { unsigned int offset, mask, value; };
static const struct lya_mctl_field lya_boe_mctl_profile[] = {
 {0x10800,0xffffffff,1},
 {0x1080c,0xffffffff,1},
 {0x108e0,0xffffffff,0xb13a00},
 {0x10850,0xffffffff,1},
 {0x10810,0xffffffff,1},
 {0x108e0,0xffffffff,0xb13a00},
 {0x10850,0xffffffff,2},
 {0x10818,0xffffffff,1},
 {0x10948,0xffffffff,0},
 {0x10a48,0xffffffff,0},
 {0x10b48,0xffffffff,0},
 {0x10c48,0xffffffff,0},
 {0x10d48,0xffffffff,0},
 {0x10848,0xffffffff,1},
 {0x10178,0x00000f00,0x100},
 {0x10118,0xffffffff,1},
 {0x10180,0xffffffff,0xffffff6e},
 {0x10128,0xffffffff,0xd},
};
struct lya_mctl_state { struct lya_pipeline_state pipeline; unsigned int adopted; };
static inline int lya_mctl_field_check(const struct lya_pipeline_io *io,
 const struct lya_mctl_field *f, unsigned int *bad)
{
 if ((io->read(io->ctx,f->offset)&f->mask)==f->value) return 0;
 if(bad)*bad=f->offset;
 return -EIO;
}
static inline int lya_boe_mctl_initialize(const struct lya_pipeline_io *io,
 struct lya_mctl_state *state, unsigned int *bad)
{
 unsigned int i,mutex;
 int ret,end=0,locked=0;
 if(!state)return -EINVAL;
 if(state->pipeline.faulted)return -EIO;
 if(state->pipeline.staged)return -EBUSY;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x7d024)&1)||(io->read(io->ctx,0x70000)&1))return -EBUSY;
 mutex=io->read(io->ctx,0x10804);
 if(mutex&1)return -EBUSY;
 /* Adopt only the installed single-layer topology. Later wakes reconstruct
  * this known route instead of depending on retained routing values. */
 if(!state->adopted && io->read(io->ctx,0x10180)!=0xffffff6eU) {
  if(bad)*bad=0x10180;
  return -ENODEV;
 }
 state->adopted=1;state->pipeline.staged=1;
 for(i=0;i<sizeof(lya_boe_mctl_profile)/sizeof(lya_boe_mctl_profile[0]);i++) {
  const struct lya_mctl_field *f=&lya_boe_mctl_profile[i];
  if(i==4) {
   io->write(io->ctx,0x10804,mutex|1);locked=1;
   if(!(io->read(io->ctx,0x10804)&1)){if(bad)*bad=0x10804;ret=-EIO;break;}
  }
  io->write(io->ctx,f->offset,(io->read(io->ctx,f->offset)&~f->mask)|f->value);
  ret=lya_mctl_field_check(io,f,bad);if(ret)break;
 }
 if(locked) {
  io->write(io->ctx,0x10804,mutex&~1U);
  if(io->read(io->ctx,0x10804)&1){if(bad)*bad=0x10804;end=-EIO;}
 }
 if(end)ret=end;
 if(ret)state->pipeline.faulted=1;
 return ret;
}
static inline int lya_boe_mctl_check_active(const struct lya_pipeline_io *io,
 struct lya_mctl_state *state,unsigned int *bad)
{
 unsigned int i;
 int ret;
 if(!state)return -EINVAL;
 if(state->pipeline.faulted)return -EIO;
 if(!state->pipeline.staged)return -EINVAL;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x70000)&1)||(io->read(io->ctx,0x10804)&1)){
  state->pipeline.faulted=1;return -EIO;
 }
 for(i=0;i<sizeof(lya_boe_mctl_profile)/sizeof(lya_boe_mctl_profile[0]);i++) {
  const struct lya_mctl_field *f=&lya_boe_mctl_profile[i];
  /* DBG/TOP have later source writes; flush fields are requests, not
   * stable active routing controls. Existing frame/drain gates prove progress. */
  if(i==2||i==3||f->offset==0x10118||f->offset==0x10128)continue;
  ret=lya_mctl_field_check(io,f,bad);
  if(ret){state->pipeline.faulted=1;return ret;}
 }
 state->pipeline.staged=0;
 return 0;
}
#endif
