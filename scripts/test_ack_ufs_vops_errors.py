#!/usr/bin/env python3
"""Exercise actual ACK HCE/power functions, with/without the draft opt-in patch."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
OUT = BASE / 'ufs-port/vops-error-test'
PATCH = ROOT / 'device/huawei/lya/ack/ufs/0003-hce-power-error-opt-in.patch'
PRE_LINK_PATCH = PATCH.with_name('0001-pre-link-error-opt-in.patch')

STUBS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#define PRE_CHANGE 0
#define POST_CHANGE 1
#define UFSHCI_QUIRK_BROKEN_HCE 1U
#define UFSHCD_QUIRK_VOPS_ERRORS_FATAL (1U << 30)
#define REG_CONTROLLER_ENABLE 0
#define CONTROLLER_ENABLE 1
#define UFSHCD_UIC_MASK 3
#define dev_err(...) ((void)0)
enum ufshcd_pmc_policy { TEST_POLICY };
struct ufs_pa_layer_attr { int unused; };
struct ufs_hba_variant_params { int hba_enable_delay_us; };
struct ufs_hba {
    unsigned int quirks;
    int pre, post, reset, enable, wait_fail, dme, pre_after;
    int pre_calls, post_calls, starts, stops, waits, resets, enables, changes;
    bool active;
    struct ufs_hba_variant_params *vps;
    char trace[128];
};
static struct ufs_hba *current;
static void event(struct ufs_hba *h, char e) {
    size_t n = strlen(h->trace); assert(n + 1 < sizeof(h->trace));
    h->trace[n] = e; h->trace[n + 1] = 0;
}
static bool ufshcd_is_hba_active(struct ufs_hba *h) { return h->active; }
static void ufshcd_hba_stop(struct ufs_hba *h) { event(h,'T'); h->stops++; h->active=false; }
static void ufshcd_set_link_off(struct ufs_hba *h) { event(h,'L'); }
static int ufshcd_vops_hce_enable_notify(struct ufs_hba *h, int stage) {
    if (stage == PRE_CHANGE) {
        event(h,'p'); h->pre_calls++;
        return h->pre_calls >= h->pre_after ? h->pre : 0;
    }
    event(h,'q'); h->post_calls++; return h->post;
}
static void ufshcd_hba_start(struct ufs_hba *h) { event(h,'S'); h->starts++; h->active=true; }
static void ufshcd_delay_us(int delay, int slack) { assert(delay==10&&slack==100); event(current,'U'); }
static int ufshcd_wait_for_register(struct ufs_hba *h, int reg, int mask, int val, int interval, int timeout) {
    assert(reg==0&&mask==1&&val==1&&interval==1000&&timeout==50);
    event(h,'W'); return ++h->waits <= h->wait_fail ? -ETIMEDOUT : 0;
}
static void ufshcd_enable_intr(struct ufs_hba *h, int mask) { assert(mask==3); event(h,'I'); }
static int ufshcd_dme_reset(struct ufs_hba *h) { event(h,'R'); h->resets++; return h->reset; }
static int ufshcd_dme_enable(struct ufs_hba *h) { event(h,'E'); h->enables++; return h->enable; }
static int ufshcd_vops_pwr_change_notify(struct ufs_hba *h, int stage, struct ufs_pa_layer_attr *p) {
    assert(p); return ufshcd_vops_hce_enable_notify(h,stage);
}
static int ufshcd_dme_change_power_mode(struct ufs_hba *h, struct ufs_pa_layer_attr *p, enum ufshcd_pmc_policy policy) {
    assert(p&&policy==TEST_POLICY); event(h,'D'); h->changes++; return h->dme;
}
'''

MAIN = r'''
static struct ufs_hba_variant_params params = { .hba_enable_delay_us = 10 };
static unsigned int cases;
static void hce_case(bool broken, int pre, int post, int waits, int reset, int enable, bool active) {
    struct ufs_hba original = { .quirks=broken?UFSHCI_QUIRK_BROKEN_HCE:0,
        .pre=pre,.post=post,.wait_fail=waits,.reset=reset,.enable=enable,
        .pre_after=1,.active=active,.vps=&params };
    struct ufs_hba patched = original, strict = original;
    current=&original; int old_ret=baseline_enable(&original);
    current=&patched; int new_ret=patched_enable(&patched);
    assert(old_ret==new_ret&&!strcmp(original.trace,patched.trace)); cases++;
    strict.quirks |= UFSHCD_QUIRK_VOPS_ERRORS_FATAL;
    current=&strict; int ret=patched_enable(&strict);
    int expected = pre ? pre : (broken ? (reset ? reset : (enable ? enable : post)) : (waits==3 ? -EIO : post));
    assert(ret==expected);
    if(pre) assert(strict.pre_calls==1&&!strict.starts&&!strict.resets&&!strict.enables&&!strict.post_calls);
    else if(broken) {
        assert(strict.resets==1&&strict.enables==!reset);
        assert(strict.post_calls==(!reset&&!enable));
    } else {
        assert(strict.starts==(waits<3?waits+1:3));
        assert(strict.post_calls==(waits<3));
    }
    cases++;
}
static void power_case(bool opt, int pre, int post, int dme) {
    struct ufs_pa_layer_attr attr={0};
    struct ufs_hba h={.quirks=opt?UFSHCD_QUIRK_VOPS_ERRORS_FATAL:0,.pre=pre,.post=post,.dme=dme,.pre_after=1};
    int ret=patched_power(&h,&attr,TEST_POLICY);
    int expected=opt&&pre?pre:(dme?dme:(opt?post:0));
    assert(ret==expected&&h.pre_calls==1);
    assert(h.changes==!(opt&&pre));
    assert(h.post_calls==(!(opt&&pre)&&!dme));
    if(!opt) {
        struct ufs_hba old={.pre=pre,.post=post,.dme=dme,.pre_after=1};
        assert(baseline_power(&old,&attr,TEST_POLICY)==ret&&!strcmp(old.trace,h.trace));
    }
    cases++;
}
int main(void) {
    const int errors[]={0,-EIO,7};
    for(int broken=0;broken<2;broken++)for(int a=0;a<3;a++)for(int b=0;b<3;b++)
    for(int waits=0;waits<4;waits++)for(int r=0;r<2;r++)for(int e=0;e<2;e++)for(int active=0;active<2;active++)
        hce_case(broken,errors[a],errors[b],waits,r?-ETIMEDOUT:0,e?-ENODEV:0,active);
    for(int opt=0;opt<2;opt++)for(int a=0;a<3;a++)for(int b=0;b<3;b++)for(int c=0;c<3;c++)
        power_case(opt,errors[a],errors[b],errors[c]);
    /* A second-attempt callback failure must stop further HCE retries. */
    struct ufs_hba h={.quirks=UFSHCD_QUIRK_VOPS_ERRORS_FATAL,.pre=-EIO,.pre_after=2,.wait_fail=1,.vps=&params};
    current=&h; assert(patched_enable(&h)==-EIO&&h.starts==1&&h.pre_calls==2&&!h.post_calls); cases++;
    printf("ACTUAL_ACK_VOPS_ERROR_TEST_PASS %u cases\n",cases);
}
'''


def extract(text, signature):
    start = text.index(signature)
    end = text.index('{', start) + 1
    depth = 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    paths = ['drivers/ufs/core/ufshcd.c', 'include/ufs/ufshcd.h']
    with tempfile.TemporaryDirectory(prefix='lya-vops-') as tmp:
        temp = Path(tmp)
        for name in paths:
            dest = temp / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(BASE / 'common' / name, dest)
        subprocess.run(['git', 'apply', str(PRE_LINK_PATCH)], cwd=temp, check=True)
        subprocess.run(['git', 'apply', str(PATCH)], cwd=temp, check=True)
        chunks = []
        for label, source in [('baseline', BASE / 'common'), ('patched', temp)]:
            text = (source / paths[0]).read_text()
            parts = [extract(text, signature) for signature in [
                'static int ufshcd_hba_execute_hce(', 'int ufshcd_hba_enable(',
                'int ufshcd_change_power_mode(']]
            chunk = '\n'.join(parts).replace('ufshcd_hba_execute_hce(', label + '_hce(')
            chunk = chunk.replace('ufshcd_hba_enable(', label + '_enable(')
            chunk = chunk.replace('ufshcd_change_power_mode(', label + '_power(')
            chunks.append(chunk)
        header = (temp / paths[1]).read_text()
        assert 'UFSHCD_QUIRK_VOPS_ERRORS_FATAL\t\t= 1U << 30,' in header
        test = OUT / 'test.c'
        test.write_text(STUBS + '\n'.join(chunks) + MAIN)
        exe = OUT / 'test'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                        '-fsanitize=undefined', str(test), '-o', str(exe)], check=True)
        result = subprocess.check_output([str(exe)], text=True)
        tested_core = {p: hashlib.sha256((temp / p).read_bytes()).hexdigest() for p in paths}
    inputs = [PRE_LINK_PATCH, PATCH, Path(__file__), test, *(BASE / 'common' / p for p in paths)]
    report = dict(status='actual_ack_hce_and_power_functions_host_tests_passed',
                  case_count=int(result.split()[-2]), stdout=result,
                  inputs={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs},
                  tested_patched_core_sha256=tested_core,
                  prepared_core_matches_tested_patch=all((BASE/'ufs-kernel'/p).exists() and
                      hashlib.sha256((BASE/'ufs-kernel'/p).read_bytes()).hexdigest()==digest
                      for p,digest in tested_core.items()), hardware_tested=False,
                  limits=['Actual core function bodies with mocked MMIO, UIC and callbacks.',
                          'Post-notify failures can leave hardware enabled or a completed power transition; the caller must recover.',
                          'No variant selects the opt-in quirk, and the ready DT-lifetime image is unchanged.'])
    (ROOT / 'reports/kernel-ack-ufs-vops-error-tests.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result, end='')


if __name__ == '__main__':
    main()
