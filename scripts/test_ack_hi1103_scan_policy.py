#!/usr/bin/env python3
"""Exercise the legacy scan mode decision against cfg80211 request cases."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
source = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#define IEEE80211_CHAN_NO_IR (1U << 7)
struct channel { unsigned int flags; };
typedef struct { unsigned int n_ssids, n_channels; struct channel **channels; }
    oal_cfg80211_scan_request_stru;
#include "lya-hi1103-scan-policy.h"
int main(void) {
 struct channel allowed = {0}, passive = {IEEE80211_CHAN_NO_IR};
 struct channel *channels[] = {&allowed, &passive};
 oal_cfg80211_scan_request_stru request = {1, 1, channels};
 assert(!lya_hi1103_scan_passive(&request));
 request.n_ssids=0; assert(lya_hi1103_scan_passive(&request));
 request.n_ssids=1; request.n_channels=2; assert(lya_hi1103_scan_passive(&request));
 channels[1]=NULL; assert(lya_hi1103_scan_passive(&request));
 return 0;
}
'''
with tempfile.TemporaryDirectory(prefix="lya-scan-policy-") as tmp:
    path = Path(tmp)
    (path / "test.c").write_text(source)
    subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I",
                    str(ROOT / "device/huawei/lya/ack/wifi"), str(path / "test.c"),
                    "-o", str(path / "test")], check=True)
    subprocess.run([str(path / "test")], check=True)
print("HI1103_SCAN_POLICY_HOST_CHECK_OK")
