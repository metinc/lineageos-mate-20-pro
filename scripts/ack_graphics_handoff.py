"""Opt-in modern vendor handoff transformation; the baseline stays immutable."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def replace(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def bind_baseline_system_size(header, size):
    assert type(size) is int and size > 0 and size % 512 == 0
    return replace(header,
        '!handoff_read_equals("/sys/class/block/loop0/size", "7307264")',
        f'!handoff_read_equals("/sys/class/block/loop0/size", "{size // 512}")')


def verified_input(path, digest, vendor=None):
    source = ROOT / path
    if source.is_file() and sha(source) == digest:
        return source
    # Only a file explicitly listed in the verified vendor image can use the
    # frozen V11 staging copy. Never substitute policy, reports or other inputs.
    prefix = 'work/out-gapps/target/product/lya_ack/vendor/'
    assert vendor is not None and path.startswith(prefix), path
    rel = Path(path[len(prefix):])
    assert rel.parts and '..' not in rel.parts, path
    item = vendor['files'].get('vendor/' + rel.as_posix())
    assert item and item['sha256'] == digest, path
    frozen = ROOT / 'work/ack-graphics-vendor-v11/root' / rel
    assert frozen.is_file() and sha(frozen) == digest, path
    return frozen


def prepare(staged, entries, hashes, image, vendor_path, checked_path=None):
    vendor_path = vendor_path.resolve()
    vendor = json.loads(vendor_path.read_text())
    checked_path = (checked_path or ROOT / 'reports/kernel-ack-graphics-images-check.json').resolve()
    assert checked_path.is_relative_to(ROOT / 'reports')
    checked = json.loads(checked_path.read_text())
    assert checked['combined_init_verified']
    assert checked['vendor_files_labels_checked'] == len(vendor['files'])
    assert checked['native_hal_service_contexts_verified'] == ['mapper/minigbm']
    assert vendor['native_hal_service_contexts_checked']
    assert vendor['sphal_dependency_labels_checked'] and checked['sphal_dependency_labels_verified']
    assert checked['inputs'][str(vendor_path.relative_to(ROOT))] == sha(vendor_path)
    for spec in [image, vendor]:
        assert checked['inputs'][spec['image']['path']] == spec['image']['sha256']
    assert vendor['system_image_sha256'] == image['image']['sha256']
    system_size = image['image']['bytes']
    assert type(system_size) is int and system_size > 0 and system_size % 512 == 0
    assert vendor['actual_system_policy_linked'] and not vendor['neverallows_disabled']
    frozen_inputs = []
    substitutions = {}
    for spec in [vendor, checked]:
        for path, digest in spec['inputs'].items():
            verified = verified_input(path, digest, vendor if spec is vendor else None)
            if verified == ROOT / path:
                continue
            frozen_inputs.append(verified)
            substitutions[path] = str(verified.relative_to(ROOT))
    assert sha(ROOT / vendor['image']['path']) == vendor['image']['sha256']
    # Preserve the actually tested RAM-data recipe and software KeyMint service.
    ram_rc = ROOT / 'device/huawei/lya/ack/keymint-test/init.lya-ack-ramdata-platform.rc'
    assert hashes['system/etc/init/hw/init.lya-ack-platform.rc']['sha256'] == sha(ram_rc)
    fstab_path = ROOT / 'work/ack-graphics-system-v1/fstab.lya'
    fstab = fstab_path.read_bytes()
    assert hashlib.sha256(fstab).hexdigest() == hashes['system/etc/fstab.lya']['sha256']
    assert fstab.decode().splitlines()[1:] == [
        '/dev/block/loop0 /system ext4 ro,noload wait,first_stage_mount',
        '/dev/block/loop1 /vendor ext4 ro,noload wait,first_stage_mount']
    name = 'first_stage_ramdisk/fstab.lya'
    mode, _, major, minor = entries[name]
    entries[name] = (mode, fstab, major, minor)
    ids_path = staged / 'android-handoff-ids.h'
    ids = ids_path.read_text()
    import re
    for define, path in [
        ('LYA_FIRST_STAGE_FSTAB_SHA', 'system/etc/fstab.lya'),
        ('LYA_ANDROID_PROPERTIES_SHA', 'system/build.prop'),
        ('LYA_ANDROID_ENTRY_RC_SHA', 'system/etc/init/hw/init.lya-ack.rc')]:
        ids, count = re.subn(r'(#define ' + define + r' ")[0-9a-f]{64}("\n)',
                            lambda m: m[1] + hashes[path]['sha256'] + m[2], ids)
        assert count == 1, define
    ids, count = re.subn(r'#define LYA_ANDROID_LEGACY_RW_SHA "[0-9a-f]{64}"\n', '', ids)
    assert count == 1
    ids_path.write_text(ids)
    # Check both loop bindings before and after hiding the read-only staging mount.
    loop_terms = []
    for number, filename, spec in [(0, 'system.img', image), (1, 'vendor.img', vendor)]:
        prefix = f'/sys/class/block/loop{number}'
        loop_terms += [f'        handoff_read_equals("{prefix}/ro", "1")',
                       f'        handoff_read_equals("{prefix}/size", "{spec["image"]["bytes"] // 512}")',
                       f'        handoff_read_equals("{prefix}/loop/backing_file",\n'
                       f'            detached ? "/unencrypted/lya-ack/{filename}" :\n'
                       f'            "/mnt/lya-a17-stage/unencrypted/lya-ack/{filename}")']
    # Full images are hashed in reference Android immediately before flashing.
    # ACK keeps their backing partition and loops read-only and rechecks these
    # mounted control files. Rehashing 3.7 GiB on PWM-G1 adds excessive cold I/O.
    checks = {}
    for path, item in vendor['files'].items():
        checks['/mnt/lya-a17-vendor/' + path.removeprefix('vendor/')] = item['sha256']
    for path, item in hashes.items():
        if '/etc/selinux/' in path or '_angle.so' in path:
            checks['/mnt/lya-a17-system/' + path] = item['sha256']
    helpers = 'static bool handoff_graphics_loops(bool detached) {\n    return\n'
    helpers += ' &&\n'.join(loop_terms) + ';\n}\n\n'
    helpers += 'static bool handoff_graphics_images() {\n'
    helpers += '    const struct { const char *path, *sha; } checks[] = {\n'
    helpers += ''.join(f'        {{"{p}", "{h}"}},\n' for p, h in sorted(checks.items()))
    helpers += '    };\n    for (const auto& check : checks) {\n'
    helpers += '        if (!handoff_hash(check.path, check.sha)) return false;\n'
    helpers += '    }\n    return true;\n}\n\n'
    header_path = staged / 'android-handoff.h'
    header = header_path.read_text()
    anchor = 'static void maybe_android_handoff(pid_t adbd) {'
    header = replace(header, anchor, helpers + anchor)
    header = replace(header, 'if (getpid() != 1 ||', 'if (!handoff_graphics_loops(false) || getpid() != 1 ||')
    header = replace(header,
        '        {"/mnt/lya-a17-system/system/bin/rw-system.sh", LYA_ANDROID_LEGACY_RW_SHA},\n', '')
    header = replace(header, '    // Direct umount preserves the loop binding, unlike toybox umount\'s default.',
        '    if (!handoff_graphics_images()) {\n'
        '        log_message("Android handoff rejected: graphics image/control hash mismatch");\n'
        '        return;\n    }\n'
        '    // Direct umount preserves the loop binding, unlike toybox umount\'s default.')
    header = replace(header, '    if (umount("/mnt/lya-a17-system") ||',
                     '    if (umount("/mnt/lya-a17-vendor") ||\n'
                     '        !handoff_graphics_loops(false) || umount("/mnt/lya-a17-system") ||')
    header = replace(header, '    if (umount2("/mnt/lya-a17-stage", MNT_DETACH) ||',
                     '    if (umount2("/mnt/lya-a17-stage", MNT_DETACH) ||\n'
                     '        !handoff_graphics_loops(true) ||')
    # The baseline handoff has its own post-detach check in addition to the
    # graphics loop checks. Keep it, but bind it to this paired system image.
    header = bind_baseline_system_size(header, system_size)
    header_path.write_text(header)
    helper_path = staged / 'graphics-handoff-host.inc'
    helper_path.write_text(helpers)
    return {'system_image': image['image'], 'vendor_image': vendor['image'], 'vendor_report': str(vendor_path.relative_to(ROOT)),
            'checks': checks, 'helpers': str(helper_path.relative_to(ROOT)),
            'frozen_input_substitutions': substitutions,
            'inputs': [Path(__file__), vendor_path, checked_path, ram_rc, fstab_path, *frozen_inputs],
            'changed_entry': name}
