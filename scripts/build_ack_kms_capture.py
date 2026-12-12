#!/usr/bin/env python3
"""Build the read-only Bionic KMS framebuffer diagnostic."""
from pathlib import Path
import json
import subprocess
from build_ack_gpu_dmabuf_test import ROOT, WORK, SYSROOT, COMPILER, sha

source = ROOT / 'device/huawei/lya/ack/display/lya-kms-capture.c'
binary = ROOT / 'work/display-reliability/scroll/lya-kms-capture'
binary.parent.mkdir(parents=True, exist_ok=True)
command = [str(COMPILER), '--target=aarch64-linux-android31', '--sysroot=' + str(SYSROOT),
           '-B' + str(WORK / 'crt64'), '-fuse-ld=lld', '-std=gnu11', '-O2',
           '-Wall', '-Wextra', '-Werror', str(source), '-o', str(binary)]
subprocess.run(command, check=True)
report = {'status': 'built_not_device_tested', 'source_sha256': sha(source),
          'binary': str(binary.relative_to(ROOT)), 'binary_sha256': sha(binary),
          'command': command,
          'scope': 'Query KMS state, export selected framebuffer read-only, CPU-read sync and PPM output; no modeset/master/plane changes.'}
(ROOT / 'reports/ack-kms-capture-build.json').write_text(json.dumps(report, indent=2) + '\n')
print('ACK_KMS_CAPTURE_BUILT', sha(binary))
