#!/usr/bin/env python3
"""Pin focused host evidence for the opt-in display-buffer recycle trial."""
import hashlib
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    names = ['test_ack_dss_dma.py', 'test_ack_dss_fence.py', 'test_ack_dss_hold.py', 'test_ack_dss_vblank.py',
             'test_ack_dss_kms_direct.py', 'test_ack_dss_commit_tail.py', 'test_ack_dss_cpu_access.py', 'test_ack_dss_frame_observe.py', 'test_ack_dss_vactive_token.py', 'test_ack_dss_ldi_window.py',
             'test_ack_dss_resv.py', 'test_ack_dss_irq.py',
             'test_ack_dss_direct.py', 'test_ack_gpu_recycle_fence.py']
    checks = {}
    for name in names:
        path = ROOT / 'scripts' / name
        result = subprocess.run(['python3', str(path)], cwd=ROOT, text=True, capture_output=True, check=True)
        checks[name] = result.stdout.strip()
    inputs = [ROOT / 'device/huawei/lya/ack/display' / name for name in
              ('lya-dss-dma.inc', 'lya-dss-fence.h', 'lya-dss-fence.c', 'lya-dss-hold.inc', 'lya-dss-vblank.inc',
               'lya-dss-kms-direct.inc', 'lya-dss-commit-tail.inc', 'lya-dss-frame-observe.h', 'lya-dss-vactive-token.h', 'lya-dss-ldi-window.h', 'lya-dss-resv.c', 'lya-dss-irq.c', 'lya-dss-direct.h',
               'lya-gpu-scanout-test.c', 'kirin980-lya-dss-recycle-diagnostic.dtsi')]
    inputs += [ROOT / 'scripts' / name for name in names] + [Path(__file__).resolve()]
    bundle_report = ROOT / 'reports/ack-gpu-diag-bundle-v3.json'
    bundle = json.loads(bundle_report.read_text())
    archive = ROOT / bundle['archive']['path']
    assert sha(archive) == bundle['archive']['sha256']
    result = {'status': 'recycle_logic_and_sync_file_host_models_passed_not_device_tested',
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
              'bundle_report': {'path': str(bundle_report.relative_to(ROOT)), 'sha256': sha(bundle_report)},
              'archive_sha256': sha(archive), 'checks': checks, 'hardware_tested': False,
              'limitations': ['Mocked frame-end and reservation tests cannot prove physical DMA completion.',
                              'The two-buffer reuse and displayed colors require a device test.']}
    (ROOT / 'reports/ack-dss-recycle-v149-host.json').write_text(json.dumps(result, indent=2) + '\n')
    print('DSS_RECYCLE_HOST_MODELS_PASSED')


if __name__ == '__main__':
    main()
