#!/usr/bin/env python3
"""Create a separate ACK graphics system image; no phone or original image writes."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import zipfile
from elftools.elf.elffile import ELFFile
from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-graphics-system-v1'
PRODUCT = ROOT / 'work/out-gapps/target/product/lya_ack'
TOOLS = ROOT / 'work/out-gapps/host/linux-x86/bin'
BASE = ROOT / 'artifacts/android17-keymint-software-test-317e780c7ef2/system.img'
BASE_SHA = '317e780c7ef200cef5d67834a83d1382fa46bb2e32c0bd3c4fe54c7bb8937384'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def run(name, command):
    result = subprocess.run([str(a) for a in command], capture_output=True, text=True, timeout=300)
    (OUT / (name + '.log')).write_text(result.stdout + result.stderr)
    assert result.returncode == 0, (name, result.stdout[-1000:], result.stderr[-2000:])
    return result


def needed(path):
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        return elf.elfclass, [t.needed for t in elf.get_section_by_name('.dynamic').iter_tags()
                              if t.entry.d_tag == 'DT_NEEDED']


def main():
    global OUT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir', type=Path, default=OUT)
    parser.add_argument('--report', type=Path, default=ROOT/'reports/kernel-ack-graphics-system-v1-image.json')
    args = parser.parse_args()
    OUT = args.work_dir.resolve()
    report_path = args.report.resolve()
    assert OUT.is_relative_to(ROOT/'work') and report_path.is_relative_to(ROOT/'reports')
    OUT.mkdir(exist_ok=True)
    candidate = OUT / 'system.img'
    assert not candidate.exists(), 'Inspect the existing candidate before replacing it'
    policy_report = ROOT / 'reports/kernel-ack-graphics-policy.json'
    policy = json.loads(policy_report.read_text())
    assert policy['neverallows_disabled'] is False
    for path, digest in policy['inputs'].items():
        assert sha(ROOT / path) == digest, path
    assert sha(BASE) == BASE_SHA
    fs = Ext4(BASE, OUT)
    additions = {}
    removals = set()
    obsolete_directories = ['/bt_firmware', '/sec_storage']
    for path in obsolete_directories:
        assert fs.stat(path)['type'] == 'directory' and not fs.listdir(path), path
    for partition in ['system', 'system/system_ext', 'system/product']:
        prefix = '/' + partition + '/etc/selinux'
        source = PRODUCT / partition / 'etc/selinux'
        for path in source.rglob('*'):
            if path.is_file():
                additions[prefix + '/' + str(path.relative_to(source))] = (path, 0o644)
        for entry in fs.walk(prefix, depth=4):
            if entry['path'] not in additions:
                removals.add(entry['path'])
    # The modern vendor implements graphics, not generic PHH/OEM helper services.
    obsolete_rc = ['vndk.rc', 'phh-ota.rc', 'twrp.rc', 'slsi-booted.rc',
                   'mtk-sms-fwk-ready.rc', 'qcom-atel-ready.rc', 'oplus-alert-slider.rc',
                   'android.hardware.biometrics.fingerprint@2.1-service.oppo.rc',
                   'android.hardware.biometrics.fingerprint@2.1-service.oplus.rc',
                   'android.hardware.bluetooth.audio-service-system.rc']
    for name in obsolete_rc:
        path = '/system/etc/init/' + name
        if fs.stat(path):
            removals.add(path)
    for name in ['phh-su', 'rw-system.sh', 'phh-on-boot.sh', 'phh-on-data.sh',
                 'phh-prop-handler.sh', 'vndk-detect', 'asus-motor', 'xiaomi-touch',
                 'hw/android.hardware.biometrics.fingerprint@2.1-service.oppo.compat',
                 'hw/android.hardware.biometrics.fingerprint@2.1-service.oplus.compat',
                 'hw/android.hardware.bluetooth.audio-service-system']:
        path = '/system/bin/' + name
        if fs.stat(path):
            removals.add(path)
    entry_path = '/system/etc/init/hw/init.lya-ack.rc'
    entry = fs.read(entry_path).decode()
    assert 'import /vendor/etc/init' not in entry
    entry = entry.replace('import /product/etc/init\n', 'import /product/etc/init\nimport /vendor/etc/init\n')
    assert entry.count('import /vendor/etc/init\n') == 1
    (OUT / 'init.lya-ack.rc').write_text(entry)
    additions[entry_path] = (OUT / 'init.lya-ack.rc', 0o644)
    platform_rc = ROOT/'device/huawei/lya/ack/keymint-test/init.lya-ack-ramdata-platform.rc'
    additions['/system/etc/init/hw/init.lya-ack-platform.rc'] = (platform_rc, 0o644)
    fstab = OUT / 'fstab.lya'
    fstab.write_text('# Verified read-only loop-backed ACK system and modern graphics vendor.\n'
                     '/dev/block/loop0 /system ext4 ro,noload wait,first_stage_mount\n'
                     '/dev/block/loop1 /vendor ext4 ro,noload wait,first_stage_mount\n')
    additions['/system/etc/fstab.lya'] = (fstab, 0o644)
    props = fs.read('/system/build.prop').decode().splitlines()
    keys = {'ro.hardware.egl': 'angle', 'ro.hardware.vulkan': 'pastel',
            'ro.mate20pro.legacy_vendor': '0', 'sys.use_memfd': 'true',
            'ro.sf.lcd_density': '480'}
    props = [line for line in props if line.partition('=')[0] not in keys]
    props += ['# ACK CPU-rendered graphics profile.'] + [k + '=' + v for k, v in keys.items()]
    propfile = OUT / 'build.prop'
    propfile.write_text('\n'.join(props) + '\n')
    additions['/system/build.prop'] = (propfile, 0o600)
    for lib in ['lib', 'lib64']:
        for name in ['libEGL_angle.so', 'libGLESv1_CM_angle.so', 'libGLESv2_CM_angle.so']:
            # GLESv2's actual module name has no _CM suffix.
            name = name.replace('libGLESv2_CM_', 'libGLESv2_')
            source = PRODUCT / 'system' / lib / name
            assert source.is_file(), source
            additions['/system/' + lib + '/' + name] = (source, 0o644)
    inputs = [Path(__file__), policy_report, BASE, *[p for p, _ in additions.values()]]
    # Build the narrowly scoped relabel tool against the existing Android host libselinux.
    helper = OUT / 'ack-ext4-labels'
    library = ROOT / 'work/out-gapps/host/linux-x86/lib64'
    helper_source = ROOT / 'scripts/ack_ext4_labels.c'
    run('build-label-helper', ['cc', '-Wall', '-Wextra', '-Werror', '-O2', '-I',
        ROOT / 'work/android/external/selinux/libselinux/include', helper_source,
        '-L', library, '-Wl,-rpath,' + str(library), '-lselinux', '-lext2fs', '-lcom_err', '-o', helper])
    run('label-helper-test', ['python3', ROOT / 'scripts/test_ack_ext4_labels.py', helper])
    contexts = OUT / 'file_contexts'
    contexts.write_text((ROOT / 'work/ack-graphics-policy-check/file_contexts').read_text())
    run('context-policy-check', [TOOLS / 'checkfc', ROOT / 'work/ack-graphics-policy-check/policy', contexts])
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', str(BASE), str(candidate)], check=True)
    directories = set()
    for path in additions:
        parent = Path(path).parent
        while str(parent) != '/':
            if not fs.stat(str(parent)):
                directories.add(str(parent))
            parent = parent.parent
    commands = ['mkdir ' + debug_quote(p) for p in sorted(directories, key=lambda p: (p.count('/'), p))]
    commands += ['rm ' + debug_quote(p) for p in sorted(removals)]
    commands += ['rmdir ' + debug_quote(p) for p in obsolete_directories]
    for path, (source, mode) in additions.items():
        if fs.stat(path):
            commands.append('rm ' + debug_quote(path))
        commands.append('write ' + debug_quote(str(source)) + ' ' + debug_quote(path))
        for field, value in [('mode', '0' + format(0o100000 | mode, 'o')), ('uid', '0'), ('gid', '0')]:
            commands.append('set_inode_field ' + debug_quote(path) + ' ' + field + ' ' + value)
    batch = OUT / 'debugfs-commands'
    batch.write_text('\n'.join(commands) + '\n')
    mutation = run('debugfs', ['debugfs', '-w', '-f', batch, candidate])
    for error in ["Couldn't", 'File not found', 'No space left', 'while writing']:
        assert error not in mutation.stderr, mutation.stderr[-2000:]
    apply = run('label-apply', [helper, '--apply', candidate, contexts])
    verify = run('label-check', [helper, '--check', candidate, contexts])
    assert apply.stdout == verify.stdout and 'changed=0' in verify.stderr
    checked = Ext4(candidate, OUT)
    for path in removals:
        assert checked.stat(path) is None, path
    for path in obsolete_directories:
        assert checked.stat(path) is None, path
    for path, (source, mode) in additions.items():
        assert checked.read(path, limit=256 * 1024**2) == source.read_bytes(), path
        assert checked.stat(path)['mode'] == mode, path
    # Verify every untouched previous handoff control and explicitly report deltas.
    previous = json.loads((ROOT / 'work/keymint-software-test/image-v6/image-file-hashes.json').read_text())
    hashes = {}
    for path, old in previous.items():
        if '/' + path in removals:
            continue
        data = checked.read('/' + path, limit=256 * 1024**2)
        digest = hashlib.sha256(data).hexdigest()
        if '/' + path not in additions:
            assert digest == old['sha256'], path
        hashes[path] = {'sha256': digest, 'bytes': len(data)}
    for path, (source, _) in additions.items():
        hashes[path.lstrip('/')] = {'sha256': sha(source), 'bytes': source.stat().st_size}
    (OUT / 'image-file-hashes.json').write_text(json.dumps(hashes, indent=2) + '\n')
    # Check new ANGLE code against actual system libraries and the actual runtime APEX.
    apex = OUT / 'runtime.apex'
    checked.dump('/system/apex/com.android.runtime.apex', apex)
    payload = OUT / 'runtime-payload.img'
    with zipfile.ZipFile(apex) as archive:
        payload.write_bytes(archive.read('apex_payload.img'))
    runtime = Ext4(payload, OUT)
    reader = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/llvm-readobj'
    graphs = {}
    for lib in ['lib', 'lib64']:
        directory = OUT / ('elf-' + lib)
        directory.mkdir()
        roots = [source for path, (source, _) in additions.items() if path.startswith('/system/' + lib + '/')]
        graph = {}
        pending = [n for p in roots for n in needed(p)[1]]
        while pending:
            name = pending.pop()
            if name in graph:
                continue
            assert '/' not in name
            path = checked.resolve('/system/' + lib + '/' + name)
            dest = directory / name
            if path.startswith('/apex/com.android.runtime/'):
                runtime.dump(path.removeprefix('/apex/com.android.runtime'), dest)
            else:
                checked.dump(path, dest)
            graph[name] = {'path': str(dest.relative_to(ROOT)), 'origin': path, 'sha256': sha(dest), 'needed': needed(dest)[1]}
            pending.extend(graph[name]['needed'])
        for index, source in enumerate(roots):
            run('angle-' + lib + '-' + str(index), [TOOLS / 'check_elf_file', '--llvm-readobj', reader,
                '--max-page-size', '4096', *[a for v in graph.values() for a in ['--shared-lib', ROOT / v['path']]], source])
        graphs[lib] = graph
    run('e2fsck', ['e2fsck', '-fn', candidate])
    digest = sha(candidate)
    artifact = ROOT / 'artifacts' / ('android17-ack-graphics-system-' + digest[:12])
    artifact.mkdir()
    candidate.rename(artifact / 'system.img')
    inputs += [helper_source, ROOT / 'scripts/test_ack_ext4_labels.py', helper, library / 'libselinux.so', contexts, batch]
    report = {'status': 'graphics_system_image_policy_labels_and_angle_checked_not_device_tested',
        'image': {'path': str((artifact / 'system.img').relative_to(ROOT)), 'sha256': digest, 'bytes': BASE.stat().st_size},
        'baseline_sha256': BASE_SHA, 'policy_report_sha256': sha(policy_report),
        'added_or_replaced_files': {p: {'sha256': sha(s), 'mode': oct(m)} for p, (s, m) in additions.items()},
        'removed_files': sorted(removals), 'removed_empty_directories': obsolete_directories, 'library_graphs': graphs,
        'image_file_hashes': str((OUT / 'image-file-hashes.json').relative_to(ROOT)),
        'label_manifest_sha256': sha(OUT / 'label-check.log'),
        'label_only_tool_fixture_passed': True, 'all_image_inode_labels_verified': True,
        'neverallows_disabled': False, 'hardware_tested': False, 'android_ui_verified': False,
        'inputs': {str(p.relative_to(ROOT)): sha(p) for p in sorted(set(inputs))},
        'limits': ['Vendor image must still be assembled and linked against the policies read from this image.',
                   'Boot requires a paired handoff kernel that prepares read-only loop1 and pins the new fstab/images.']}
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_GRAPHICS_SYSTEM_IMAGE_PREPARED', report['image'], flush=True)


if __name__ == '__main__':
    main()
