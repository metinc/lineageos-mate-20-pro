/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef LYA_DSS_PORCH_WINDOW_H
#define LYA_DSS_PORCH_WINDOW_H
/* Programming opportunity only. The caller records a token AFTER matching
 * frame completion and successful NoC drain. No buffer/fence is released here.
 */
struct lya_porch_token {
 unsigned long long end_seq, active_seq, drain_seq, time_ns;
 unsigned int address;
 int used;
};
struct lya_porch_sample {
 unsigned long long end_seq, active_seq, drain_seq, now_ns;
 unsigned int address, vstate, pending;
 int enabled, available;
};
struct lya_porch_io {
 void *ctx;
 int (*sample)(void *, struct lya_porch_sample *);
 int (*gate_begin)(void *);
 int (*gate_end)(void *);
 int (*stop)(void *);
 int (*restart)(void *);
};
static inline int lya_porch_matches(const struct lya_porch_token *t,
 const struct lya_porch_sample *s, int stopped)
{
 return t->address && t->end_seq && t->drain_seq && s->available &&
  s->end_seq == t->end_seq && s->active_seq == t->active_seq &&
  s->drain_seq == t->drain_seq && s->address == t->address &&
  s->now_ns >= t->time_ns && s->now_ns - t->time_ns <= 500000ULL &&
  !(s->pending & 0x1086) && /* TE, active-start, frame-end or underflow */
  /* The drain's LDI restart can enter VSW/VBP before the next TE. Require
   * an exact blanking state; VACTIVE and WAIT_TE are not opportunities. */
  (stopped ? !s->enabled : (s->enabled &&
   (s->vstate == 0x2 || s->vstate == 0x4 || s->vstate == 0x40)));
}
/* 1: stopped LDI and IRQ gate remain owned for normal programming.
 * 0: no opportunity; use the ordinary path. Negative: fail the transaction.
 * Every failed gated attempt consumes its token and restores both owners.
 */
static inline int lya_porch_try(const struct lya_porch_io *io,
 struct lya_porch_token *t)
{
 struct lya_porch_sample s;
 int ret, end, stopped = 0;

 if (!io || !t || !io->sample || !io->gate_begin || !io->gate_end ||
     !io->stop || !io->restart) return -EINVAL;
 if (t->used) return 0;
 ret = io->sample(io->ctx, &s);
 if (ret) return ret;
 if (!lya_porch_matches(t, &s, 0)) return 0;
 ret = io->gate_begin(io->ctx);
 if (ret) return ret;
 t->used = 1;
 ret = io->sample(io->ctx, &s);
 if (ret) goto out;
 if (!lya_porch_matches(t, &s, 0)) goto out;
 /* Restart even if stop readback fails: the write may have taken effect. */
 stopped = 1;
 ret = io->stop(io->ctx);
 if (ret) goto out;
 ret = io->sample(io->ctx, &s);
 if (ret) goto out;
 if (lya_porch_matches(t, &s, 1)) return 1;
out:
 if (stopped) {
  end = io->restart(io->ctx);
  if (end) ret = end;
 }
 end = io->gate_end(io->ctx);
 return end ? end : ret;
}
#endif
