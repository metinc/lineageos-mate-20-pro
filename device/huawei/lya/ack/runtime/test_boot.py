#!/usr/bin/env python3
"""Boot only an explicitly marked dummy_hcd test archive; never use a device."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kernel', type=Path, required=True)
    parser.add_argument('--cpio', type=Path, required=True)
    parser.add_argument('--log', type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads(args.cpio.with_name('manifest.json').read_text())
    assert manifest['dummy_test_only'] and not manifest['physical_device_allowed']
    assert manifest['exact_udc'] == 'dummy_udc.0' and sha(args.cpio) == manifest['cpio_sha256']
    argv = ['qemu-system-aarch64', '-machine', 'virt', '-cpu', 'cortex-a76', '-m', '2048',
            '-nographic', '-monitor', 'none', '-net', 'none', '-kernel', str(args.kernel),
            '-initrd', str(args.cpio), '-append', 'console=ttyAMA0 rdinit=/init panic=-1']
    result = 'timeout'
    with args.log.open('wb') as log:
        process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            end = time.monotonic() + 70
            while process.poll() is None and time.monotonic() < end:
                time.sleep(.25)
                text = args.log.read_text(errors='replace')
                if 'LYA_USB_TEST PASS ' in text:
                    result = 'passed'
                    break
                if any(marker in text for marker in ['LYA_USB_TEST FAIL ', 'LYA_USB_INIT STOPPED:', 'Kernel panic']):
                    result = 'failed'
                    break
        finally:
            if process.poll() is None:
                process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    report = {'status': result, 'kernel_sha256': sha(args.kernel), 'cpio_sha256': sha(args.cpio),
              'manifest_sha256': sha(args.cpio.with_name('manifest.json')), 'argv': argv,
              'log': str(args.log), 'log_sha256': sha(args.log), 'physical_device_used': False,
              'host_nic_present': False, 'test_credentials_only': True,
              'runner_sha256': sha(Path(__file__))}
    args.log.with_suffix('.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report, indent=2))
    if result != 'passed':
        print(args.log.read_text(errors='replace')[-6000:])
        raise SystemExit(1)


if __name__ == '__main__':
    main()
