/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_AIF_H
#define LYA_BOE_AIF_H
#include "lya-boe-dpp-dbuf.h"
/* One linear D2 layer on OVL0 selects AXI1 in both V501 bandwidth handlers.
 * Own only channel6's route bit. Credit policy and unused AIF1 stay inherited.
 * This is routing initialization, never evidence that DMA has retired. */
static inline int lya_boe_aif_initialize(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 unsigned int mutex,ctrl;
 int ret,end;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(state->staged)return -EBUSY;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x7d024)&1)||(io->read(io->ctx,0x7840)&1))return -EBUSY;
 mutex=io->read(io->ctx,0x10804);if(mutex&1)return -EBUSY;
 ctrl=io->read(io->ctx,0x5001c);
 if((ctrl!=0x28 && ctrl!=0x30)||io->read(io->ctx,0x50020))return -ENODEV;
 state->staged=1;
 io->write(io->ctx,0x10804,mutex|1);
 if(!(io->read(io->ctx,0x10804)&1)){if(bad)*bad=0x10804;ret=-EIO;goto restore;}
 ret=lya_pipeline_view(io,0x7840,1);if(ret && bad)*bad=0x7840;
 if(!ret){
  ctrl=io->read(io->ctx,0x70c0)|1;
  io->write(io->ctx,0x70c0,ctrl);
  if(io->read(io->ctx,0x70c0)!=ctrl){if(bad)*bad=0x70c0;ret=-EIO;}
 }
restore:
 end=lya_pipeline_view(io,0x7840,0);if(end){if(bad)*bad=0x7840;ret=end;}
 io->write(io->ctx,0x10804,mutex&~1U);
 if(io->read(io->ctx,0x10804)&1){if(bad)*bad=0x10804;ret=-EIO;}
 if(ret)state->faulted=1;
 return ret;
}
static inline int lya_boe_aif_check_active(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 int ret;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(!state->staged)return -EINVAL;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x7840)&1)||(io->read(io->ctx,0x10804)&1)){
  state->faulted=1;return -EIO;
 }
 if(!(io->read(io->ctx,0x70c0)&1)){
  if(bad)*bad=0x70c0;
  state->faulted=1;return -EIO;
 }
 state->staged=0;
 return 0;
}
#endif
