#!/usr/bin/env python3
"""Exercise extracted ADS receive ownership helpers with host provider stand-ins."""
import argparse
import json
from pathlib import Path
import subprocess

from build_ack_modem_rnic_check import ROOT, sha
from test_ack_appvcom_startup import function


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('build', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    build, out = args.build.resolve(), args.output.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        parser.error('test outputs must remain under work/')
    rows = json.loads((build / 'commands.json').read_text())
    row = next(row for row in rows if row['source'].endswith('/AdsDownLink.c'))
    source = build / 'source' / row['source']
    if row['exit_code'] or sha(source) != row['patched_sha256']:
        raise SystemExit('Requires unchanged successful ADS compilation')
    text = source.read_text(encoding='latin1')
    out.mkdir(parents=True, exist_ok=False)
    unit = out / 'ownership.c'
    unit.write_bytes((PROVIDERS + '\n'.join(function(text, sig) for sig in (
        'static int ADS_DL_TrackBuffer(', 'static IMM_ZC_STRU *ADS_DL_TakeBuffer(',
        'static unsigned long ADS_DL_AdCookie(', 'static void ADS_DL_FreeAdBuffer(',
    )) + CASES).encode('latin1'))
    clang = ROOT / 'work/kernel-ack-6.18/prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    for mode in ([], ['-DCONFIG_NEW_PLATFORM']):
        binary = out / ('wide' if mode else 'legacy')
        subprocess.run([clang, '-Wall', '-Wextra', '-Werror', '-fsanitize=address,undefined',
                        *mode, unit, '-o', binary], check=True)
        subprocess.run([binary], check=True)
    print('ADS receive ownership checks passed for both descriptor types')


PROVIDERS = r'''
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdlib.h>
typedef struct { bool mapped; } IMM_ZC_STRU;
typedef struct {
#ifdef CONFIG_NEW_PLATFORM
    void *OutPtr1;
#else
    uint32_t u32OutPtr1;
#endif
} IPF_AD_DESC_S;
static struct {
    unsigned long key;
    IMM_ZC_STRU *skb;
    bool locked;
} ads_dl_owners;
static bool fail_insert;
static unsigned unmaps, frees;
#define GFP_ATOMIC 0x20
#define xa_lock_irqsave(xa, flags) do { \
    assert(!(xa)->locked); (xa)->locked = true; (flags) = 42; \
} while (0)
#define xa_unlock_irqrestore(xa, flags) do { \
    assert((xa)->locked && (flags) == 42); (xa)->locked = false; \
} while (0)
static int __xa_insert(void *array, unsigned long key, IMM_ZC_STRU *skb, int gfp)
{
    assert(array == &ads_dl_owners && ads_dl_owners.locked && gfp == GFP_ATOMIC);
    if (fail_insert)
        return -ENOMEM;
    if (ads_dl_owners.skb)
        return -EBUSY;
    ads_dl_owners.key = key;
    ads_dl_owners.skb = skb;
    return 0;
}
static IMM_ZC_STRU *__xa_erase(void *array, unsigned long key)
{
    assert(array == &ads_dl_owners && ads_dl_owners.locked);
    if (key != ads_dl_owners.key)
        return NULL;
    IMM_ZC_STRU *skb = ads_dl_owners.skb;
    ads_dl_owners.skb = NULL;
    return skb;
}
static void ADS_IPF_MemUnmapRequset(IMM_ZC_STRU *skb, unsigned len, unsigned uplink)
{
    assert(!ads_dl_owners.locked && skb->mapped && !len && !uplink);
    skb->mapped = false;
    ++unmaps;
}
static void IMM_ZcFreeAny(IMM_ZC_STRU *skb)
{
    assert(!skb->mapped);
    free(skb);
    ++frees;
}
'''

CASES = r'''
int main(void)
{
#ifdef CONFIG_NEW_PLATFORM
    const unsigned long cookie = 0xb23487654320UL;
    IPF_AD_DESC_S desc = { .OutPtr1 = (void *)cookie };
#else
    const unsigned long cookie = 0x87654320UL;
    IPF_AD_DESC_S desc = { .u32OutPtr1 = cookie };
#endif
    IMM_ZC_STRU *skb = malloc(sizeof(*skb));
    assert(skb);
    skb->mapped = true;
    IMM_ZC_STRU other = { .mapped = true };
    assert(ADS_DL_AdCookie(&desc) == cookie);
    assert(ADS_DL_TrackBuffer(0, skb) == -EINVAL && !ADS_DL_TakeBuffer(0));
    fail_insert = true;
    assert(ADS_DL_TrackBuffer(cookie, skb) == -ENOMEM && !ADS_DL_TakeBuffer(cookie));
    fail_insert = false;
    assert(!ADS_DL_TrackBuffer(cookie, skb));
    assert(ADS_DL_TrackBuffer(cookie, &other) == -EBUSY);
    assert(!ADS_DL_TakeBuffer(cookie + 4) && !unmaps && !frees);
    assert(ADS_DL_TakeBuffer(cookie) == skb);
    assert(!ADS_DL_TakeBuffer(cookie));
    ADS_DL_FreeAdBuffer(&desc);
    assert(!unmaps && !frees);
    assert(!ADS_DL_TrackBuffer(cookie, skb));
    ADS_DL_FreeAdBuffer(&desc);
    ADS_DL_FreeAdBuffer(&desc);
    assert(unmaps == 1 && frees == 1 && !ADS_DL_TakeBuffer(cookie));
    return 0;
}
'''

if __name__ == '__main__':
    main()
