/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_BOE_COLOR_LUT_H
#define LYA_BOE_COLOR_LUT_H
#include "lya-boe-dpp-dbuf.h"
struct lya_color_field { unsigned int offset, mask, value, flags; };
#include "lya-boe-color-profile.h"
struct lya_color_state {
    struct lya_pipeline_state pipeline;
    unsigned int selector[3];
    unsigned int failed_expected, failed_read;
    unsigned int verified_words[3];
};
static inline int lya_boe_color_initialize(const struct lya_pipeline_io *io,
        struct lya_color_state *state, unsigned int *bad)
{
    unsigned int i;
    int ret, end;
    if (!state) return -EINVAL;
    if (state->pipeline.faulted) return -EIO;
    if (state->pipeline.staged) return -EBUSY;
    ret=lya_pipeline_guard(io);if (ret) return ret;
    if ((io->read(io->ctx,0x7d024)&1) || (io->read(io->ctx,0x70000)&1)) return -EBUSY;
    /* Huawei reads current selectors before choosing the next LUT bank.
     * Capture active values before switching DPP to programming reads. */
    state->selector[0]=(~io->read(io->ctx,0x70958))&1;
    state->selector[1]=(~io->read(io->ctx,0x709a8))&1;
    state->selector[2]=(~io->read(io->ctx,0x70608))&1;
    state->verified_words[0]=state->verified_words[1]=state->verified_words[2]=0;
    state->pipeline.staged=1;
    ret=lya_pipeline_view(io,0x70000,1);
    if (ret && bad) *bad=0x70000;
    for (i=0;!ret && i<sizeof(lya_boe_color_profile)/sizeof(lya_boe_color_profile[0]);i++) {
        const struct lya_color_field *f=&lya_boe_color_profile[i];
        unsigned int old=f->mask==0xffffffffU?0:io->read(io->ctx,f->offset);
        unsigned int value=f->value, flip=f->flags&3;
        if (flip==2) {
            /* Finish and verify every GMP write in the current programming
             * window before committing its bank selector. */
            unsigned int j;
            for (j=0;j<i;j++) {
                const struct lya_color_field *g=&lya_boe_color_profile[j];
                unsigned int observed;
                if (!(g->flags&8)) continue;
                observed=io->read(io->ctx,g->offset);
                if ((observed&g->mask)!=g->value) {
                    state->failed_expected=g->value;state->failed_read=observed;
                    if (bad) *bad=g->offset;
                    ret=-EIO;break;
                }
                state->verified_words[2]++;
            }
            if (ret) break;
        }
        if (flip) value=state->selector[flip-1];
        io->write(io->ctx,f->offset,(old&~f->mask)|value);
        /* Complete the full GMP upload before verifying its programming
         * window above, immediately before selector commitment. */
        unsigned int observed=(f->flags&8)?value:io->read(io->ctx,f->offset);
        if (!(f->flags&8) && (observed&f->mask)!=value) {
            state->failed_expected=value;state->failed_read=observed;
            if (bad) *bad=f->offset;
            state->pipeline.faulted=1;ret=-EIO;
        } else if ((f->flags&16) && !(f->flags&8)) {
            state->verified_words[f->offset<0x78000?0:1]++;
        }
    }
    end=lya_pipeline_view(io,0x70000,0);
    if (end) {ret=end;if (bad) *bad=0x70000;}
    if (ret) state->pipeline.faulted=1;
    return ret;
}
static inline int lya_boe_color_check_active(const struct lya_pipeline_io *io,
        struct lya_color_state *state, unsigned int *bad)
{
    unsigned int i;
    int ret;
    if (!state) return -EINVAL;
    if (state->pipeline.faulted) return -EIO;
    if (!state->pipeline.staged) return -EINVAL;
    if (state->verified_words[0]!=387 || state->verified_words[1]!=387 || state->verified_words[2]!=9826) {state->pipeline.faulted=1;return -EIO;}
    ret=lya_pipeline_guard(io);if (ret) return ret;
    if (io->read(io->ctx,0x70000)&1) {state->pipeline.faulted=1;return -EIO;}
    for (i=0;i<sizeof(lya_boe_color_profile)/sizeof(lya_boe_color_profile[0]);i++) {
        const struct lya_color_field *f=&lya_boe_color_profile[i];
        unsigned int flip=f->flags&3, value=flip?state->selector[flip-1]:f->value;
        if (!(f->flags&4) || (f->flags&16)) continue;
        unsigned int observed=io->read(io->ctx,f->offset);
        if ((observed&f->mask)!=value) {
            state->failed_expected=value;state->failed_read=observed;
            if (bad) *bad=f->offset;
            state->pipeline.faulted=1;return -EIO;
        }
    }
    state->pipeline.staged=0;
    return 0;
}
#endif
