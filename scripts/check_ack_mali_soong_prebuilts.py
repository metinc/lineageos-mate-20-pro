#!/usr/bin/env python3
"""Check Soong-installed Mesa artifacts against the pinned vendor image."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / 'reports/ack-mali-soong-prebuilts.json'
VENDOR = ROOT / 'work/android/out/gapps/target/product/lya_ack/vendor'
LOG = ROOT / 'work/ack-mali-soong-prebuilts-build.log'
OUT = ROOT / 'reports/ack-mali-soong-prebuilts-build.json'


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    staged = json.loads(STAGED.read_text())
    files = {}
    for name, expected in staged['files'].items():
        path = VENDOR / name
        actual = sha(path)
        if actual != expected:
            raise ValueError(f'installed Mesa artifact differs: {name}')
        files[name] = {'path': str(path.relative_to(ROOT)), 'sha256': actual}
    if len(files) != 8:
        raise ValueError('expected four libraries for each of two ABIs')
    log = LOG.read_text(errors='replace')
    progress = re.findall(r'\[\s*100%\s+(\d+)/(\d+)', log)
    if not ((progress and progress[-1][0] == progress[-1][1]) or
            'ninja: no work to do' in log or 'build completed successfully' in log.lower()):
        raise ValueError('build log does not show successful completion')
    if re.search(r'(?m)^FAILED:|ninja: build stopped|error: ', log):
        raise ValueError('build log contains an error')
    result = {'status': 'mali_prebuilt_modules_built_and_installed_host_verified',
              'staging_report_sha256': sha(STAGED), 'build_log_sha256': sha(LOG),
              'checker_sha256': sha(Path(__file__).resolve()), 'files': files,
              'limitations': ['This checks module outputs, not a complete system/vendor image.',
                              'The ARM32 Mesa runtime has not been device-tested.']}
    OUT.write_text(json.dumps(result, indent=2) + '\n')
    print('ACK_MALI_SOONG_PREBUILTS_VERIFIED', len(files))


if __name__ == '__main__':
    main()
