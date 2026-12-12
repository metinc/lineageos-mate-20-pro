#!/usr/bin/env python3
"""Freeze the checked built vendor image and inventory its regular files."""
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'reports/ack-mali-vendorimage.json'
SYSTEM = ROOT / 'reports/ack-mali-four-buffer-system.json'
POLICY = ROOT / 'reports/ack-mali-built-vendor-split-policy.json'
VINTF = ROOT / 'reports/ack-mali-built-vendor-vintf.json'
CHECK = ROOT / 'reports/ack-mali-built-vendor-combined-check.json'
REFERENCE = ROOT / 'reports/ack-mali-four-buffer-vendor.json'
REPORT = ROOT / 'reports/ack-mali-built-vendor-frozen.json'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    if REPORT.exists():
        raise ValueError('Frozen report already exists; inspect it before retrying')
    reports = [BUILD, SYSTEM, POLICY, VINTF, CHECK]
    build, system, policy, vintf, checked = [json.loads(p.read_text()) for p in reports]
    image = (ROOT / build['image']['path']).resolve()
    digest = build['image']['sha256']
    if not image.is_relative_to(ROOT / 'work') or sha(image) != digest:
        raise ValueError('vendor image does not match the checked build')
    for item in (policy, vintf):
        if item['vendor_sha256'] != digest or item['system_sha256'] != system['image']['sha256']:
            raise ValueError('policy or VINTF belongs to another image pair')
    if policy['status'] != 'split_policy_link_and_contexts_passed' or vintf['status'] != 'vintf_metadata_compatible':
        raise ValueError('host policy or VINTF checks failed')
    if not checked['combined_init_verified'] or not checked['sphal_dependency_labels_verified']:
        raise ValueError('combined image checks failed')
    if checked['inputs'][build['image']['path']] != digest:
        raise ValueError('combined check belongs to another vendor image')
    if sha(ROOT / system['image']['path']) != system['image']['sha256']:
        raise ValueError('system image mismatch')
    destination = ROOT / 'artifacts' / ('android17-ack-mali-built-vendor-' + digest[:12]) / 'vendor.img'
    destination.parent.mkdir(exist_ok=True)
    if destination.exists():
        if sha(destination) != digest:
            raise ValueError('existing frozen image mismatch')
    else:
        temporary = destination.with_suffix('.tmp')
        if temporary.exists():
            raise ValueError('unfinished frozen image exists')
        with image.open('rb') as source, temporary.open('xb') as target:
            shutil.copyfileobj(source, target, 4 * 1024 * 1024)
        if sha(temporary) != digest:
            raise ValueError('copied image mismatch')
        temporary.replace(destination)
    work = ROOT / 'work/ack-mali-built-vendor-frozen-check'
    work.mkdir(exist_ok=True)
    fs = Ext4(destination, work)
    files = {}
    def walk(path):
        for item in fs.listdir(path):
            kind = item['mode'] & 0o170000
            if kind == 0o040000:
                yield from walk(item['path'])
            elif kind == 0o100000:
                yield item
    with tempfile.TemporaryDirectory(dir=work) as temp:
        for item in walk('/'):
            extracted = Path(temp) / 'file'
            fs.dump(item['path'], extracted)
            files['vendor' + item['path']] = {'sha256': sha(extracted), 'bytes': extracted.stat().st_size}
            extracted.unlink()
    if len(files) != checked['vendor_files_labels_checked']:
        raise ValueError('vendor file count differs from label check')
    reference = json.loads(REFERENCE.read_text())
    audio = reference['audio_reference_apex']
    if files['vendor/apex/com.android.hardware.audio.apex']['sha256'] != audio['image']['sha256']:
        raise ValueError('built audio APEX differs from previously checked reference')
    for part in ('image', 'init_rc', 'host_report'):
        item = audio[part]
        if sha(ROOT / item['path']) != item['sha256']:
            raise ValueError('audio APEX reference input mismatch: ' + part)
    report = {'status': 'checked_vendor_image_frozen_not_device_tested',
              'image': {'path': str(destination.relative_to(ROOT)), 'sha256': digest,
                        'bytes': destination.stat().st_size},
              'system_image_sha256': system['image']['sha256'], 'files': files,
              'actual_system_policy_linked': True, 'neverallows_disabled': False,
              'native_hal_service_contexts_checked': True, 'sphal_dependency_labels_checked': True,
              'audio_reference_apex': audio,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in [Path(__file__).resolve(), *reports, REFERENCE]},
              'limitations': ['The host checks use the earlier diagnostic system and do not establish a successful device boot.',
                              'The VINTF check does not validate the kernel or runtime HALs.']}
    REPORT.write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_BUILT_MALI_VENDOR_FROZEN', digest, len(files))


if __name__ == '__main__':
    main()
