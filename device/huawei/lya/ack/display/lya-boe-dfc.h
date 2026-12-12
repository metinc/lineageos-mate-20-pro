/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_DFC_H
#define LYA_BOE_DFC_H
#include "lya-boe-dpp-dbuf.h"
/* Physical D2 RGB primary. Actual old/new online constructors agree; the
 * newer online path sets csc_needed=true, retaining bit expansion3. */
struct lya_dfc_field { unsigned int offset, value; };
static const struct lya_dfc_field lya_boe_dfc_profile[] = {
 {0x50100,(LYA_SCAN_LAST_X << 16) | LYA_SCAN_LAST_Y}, {0x50104,0}, {0x5010c,0},
 {0x50110,0}, {0x50114,0}, {0x50118,1}, {0x5011c,1},
 {0x50120,0}, {0x50124,0}, {0x50140,3},
};
/* Format changes with each direct frame. Validate its pair with RDMA rather
 * than requiring the format present before the first reconstructed frame. */
static inline int lya_boe_dfc_format(const struct lya_pipeline_io *io,
 unsigned int *format)
{
 unsigned int ctrl=io->read(io->ctx,0x5001c),dfc=io->read(io->ctx,0x5010c);
 if(!((ctrl==0x28 && (dfc==0x8c || dfc==0x1a)) ||
      (ctrl==0x30 && (dfc==0x8a || dfc==0x18))))return -ENODEV;
 *format=dfc;
 return 0;
}
static inline int lya_boe_dfc_initialize(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 unsigned int i,mutex,format;
 int ret,end;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(state->staged)return -EBUSY;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x7d024)&1)||(io->read(io->ctx,0x500d0)&1))return -EBUSY;
 mutex=io->read(io->ctx,0x10804);if(mutex&1)return -EBUSY;
 ret=lya_boe_dfc_format(io,&format);if(ret)return ret;
 state->staged=1;
 io->write(io->ctx,0x10804,mutex|1);
 if(!(io->read(io->ctx,0x10804)&1)){if(bad)*bad=0x10804;ret=-EIO;goto restore;}
 ret=lya_pipeline_view(io,0x500d0,1);
 if(ret && bad)*bad=0x500d0;
 for(i=0;!ret && i<sizeof(lya_boe_dfc_profile)/sizeof(lya_boe_dfc_profile[0]);i++) {
  const struct lya_dfc_field *f=&lya_boe_dfc_profile[i];
  unsigned int v=f->offset==0x5010c?format:f->value;
  io->write(io->ctx,f->offset,v);
  if(io->read(io->ctx,f->offset)!=v){if(bad)*bad=f->offset;ret=-EIO;}
 }
restore:
 end=lya_pipeline_view(io,0x500d0,0);if(end){if(bad)*bad=0x500d0;ret=end;}
 io->write(io->ctx,0x10804,mutex&~1U);
 if(io->read(io->ctx,0x10804)&1){if(bad)*bad=0x10804;ret=-EIO;}
 if(ret)state->faulted=1;
 return ret;
}
static inline int lya_boe_dfc_check_active(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 unsigned int i,format;
 int ret;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(!state->staged)return -EINVAL;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x500d0)&1)||(io->read(io->ctx,0x10804)&1)){state->faulted=1;return -EIO;}
 ret=lya_boe_dfc_format(io,&format);
 if(ret){if(bad)*bad=0x5010c;state->faulted=1;return ret;}
 for(i=0;i<sizeof(lya_boe_dfc_profile)/sizeof(lya_boe_dfc_profile[0]);i++) {
  const struct lya_dfc_field *f=&lya_boe_dfc_profile[i];
  unsigned int v=f->offset==0x5010c?format:f->value;
  if(io->read(io->ctx,f->offset)!=v){if(bad)*bad=f->offset;state->faulted=1;return -EIO;}
 }
 state->staged=0;
 return 0;
}
#endif
