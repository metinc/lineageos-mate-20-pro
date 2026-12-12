#!/usr/bin/env python3
"""Assemble a separate Mali vendor image from verified V1 files and V90 policy.

The frozen system image is reused. No device access or phone writes occur.
"""
import hashlib
import json
import shutil
import stat
import subprocess
from pathlib import Path

from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-mali-vendor-v4'
TOOLS = ROOT / 'work/out-gapps/host/linux-x86/bin'
BASE = ROOT / 'work/ack-mali-vendor-candidate/vendor'
POLICY = ROOT / 'work/ack-mali-policy-v90/compiled-policy'
LIBZ = ROOT / 'work/android/out/gapps/target/product/lya_ack/system/lib/libz.so'
LIBZ_SHA = '0ede9abd8a6f934c783df2ce35e7a72c47899084cecf652baf03e69a610d12b6'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run(name, args, accepted=(0,)):
    proc = subprocess.run([str(x) for x in args], capture_output=True, text=True, timeout=900)
    (OUT / (name + '.log')).write_text(proc.stdout + proc.stderr)
    if proc.returncode not in accepted:
        raise RuntimeError((name, proc.returncode, proc.stdout[-1500:], proc.stderr[-1500:]))


def main():
    assert not OUT.exists(), 'Preserve and inspect any existing V4 candidate'
    assert shutil.disk_usage(ROOT).free > 4 * 1024**3
    system_report = ROOT / 'reports/ack-mali-system-image.json'
    vendor_report = ROOT / 'reports/ack-mali-vendor-image.json'
    system, old = [json.loads(p.read_text()) for p in (system_report, vendor_report)]
    for report in (system, old):
        assert sha(ROOT / report['image']['path']) == report['image']['sha256']
        for path, digest in report['inputs'].items():
            assert sha(ROOT / path) == digest, path
    assert old['system_image_sha256'] == system['image']['sha256']
    for name, item in old['files'].items():
        assert name.startswith('vendor/') and sha(BASE / name[7:]) == item['sha256'], name
    assert sha(LIBZ) == LIBZ_SHA
    assert 'ACK_MALI_POLICY_BUILD_SUCCESS' in (POLICY.parent / 'build.log').read_text()
    OUT.mkdir()
    tree = OUT / 'vendor'
    shutil.copytree(BASE, tree, symlinks=False)
    shutil.copyfile(LIBZ, tree / 'lib/libz.so')
    (tree / 'lib/libz.so').chmod(0o644)
    composer = ROOT / 'work/android/out/gapps/target/product/lya_ack/vendor/bin/hw/android.hardware.composer.hwc3-service.drm'
    composer_sha = '269d23ba321904db9e781c396e539c8024aa12ad8b12df5a30f6beb33c16c545'
    assert sha(composer) == composer_sha
    shutil.copyfile(composer, tree / 'bin/hw/android.hardware.composer.hwc3-service.drm')
    props = tree / 'build.prop'
    lines = props.read_text().splitlines()
    line = 'vendor.hwc.drm.force_client_composition=1'
    assert all(not x.startswith('vendor.hwc.drm.force_client_composition=') for x in lines)
    assert line in (ROOT / 'device/huawei/lya_ack_mali/vendor-properties.txt').read_text().splitlines()
    props.write_text('\n'.join(lines + [line]) + '\n')
    for name in ('vendor_sepolicy.cil', 'vendor_file_contexts', 'precompiled_sepolicy'):
        shutil.copyfile(POLICY / name, tree / 'etc/selinux' / name)

    fs = Ext4(ROOT / system['image']['path'], OUT)
    frozen = OUT / 'frozen-system-policy'
    frozen.mkdir()
    cils, contexts = [], []
    for part, kind in (('/system', 'plat'), ('/system/system_ext', 'system_ext'),
                       ('/system/product', 'product')):
        for suffix in ('sepolicy.cil', 'file_contexts'):
            path = part + '/etc/selinux/' + kind + '_' + suffix
            dest = frozen / (kind + '_' + suffix)
            fs.dump(path, dest)
            (cils if suffix == 'sepolicy.cil' else contexts).append(dest)
    version = (tree / 'etc/selinux/plat_sepolicy_vers.txt').read_text().strip()
    assert version and all(c in '0123456789.' for c in version)
    for part, kind in (('/system', 'plat'), ('/system/system_ext', 'system_ext'),
                       ('/system/product', 'product')):
        path = part + '/etc/selinux/mapping/' + version + '.cil'
        if fs.stat(path):
            dest = frozen / (kind + '-mapping-' + version + '.cil')
            fs.dump(path, dest)
            cils.append(dest)
    cils += [tree / 'etc/selinux/plat_pub_versioned.cil', tree / 'etc/selinux/vendor_sepolicy.cil']
    combined = OUT / 'combined-policy'
    run('frozen-system-secilc', [TOOLS / 'secilc', '-m', '-M', 'true', '-G', '-c', '30',
                                 *cils, '-o', combined, '-f', '/dev/null'])
    contexts.append(tree / 'etc/selinux/vendor_file_contexts')
    combined_contexts = OUT / 'combined-file-contexts'
    combined_contexts.write_text('\n'.join(p.read_text() for p in contexts))
    run('file-contexts-check', [TOOLS / 'checkfc', combined, combined_contexts])
    run('sphal-labels', ['python3', ROOT / 'scripts/check_ack_sphal_labels.py',
                         '--vendor-root', tree, '--contexts', combined_contexts])

    entries = [tree, *sorted(tree.rglob('*'))]
    assert all(not p.is_symlink() for p in entries)
    size = old['image']['bytes']
    vendor = OUT / 'vendor.img'
    with vendor.open('wb') as stream:
        stream.truncate(size)
    run('vendor-mke2fs', [TOOLS / 'mke2fs', '-t', 'ext4', '-b', '4096', '-I', '256', '-m', '0',
                          '-O', '^has_journal', '-L', 'lya-ack-vendor', '-F', vendor])
    config = OUT / 'vendor-fs-config.txt'
    config.write_text(''.join(('vendor/' + str(p.relative_to(tree)) if p != tree else '/') +
                              ' 0 0 ' + format(stat.S_IMODE(p.stat().st_mode), 'o') + '\n'
                              for p in entries))
    run('vendor-e2fsdroid', [TOOLS / 'e2fsdroid', '-e', '-f', tree, '-a', '/vendor',
                             '-S', combined_contexts, '-C', config, vendor])
    run('vendor-e2fsck', ['e2fsck', '-fn', vendor])
    imagefs = Ext4(vendor, OUT)
    files = {}
    for p in entries:
        if p == tree or not p.is_file():
            continue
        rel = p.relative_to(tree).as_posix()
        data = imagefs.read('/' + rel, limit=max(128 * 1024**2, p.stat().st_size))
        digest = hashlib.sha256(data).hexdigest()
        assert digest == sha(p), rel
        files['vendor/' + rel] = {'sha256': digest, 'bytes': len(data),
                                  'mode': oct(stat.S_IMODE(p.stat().st_mode))}
    manifest = OUT / 'vendor-file-hashes.json'
    manifest.write_text(json.dumps(files, indent=2) + '\n')
    inputs = [Path(__file__), system_report, vendor_report, LIBZ, manifest, composer,
              ROOT / 'device/huawei/lya_ack_mali/vendor-properties.txt',
              ROOT / 'patches/ack-graphics/005-composer-force-client.patch',
              ROOT / 'patches/ack-graphics/006-composer-select-client-planner.patch',
              ROOT / 'work/ack-mali-composer-client-tests.log',
              POLICY.parent / 'build.log', *[POLICY / n for n in
              ('vendor_sepolicy.cil', 'vendor_file_contexts', 'precompiled_sepolicy')]]
    report = {'status': 'mali_vendor_v4_host_built_not_device_tested',
              'image': {'path': str(vendor.relative_to(ROOT)), 'sha256': sha(vendor), 'bytes': size},
              'system_image_sha256': system['image']['sha256'], 'files': files,
              'actual_system_policy_linked': True, 'neverallows_disabled': False,
              'native_hal_service_contexts_checked': False, 'sphal_dependency_labels_checked': True,
              **{k: old[k] for k in ('audio_reference_apex', 'health_reference_service',
                                      'power_reference_service')},
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs},
              'limits': ['Not flashed or booted; full image checks and on-device validation remain.']}
    (ROOT / 'reports/ack-mali-vendor-v4-image.json').write_text(json.dumps(report, indent=2) + '\n')
    print('MALI_VENDOR_V4_BUILT', sha(vendor), len(files))


if __name__ == '__main__':
    main()
