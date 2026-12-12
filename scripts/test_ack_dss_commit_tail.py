#!/usr/bin/env python3
"""Compile the opt-in atomic tail with modeled helper calls and ordering."""
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[1]
src=(root/'device/huawei/lya/ack/display/lya-dss-commit-tail.inc').read_text()
code=r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <errno.h>
struct drm_device {int dummy;};
struct drm_atomic_state {struct drm_device *dev;};
struct drm_mode_config_helper_funcs {void (*atomic_commit_tail)(struct drm_atomic_state *);};
struct lya_boot_display;
struct lya_kms_direct {
    struct drm_atomic_state *retire_owner;
    void *retire_plane;
    int retire_dev_idx, retire_frame, retire_seq, commit_lock;
    int (*check_panel_active)(struct lya_boot_display *);
};
struct lya_boot_display { struct lya_kms_direct *direct; bool faulted; };
static struct lya_kms_direct direct;
static struct lya_boot_display lya = { &direct, false };
static int scenario, released, retired, active, errors, prior;
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p, v) (*(p) = (v))
#define READ_ONCE(v) (v)
#define WRITE_ONCE(v, x) ((v) = (x))
#define drm_err(...) (errors++)
#define pr_info_once(...) ((void)0)
#define tracing_is_on() false
#define trace_printk(...) ((void)0)
#define lockdep_assert_held(p) assert(*(p))
static struct lya_boot_display *to_lya(struct drm_device *dev) { assert(dev); return &lya; }
static void mutex_lock(int *lock) {
    assert(!*lock && direct.retire_owner);
    prior++;
    direct.retire_owner = NULL; /* prior worker retires before waiter returns */
    *lock = 1;
}
static void mutex_unlock(int *lock) { assert(*lock); *lock = 0; }
static void drm_dev_exit(int idx) { assert(idx == 101 && !direct.commit_lock); released++; }
static int n,steps[7];static struct drm_device *expected_dev;static struct drm_atomic_state *expected_state;
#define CHECK(d,s,x) do {assert((d)==expected_dev && (s)==expected_state);steps[n++]=(x);} while(0)
static void drm_atomic_helper_commit_modeset_disables(struct drm_device *d,struct drm_atomic_state *s){CHECK(d,s,1);}
static void drm_atomic_helper_commit_planes(struct drm_device *d,struct drm_atomic_state *s,int flags){
    assert(!flags && !direct.commit_lock);
    CHECK(d,s,2);
    if (scenario >= 2) {
        direct.commit_lock = 1;
        direct.retire_owner = s;
        direct.retire_plane = s;
        direct.retire_frame = 10;
        direct.retire_seq = 20;
        direct.retire_dev_idx = 101;
    }
}
static int lya_kms_finish_frame_locked(struct lya_boot_display *l, void *plane,
                                       int frame, int seq, bool handoff) {
    assert(l == &lya && plane == expected_state && direct.commit_lock);
    assert(n == 5 && frame == 10 && seq == 20 && handoff);
    retired++;
    return scenario == 3 ? -ETIMEDOUT : 0;
}
static int check_active(struct lya_boot_display *l) {
    assert(l == &lya && retired && direct.commit_lock);
    active++;
    return scenario == 4 ? -EIO : 0;
}
static void drm_atomic_helper_commit_modeset_enables(struct drm_device *d,struct drm_atomic_state *s){CHECK(d,s,3);}
static void drm_atomic_helper_fake_vblank(struct drm_atomic_state *s){assert(s==expected_state);steps[n++]=4;}
static void drm_atomic_helper_commit_hw_done(struct drm_atomic_state *s){assert(s==expected_state);steps[n++]=5;}
static void drm_atomic_helper_wait_for_flip_done(struct drm_device *d,struct drm_atomic_state *s){CHECK(d,s,6);}
static void drm_atomic_helper_cleanup_planes(struct drm_device *d,struct drm_atomic_state *s){CHECK(d,s,7);}
''' + src + r'''
int main(void) {
    static struct drm_device dev;
    static struct drm_atomic_state state = { &dev }, previous = { &dev };
    expected_dev = &dev;
    expected_state = &state;
    for (scenario = 0; scenario < 5; scenario++) {
        direct = (struct lya_kms_direct){.check_panel_active = check_active};
        lya.faulted = false;
        n = released = retired = active = prior = errors = 0;
        if (scenario == 1) direct.retire_owner = &previous;
        lya_dss_mode_helpers.atomic_commit_tail(&state);
        assert(n == 7);
        for (int i = 0; i < 7; i++) assert(steps[i] == i + 1);
        assert(prior == (scenario == 1));
        assert(released == (scenario >= 2) && retired == released);
        assert(active == (scenario == 2 || scenario == 4));
        assert(lya.faulted == (scenario >= 3) && errors == lya.faulted);
        assert(!direct.commit_lock && !direct.retire_owner && !direct.retire_plane);
    }
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-tail-') as tmp:
 p=Path(tmp);(p/'test.c').write_text(code)
 subprocess.run(['cc','-std=gnu11','-Wall','-Wextra','-Werror','-DCONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL',str(p/'test.c'),'-o',str(p/'test')],check=True)
 subprocess.run([str(p/'test')],check=True)
print('DSS_FLIP_DONE_TAIL_ORDER_PASSED')
