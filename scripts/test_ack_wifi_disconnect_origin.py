#!/usr/bin/env python3
"""Compile the actual staged cfg80211 wrapper with a recording callback."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / 'work/lya-hi1103-kbuild/hi1105/platform/oal/oal_cfg80211.c').read_bytes()
start = source.index(b'uint32_t oal_cfg80211_disconnected(')
brace = source.index(b'{', start)
depth = 0
for i in range(brace, len(source)):
    if source[i] == ord('{'):
        depth += 1
    elif source[i] == ord('}'):
        depth -= 1
        if depth == 0:
            end = i + 1
            break
else:
    raise ValueError('wrapper end not found')

prefix = b'''#include <stdint.h>
#include <stdbool.h>
#include <assert.h>
#define KERNEL_VERSION(a,b,c) (((a) << 16) | ((b) << 8) | (c))
#define LINUX_VERSION_CODE KERNEL_VERSION(6,18,32)
#define OAL_SUCC 0
typedef struct { int unused; } oal_net_device_stru;
typedef int oal_gfp_enum_uint8;
static unsigned calls;
static bool observed;
static uint16_t reason_seen;
static void cfg80211_disconnected(oal_net_device_stru *dev, uint16_t reason,
    uint8_t *ie, uint32_t len, bool local, int gfp) {
    (void)dev; (void)ie; (void)len; (void)gfp;
    ++calls; observed = local; reason_seen = reason;
}
'''
suffix = b'''
int main(void) {
    oal_net_device_stru dev = {0};
    assert(oal_cfg80211_disconnected(&dev, 34, 0, 0, false, 0) == OAL_SUCC);
    assert(calls == 1 && !observed && reason_seen == 34);
    assert(oal_cfg80211_disconnected(&dev, 3, 0, 0, true, 0) == OAL_SUCC);
    assert(calls == 2 && observed && reason_seen == 3);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-wifi-origin-') as directory:
    tmp = Path(directory)
    (tmp / 'wrapper.c').write_bytes(prefix + source[start:end] + suffix)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    str(tmp / 'wrapper.c'), '-o', str(tmp / 'test')], check=True)
    subprocess.run([str(tmp / 'test')], check=True)
print('WIFI_DISCONNECT_ORIGIN_WRAPPER_OK')
