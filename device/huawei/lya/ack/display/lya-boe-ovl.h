/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_OVL_H
#define LYA_BOE_OVL_H
#include "lya-boe-dpp-dbuf.h"
/* Single opaque1440x3120 primary at OVL0 layer0. Unused layers are disabled.
 * Caller holds stopped/drained LDI, IRQ/commit and DSS resource leases. */
struct lya_ovl_field { unsigned int offset, value; };
static const struct lya_ovl_field lya_boe_ovl_profile[] = {
 {0x60358,0x1},
 {0x60358,0x0},
 {0x60354,0x4},
 {0x60000,LYA_SCAN_SIZE},
 {0x60004,0x0},
 {0x60008,0x3ff},
 {0x6000c,0x0},
 {0x60010,LYA_SCAN_SIZE},
 {0x60014,0x10001},
 {0x60030,0x0},
 {0x60034,LYA_SCAN_SIZE},
 {0x60048,0x0},
 {0x6004c,0x0},
 {0x60050,0x1004000},
 {0x60054,0x3fc03fc},
 {0x60058,0x1},
 {0x6005c,0x0},
 {0x60060,LYA_SCAN_SIZE},
 {0x60090,0x0},
 {0x60094,0x0},
 {0x600b8,0x0},
 {0x600f0,0x0},
 {0x600f4,0x0},
 {0x60118,0x0},
 {0x60150,0x0},
 {0x60154,0x0},
 {0x60178,0x0},
 {0x601b0,0x0},
 {0x601b4,0x0},
 {0x601d8,0x0},
 {0x60210,0x0},
 {0x60214,0x0},
 {0x60238,0x0},
 {0x60270,0x0},
 {0x60274,0x0},
 {0x60298,0x0},
 {0x602d0,0x0},
 {0x602d4,0x0},
 {0x602f8,0x0},
 {0x60350,LYA_SCAN_LAST_Y << 16},
};
static inline int lya_boe_ovl_initialize(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 unsigned int i,mutex;
 int ret,end;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(state->staged)return -EBUSY;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x7d024)&1)||(io->read(io->ctx,0x60344)&1))return -EBUSY;
 mutex=io->read(io->ctx,0x10804);if(mutex&1)return -EBUSY;
 state->staged=1;
 io->write(io->ctx,0x10804,mutex|1);
 if(!(io->read(io->ctx,0x10804)&1)){if(bad)*bad=0x10804;ret=-EIO;goto restore;}
 for(i=0;i<sizeof(lya_boe_ovl_profile)/sizeof(lya_boe_ovl_profile[0]);i++) {
  const struct lya_ovl_field *f=&lya_boe_ovl_profile[i];
  /* Pulse reset before selecting programming reads; module reset must not
   * invalidate our subsequent read-view selection. */
  if(i==2){ret=lya_pipeline_view(io,0x60344,1);if(ret){if(bad)*bad=0x60344;break;}}
  io->write(io->ctx,f->offset,f->value);
  /* Reset assertion is a request, not a stable control readback.
   * Its deassertion and all subsequent fields must read back exactly. */
  if(i && io->read(io->ctx,f->offset)!=f->value){if(bad)*bad=f->offset;ret=-EIO;break;}
 }
restore:
 end=lya_pipeline_view(io,0x60344,0);if(end){if(bad)*bad=0x60344;ret=end;}
 io->write(io->ctx,0x10804,mutex&~1U);
 if(io->read(io->ctx,0x10804)&1){if(bad)*bad=0x10804;ret=-EIO;}
 if(ret)state->faulted=1;
 return ret;
}
static inline int lya_boe_ovl_check_active(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,unsigned int *bad)
{
 unsigned int i;
 int ret;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(!state->staged)return -EINVAL;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x60344)&1)||(io->read(io->ctx,0x10804)&1)){state->faulted=1;return -EIO;}
 for(i=2;i<sizeof(lya_boe_ovl_profile)/sizeof(lya_boe_ovl_profile[0]);i++) {
  const struct lya_ovl_field *f=&lya_boe_ovl_profile[i];
  if(io->read(io->ctx,f->offset)!=f->value){if(bad)*bad=f->offset;state->faulted=1;return -EIO;}
 }
 state->staged=0;
 return 0;
}
#endif
