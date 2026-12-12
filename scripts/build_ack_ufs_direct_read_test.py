#!/usr/bin/env python3
"""Build a fixed read-only, aligned UFS direct-I/O diagnostic."""
import json,subprocess,zlib
from pathlib import Path
from build_ack_gpu_dmabuf_test import ROOT,WORK,SYSROOT,COMPILER,sha
source=ROOT/'device/huawei/lya/ack/ufs/lya-ufs-direct-read-test.c'
binary=ROOT/'work/display-reliability/lya-ufs-direct-read-test'
command=[str(COMPILER),'--target=aarch64-linux-android31','--sysroot='+str(SYSROOT),'-B'+str(WORK/'crt64'),'-fuse-ld=lld','-std=gnu11','-O2','-Wall','-Wextra','-Werror',str(source),'-o',str(binary)]
subprocess.run(command,check=True)
reference=ROOT/'artifacts/kernel-reference-capture-8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689/kernel.img'
crc=f'{zlib.crc32(reference.read_bytes()[:65536]):08x}'
report={'status':'built_not_device_tested','source':{'path':str(source.relative_to(ROOT)),'sha256':sha(source)},'binary':{'path':str(binary.relative_to(ROOT)),'sha256':sha(binary)},'command':command,'reference_sample_crc32':crc,'scope':'Fixed first64KiB of read-only sdd40, O_DIRECT and4096-byte aligned buffer; no block/device writes.'}
(ROOT/'reports/ack-ufs-direct-read-test-build.json').write_text(json.dumps(report,indent=2)+'\n')
print('ACK_UFS_DIRECT_READ_TEST_BUILT',sha(binary),'expected_crc32='+crc)
