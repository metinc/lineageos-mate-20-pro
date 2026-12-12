/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_MIF_H
#define LYA_BOE_MIF_H
#include "lya-boe-dpp-dbuf.h"
/* Physical D2 is V501 MIF channel6. Own only its physical-address controls
 * plus the shared enable bit/reload request; leave other channels untouched.
 * These registers never establish DMA retirement. */
struct lya_mif_field { unsigned int offset, mask, value; };
static const struct lya_mif_field lya_boe_mif_profile[] = {
 {0xa000,1,1}, {0xa0e0,1,1}, {0xaa00,1,1},
 {0xa0e4,0xffffffff,0x20}, {0xa0e8,0xffffffff,0},
 {0xa0ec,0xffffffff,0}, {0xa0f0,0xffffffff,0}, {0xa0f4,0xffffffff,0},
};
static inline int lya_boe_mif_initialize(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 unsigned int i,mutex,ctrl;
 int ret,end;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(state->staged)return -EBUSY;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x7d024)&1)||(io->read(io->ctx,0xa504)&1))return -EBUSY;
 mutex=io->read(io->ctx,0x10804);if(mutex&1)return -EBUSY;
 ctrl=io->read(io->ctx,0x5001c);
 if((ctrl!=0x28 && ctrl!=0x30) || io->read(io->ctx,0x50020) ||
    !(io->read(io->ctx,0x80000)&1) || !(io->read(io->ctx,0x80074)&1))return -ENODEV;
 state->staged=1;
 io->write(io->ctx,0x10804,mutex|1);
 if(!(io->read(io->ctx,0x10804)&1)){if(bad)*bad=0x10804;ret=-EIO;goto restore;}
 ret=lya_pipeline_view(io,0xa504,1);if(ret && bad)*bad=0xa504;
 for(i=0;!ret && i<sizeof(lya_boe_mif_profile)/sizeof(lya_boe_mif_profile[0]);i++) {
  const struct lya_mif_field *f=&lya_boe_mif_profile[i];
  io->write(io->ctx,f->offset,(io->read(io->ctx,f->offset)&~f->mask)|f->value);
  /* CMD_RELOAD is a request, not stable completion status. */
  if(f->offset!=0xaa00 && (io->read(io->ctx,f->offset)&f->mask)!=f->value){if(bad)*bad=f->offset;ret=-EIO;}
 }
restore:
 end=lya_pipeline_view(io,0xa504,0);if(end){if(bad)*bad=0xa504;ret=end;}
 io->write(io->ctx,0x10804,mutex&~1U);
 if(io->read(io->ctx,0x10804)&1){if(bad)*bad=0x10804;ret=-EIO;}
 if(ret)state->faulted=1;
 return ret;
}
static inline int lya_boe_mif_check_active(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 unsigned int i;
 int ret;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(!state->staged)return -EINVAL;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0xa504)&1)||(io->read(io->ctx,0x10804)&1)){state->faulted=1;return -EIO;}
 for(i=0;i<sizeof(lya_boe_mif_profile)/sizeof(lya_boe_mif_profile[0]);i++) {
  const struct lya_mif_field *f=&lya_boe_mif_profile[i];
  if(f->offset==0xaa00)continue;
  if((io->read(io->ctx,f->offset)&f->mask)!=f->value){if(bad)*bad=f->offset;state->faulted=1;return -EIO;}
 }
 state->staged=0;
 return 0;
}
#endif
