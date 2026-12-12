#!/usr/bin/env python3
"""Build a separate V4 vendor image with the device-tested Mesa sync patch."""
import hashlib
import json
import shutil
import stat
import subprocess
from pathlib import Path
from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-mali-vendor-v5'
BASE = ROOT / 'work/ack-mali-vendor-v4/vendor'
TOOLS = ROOT / 'work/out-gapps/host/linux-x86/bin'

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def run(name, command):
    result = subprocess.run([str(x) for x in command], capture_output=True, text=True, timeout=900)
    (OUT / (name + '.log')).write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError((name, result.returncode, result.stdout[-1500:], result.stderr[-1500:]))

def main():
    assert not OUT.exists(), 'inspect existing candidate before building'
    assert shutil.disk_usage(ROOT).free > 4 * 1024**3
    old_report = ROOT / 'reports/ack-mali-vendor-v4-verified.json'
    old_check = ROOT / 'reports/ack-mali-images-v4-final-check.json'
    device_report = ROOT / 'reports/kernel-ack-keymint-test-v98d-device.json'
    old, check, device = [json.loads(x.read_text()) for x in (old_report, old_check, device_report)]
    assert check['combined_init_verified'] and check['sphal_dependency_labels_verified']
    assert check['inputs'][str(old_report.relative_to(ROOT))] == sha(old_report)
    assert sha(ROOT / old['image']['path']) == old['image']['sha256']
    for name, item in old['files'].items():
        assert sha(BASE / name.removeprefix('vendor/')) == item['sha256'], name
    candidates = {}
    for abi, bits in (('lib', '32'), ('lib64', '64')):
        p = ROOT / device['mesa_' + bits + '_path']
        assert sha(p) == device['mesa_' + bits + '_sha256']
        candidates[abi] = p
    assert sha(ROOT / 'patches/mesa-android/0002-panfrost-imported-dmabuf-cpu-sync.patch') == device['mesa_patch_sha256']
    OUT.mkdir()
    tree = OUT / 'vendor'
    shutil.copytree(BASE, tree, symlinks=False)
    for abi, source in candidates.items():
        dest = tree / abi / 'libgallium_dri.so'
        shutil.copyfile(source, dest)
        dest.chmod(0o644)
    entries = [tree, *sorted(tree.rglob('*'))]
    assert all(not p.is_symlink() for p in entries)
    contexts = ROOT / 'work/ack-mali-vendor-v4/combined-file-contexts'
    assert sha(contexts) == check['inputs'][str(contexts.relative_to(ROOT))]
    image = OUT / 'vendor.img'
    with image.open('wb') as f:
        f.truncate(old['image']['bytes'])
    run('mke2fs', [TOOLS / 'mke2fs', '-t', 'ext4', '-b', '4096', '-I', '256', '-m', '0',
                   '-O', '^has_journal', '-L', 'lya-ack-vendor', '-F', image])
    config = OUT / 'vendor-fs-config.txt'
    config.write_text(''.join(('vendor/' + str(p.relative_to(tree)) if p != tree else '/') +
                              ' 0 0 ' + format(stat.S_IMODE(p.stat().st_mode), 'o') + '\n' for p in entries))
    run('e2fsdroid', [TOOLS / 'e2fsdroid', '-e', '-f', tree, '-a', '/vendor', '-S', contexts, '-C', config, image])
    run('e2fsck', ['e2fsck', '-fn', image])
    fs = Ext4(image, OUT)
    files = {}
    for p in entries:
        if p == tree or not p.is_file():
            continue
        rel = p.relative_to(tree).as_posix()
        data = fs.read('/' + rel, limit=max(128 * 1024**2, p.stat().st_size))
        assert hashlib.sha256(data).hexdigest() == sha(p), rel
        files['vendor/' + rel] = {'sha256': sha(p), 'bytes': len(data), 'mode': oct(stat.S_IMODE(p.stat().st_mode))}
    assert set(files) == set(old['files'])
    changed = {k for k in files if files[k] != old['files'][k]}
    assert changed == {'vendor/lib/libgallium_dri.so', 'vendor/lib64/libgallium_dri.so'}, changed
    manifest = OUT / 'vendor-file-hashes.json'
    manifest.write_text(json.dumps(files, indent=2) + '\n')
    inputs = [Path(__file__), old_report, old_check, device_report, contexts, manifest,
              ROOT / 'patches/mesa-android/0002-panfrost-imported-dmabuf-cpu-sync.patch', *candidates.values()]
    result = {**{k: old[k] for k in ('audio_reference_apex', 'health_reference_service', 'power_reference_service')},
              'status': 'mali_vendor_v5_mesa_sync_host_built_not_device_tested',
              'image': {'path': str(image.relative_to(ROOT)), 'sha256': sha(image), 'bytes': image.stat().st_size},
              'system_image_sha256': old['system_image_sha256'], 'files': files,
              'actual_system_policy_linked': True, 'neverallows_disabled': False,
              'native_hal_service_contexts_checked': True, 'sphal_dependency_labels_checked': True,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
              'limits': ['No Android boot with this image yet.', 'Persistent imported CPU mappings are rejected.',
                         'ARM32 Mesa runtime is untested.', 'Display buffer retirement remains diagnostic.']}
    (ROOT / 'reports/ack-mali-vendor-v5-verified.json').write_text(json.dumps(result, indent=2) + '\n')
    print('MALI_VENDOR_V5_BUILT', result['image']['sha256'], len(files))

if __name__ == '__main__':
    main()
