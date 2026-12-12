#!/usr/bin/env python3
"""Exercise the generated cfg80211 submission helper's real failure paths."""
from pathlib import Path
import subprocess
import tempfile

import prepare_ack_hi1105_port as prepare

source = (prepare.SOURCE / 'wifi/wal/wal_linux_ioctl.c').read_bytes()
source = prepare.adapt_regdomain(source, 'wal_linux_ioctl.c')
start = source.index(b'static int lya_wiphy_set_regdomain(')
end = source.index(b'\nstatic int wal_regdom_to_kernel(', start)
helper = source[start:end].decode('ascii')

test = r'''
#include <assert.h>
#include <errno.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>
struct wiphy { int unused; };
struct ieee80211_freq_range { unsigned int start_freq_khz, end_freq_khz, max_bandwidth_khz; };
struct ieee80211_reg_rule { struct ieee80211_freq_range freq_range; };
struct ieee80211_regdomain { unsigned int n_reg_rules; struct ieee80211_reg_rule reg_rules[4]; };
#define NL80211_MAX_SUPP_REG_RULES 4
#define GFP_KERNEL 0
#define struct_size(p, member, n) (offsetof(struct ieee80211_regdomain, member) + (n) * sizeof((p)->member[0]))
#define pr_err(...) ((void)0)
static int fail_alloc, submit_result, calls;
static unsigned int submitted_bandwidth;
static void *kmemdup(const void *p, size_t n, int flags) {
    void *q;
    (void)flags;
    if (fail_alloc) return NULL;
    q = malloc(n);
    if (q) memcpy(q, p, n);
    return q;
}
static void kfree(void *p) { free(p); }
static int regulatory_set_wiphy_regd(struct wiphy *w, const struct ieee80211_regdomain *r) {
    (void)w;
    calls++;
    submitted_bandwidth = r->reg_rules[0].freq_range.max_bandwidth_khz;
    return submit_result;
}
''' + helper + r'''
int main(void) {
    struct wiphy w = {0};
    struct ieee80211_regdomain r = {0};
    assert(lya_wiphy_set_regdomain(&w, NULL) == -EINVAL && calls == 0);
    assert(lya_wiphy_set_regdomain(&w, &r) == -EINVAL && calls == 0);
    r.n_reg_rules = 5;
    assert(lya_wiphy_set_regdomain(&w, &r) == -EINVAL && calls == 0);
    r.n_reg_rules = 1;
    r.reg_rules[0].freq_range = (struct ieee80211_freq_range){5170000, 5250000, 160000};
    fail_alloc = 1;
    assert(lya_wiphy_set_regdomain(&w, &r) == -ENOMEM && calls == 0);
    fail_alloc = 0;
    submit_result = -EBUSY;
    assert(lya_wiphy_set_regdomain(&w, &r) == -EBUSY && calls == 1);
    assert(submitted_bandwidth == 80000 && r.reg_rules[0].freq_range.max_bandwidth_khz == 160000);
    submit_result = 0;
    assert(lya_wiphy_set_regdomain(&w, &r) == 0 && calls == 2);
    return 0;
}
'''

with tempfile.TemporaryDirectory(prefix='lya-wifi-regdomain-test-') as directory:
    src = Path(directory) / 'test.c'
    exe = Path(directory) / 'test'
    src.write_text(test)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', str(src), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True)
print('WIFI_REGDOMAIN_SUBMISSION_FAILURE_PATHS_OK')
