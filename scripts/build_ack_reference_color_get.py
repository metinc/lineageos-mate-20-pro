#!/usr/bin/env python3
"""Build a libc-free, GET-only V501 firmware color-input capture helper."""
from pathlib import Path
import hashlib,json,subprocess
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/display-reliability/color-inputs'
OUT.mkdir(parents=True,exist_ok=True)
HEADER=ROOT/'work/kernel/source/drivers/video/fbdev/hisi/dss'
COMPILER=ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
SYSROOT=ROOT/'work/out-vanilla/soong/ndk/sysroot'
source=ROOT/'scripts/ack_reference_color_get.c'
# Compile the actual installed-generation structs, enum bits and ioctl macro.
# No re-created ABI layouts or effect SET/MODULE_INIT operations.
subprocess.run([str(COMPILER),'--target=aarch64-linux-android31','--sysroot='+str(SYSROOT),'-I'+str(HEADER),'-O2','-Wall','-Wextra','-Werror','-nostdlib','-ffreestanding','-fno-builtin','-fno-stack-protector','-static','-Wl,-e,_start',str(source),'-o',str(OUT/'color-get')],check=True)
paths=[source,Path(__file__),HEADER/'hisi_dss.h',HEADER/'hisi_display_effect_dssv501.h',COMPILER,OUT/'color-get']
r={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
(OUT/'build.json').write_text(json.dumps(r,indent=2)+'\n')
print('REFERENCE_COLOR_GET_BUILT',r[str((OUT/'color-get').relative_to(ROOT))])
