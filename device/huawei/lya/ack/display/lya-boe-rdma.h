/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_RDMA_H
#define LYA_BOE_RDMA_H
#include "lya-boe-dpp-dbuf.h"
/* Physical D2, 1440x3120 linear32 RGB. Caller supplies validated, pinned
 * storage: immutable park on resume; the direct frame for active checks.
 * No channel reset until other shared channel blocks are reconstructed. */
struct lya_rdma_buffer {
 unsigned long long address, size;
 unsigned int pitch, ctrl;
};
struct lya_rdma_field { unsigned int offset, value; };
static const struct lya_rdma_field lya_boe_rdma_profile[] = {
 {0x50000,0}, {0x50004,0}, {0x50008,LYA_SCAN_WIDTH / 4 - 1}, {0x5000c,LYA_SCAN_LAST_Y},
 {0x50010,0}, {0x50014,0}, {0x50018,LYA_SCAN_LAST_Y}, {0x5001c,0},
 {0x50020,0}, {0x50060,0}, {0x50064,0}, {0x50068,0},
 {0x500d4,0xf001},
};
static inline int lya_boe_rdma_buffer_valid(const struct lya_rdma_buffer *b)
{
 unsigned long long needed;
 if(!b || (b->ctrl!=0x28 && b->ctrl!=0x30) || b->pitch<LYA_SCAN_WIDTH*4 ||
    (b->pitch&15) || b->pitch/16>0xffff || (b->address&15) || b->address<0x8000)return -EINVAL;
 needed=(unsigned long long)b->pitch*LYA_SCAN_HEIGHT;
 if(b->size<needed || b->address>=(1ULL<<32) || needed>(1ULL<<32)-b->address)return -ERANGE;
 return 0;
}
static inline unsigned int lya_boe_rdma_value(unsigned int off,unsigned int value,
 const struct lya_rdma_buffer *b)
{
 if(off==0x5001c)return b->ctrl;
 if(off==0x50060)return (unsigned int)b->address;
 if(off==0x50064)return b->pitch/16;
 return value;
}
static inline int lya_boe_rdma_initialize(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,const struct lya_rdma_buffer *park,unsigned int *bad)
{
 unsigned int i,mutex;
 int ret,end;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(state->staged)return -EBUSY;
 ret=lya_boe_rdma_buffer_valid(park);if(ret)return ret;
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x7d024)&1)||(io->read(io->ctx,0x500d0)&1))return -EBUSY;
 mutex=io->read(io->ctx,0x10804);if(mutex&1)return -EBUSY;
 /* Topology/ownership and physical-address mode remain mandatory. */
 if(io->read(io->ctx,0x50060)!=(unsigned int)park->address ||
    io->read(io->ctx,0x500d4)!=0xf001 || io->read(io->ctx,0x500d8) ||
    !(io->read(io->ctx,0x80000)&1) || !(io->read(io->ctx,0x80074)&1))return -ENODEV;
 state->staged=1;
 io->write(io->ctx,0x10804,mutex|1);
 if(!(io->read(io->ctx,0x10804)&1)){if(bad)*bad=0x10804;ret=-EIO;goto restore;}
 ret=lya_pipeline_view(io,0x500d0,1);
 if(ret && bad)*bad=0x500d0;
 for(i=0;!ret && i<sizeof(lya_boe_rdma_profile)/sizeof(lya_boe_rdma_profile[0]);i++) {
  const struct lya_rdma_field *f=&lya_boe_rdma_profile[i];
  unsigned int v=lya_boe_rdma_value(f->offset,f->value,park);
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
static inline int lya_boe_rdma_check_active(const struct lya_pipeline_io *io,
 struct lya_pipeline_state *state,const struct lya_rdma_buffer *frame,unsigned int *bad)
{
 unsigned int i;
 int ret;
 if(!state)return -EINVAL;
 if(state->faulted)return -EIO;
 if(!state->staged)return -EINVAL;
 ret=lya_boe_rdma_buffer_valid(frame);if(ret){state->faulted=1;return ret;}
 ret=lya_pipeline_guard(io);if(ret)return ret;
 if((io->read(io->ctx,0x500d0)&1)||(io->read(io->ctx,0x10804)&1)){state->faulted=1;return -EIO;}
 for(i=0;i<sizeof(lya_boe_rdma_profile)/sizeof(lya_boe_rdma_profile[0]);i++) {
  const struct lya_rdma_field *f=&lya_boe_rdma_profile[i];
  unsigned int v=lya_boe_rdma_value(f->offset,f->value,frame);
  if(io->read(io->ctx,f->offset)!=v){if(bad)*bad=f->offset;state->faulted=1;return -EIO;}
 }
 state->staged=0;
 return 0;
}
#endif
