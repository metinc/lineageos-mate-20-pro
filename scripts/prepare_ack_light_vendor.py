#!/usr/bin/env python3
"""Prepare the matched LYA Sensors HAL, optical features and brightness overlay."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

from build_ack_motion_hal import BINARY, HAL, ROOT, build_hal
from ack_rmi_hwlock import replace_once
from check_image import Ext4
from prepare_ack_fingerprint_framework import build_overlay
from prepare_ack_speaker_boot import sha
from prepare_ack_standalone_handoff import ARCHIVE, SUPERVISOR, SYSTEM, verify_standalone_handoff
from prepare_ack_torch_boot import prepare_vendor
import prepare_ack_usb_initramfs as runtime
from prepare_ack_usb_startup_initramfs import read_archive

OVERLAY = ROOT / 'device/huawei/lya_ack/overlay/LyaAmbientLightOverlay'
OVERLAY_APK = 'LyaAmbientLightOverlay.apk'
HAL_PATH = '/bin/hw/' + BINARY
LIGHT_ARCHIVE = 'ambient-light-handoff.cpio'
MOUNTS = 'sbin/lya-standalone-mounts'
MOUNT_ROOT = '/mnt/lya-a17-vendor'
PROXIMITY_FEATURE = '/etc/permissions/lya-proximity-feature.xml'
FILES = {
    HAL_PATH: (BINARY, 0o755, 'hal_sensors_default_exec'),
    '/overlay/' + OVERLAY_APK: (OVERLAY_APK, 0o644, 'vendor_overlay_file'),
    '/etc/permissions/lya-light-feature.xml': ('lya-light-feature.xml', 0o644, 'vendor_configs_file'),
}


def light_header(parent, report):
    source = parent.parent / 'runtime/android-handoff.h'
    old, new = next(iter(report['replaced_entries'].items()))
    path = MOUNT_ROOT + HAL_PATH
    before = f'        {{"{path}", "{old}"}},\n'
    after = f'        {{"{path}", "{new}"}},\n'
    after += ''.join(f'        {{"{path}", "{digest}"}},\n'
                     for path, digest in sorted(report['new_entries'].items()))
    return replace_once(source.read_text(), before, after)


def light_entries(parent, report, supervisor):
    entries = read_archive(parent.read_bytes())
    mode, original, major, minor = entries[SUPERVISOR]
    if original != (parent.parent / 'build/init').read_bytes() or original == supervisor:
        raise ValueError('Ambient-light handoff requires a rebuilt, matched supervisor')
    entries[SUPERVISOR] = mode, supervisor, major, minor
    mode, script, major, minor = entries[MOUNTS]
    old, new = next(iter(report['replaced_entries'].items()))
    path = MOUNT_ROOT + HAL_PATH
    anchor = f'[ "$(tb sha256sum {path})" = "{old}  {path}" ]\n'
    checks = [f'[ "$(tb sha256sum {path})" = "{new}  {path}" ]\n']
    for path in sorted(report['new_entries']):
        digest = report['new_entries'][path]
        checks.append(f'[ "$(tb sha256sum \"{path}\")" = "{digest}  {path}" ]\n')
    entries[MOUNTS] = mode, replace_once(script.decode(), anchor, ''.join(checks)).encode(), major, minor
    return entries


def verify_light_handoff(handoff):
    out = handoff.parent
    report = json.loads((out / 'manifest.json').read_text())
    parent = (ROOT / report['parent_handoff']).resolve()
    vendor = out / 'vendor.img'
    expected = {MOUNT_ROOT + path for path in FILES if path != HAL_PATH}
    actual = set(report['new_entries'])
    if (not parent.is_relative_to(ROOT / 'work') or parent.name != ARCHIVE or
            sha(parent) != report['parent_sha256'] or sha(vendor) != report['vendor_sha256'] or
            vendor.stat().st_size != report['bytes'] or sha(handoff) != report['handoff_sha256'] or
            len(report['replaced_entries']) != 1 or
            actual not in (expected, expected | {MOUNT_ROOT + PROXIMITY_FEATURE})):
        raise ValueError('Ambient-light handoff does not match the paired vendor and standalone boot')
    checks = {MOUNT_ROOT + HAL_PATH: next(iter(report['replaced_entries'].values())),
              **report['new_entries']}
    filesystem = Ext4(vendor, out)
    for path, digest in checks.items():
        if hashlib.sha256(filesystem.read(path.removeprefix(MOUNT_ROOT))).hexdigest() != digest:
            raise ValueError(f'Ambient-light handoff vendor check differs for {path}')
    supervisor = (out / 'build/init').read_bytes()
    if ((out / 'runtime/android-handoff.h').read_text() != light_header(parent, report) or
            any(digest.encode() + b'\0' not in supervisor for digest in checks.values()) or
            any(digest.encode() + b'\0' in supervisor for digest in report['replaced_entries'])):
        raise ValueError('Ambient-light supervisor does not contain the matched vendor checks')
    if read_archive(handoff.read_bytes()) != light_entries(parent, report, supervisor):
        raise ValueError('Ambient-light archive changed outside the supervisor and vendor checks')
    return parent


def write_light_handoff(parent, report, out):
    runtime_source = out / 'runtime'
    shutil.copytree(parent.parent / 'runtime', runtime_source)
    (runtime_source / 'android-handoff.h').write_text(light_header(parent, report))
    runtime.RUNTIME = runtime_source
    runtime.WORKDIR = out / 'build'
    binary, _, _, _ = runtime.compile_runtime()
    entries = light_entries(parent, report, binary.read_bytes())
    derived = out / LIGHT_ARCHIVE
    derived.write_bytes(runtime.archive([(name, *record) for name, record in entries.items()]))
    report['handoff_sha256'] = sha(derived)
    (out / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    verify_light_handoff(derived)


def prepare(vendor, handoff, output, proximity=False):
    if not output.is_relative_to(ROOT / 'work') or output.exists():
        raise ValueError('Use a new output directory under work/')
    output.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(output.parent).free < vendor.stat().st_size * 2:
        raise ValueError('Insufficient workspace for the ambient-light vendor image')
    verify_standalone_handoff(handoff)
    system = handoff.with_name(SYSTEM)

    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        out = Path(temp) / 'vendor-build'
        out.mkdir(mode=0o700)
        framework = Ext4(system, out).dump('/system/framework/framework-res.apk',
                                           out / 'framework-res.apk')
        overlay = out / OVERLAY_APK
        build_overlay(out, overlay, framework, OVERLAY)
        binary = build_hal(out)
        sources = {BINARY: binary, OVERLAY_APK: overlay,
                   'lya-light-feature.xml': HAL / 'lya-light-feature.xml'}
        files = dict(FILES)
        if proximity:
            name = Path(PROXIMITY_FEATURE).name
            sources[name] = HAL / name
            files[PROXIMITY_FEATURE] = (name, 0o644, 'vendor_configs_file')
        image = out / 'vendor.img'
        checks, replaced = prepare_vendor(
            out, vendor, image, files, sources,
            directories=[('/overlay', 'vendor_overlay_file')], replace=[HAL_PATH])
        if image.stat().st_size != vendor.stat().st_size:
            raise ValueError('Ambient-light vendor changed the existing filesystem size')
        report = {
            'base_vendor_sha256': sha(vendor),
            'framework_sha256': sha(framework),
            'vendor_sha256': sha(image),
            'bytes': image.stat().st_size,
            'new_entries': checks,
            'replaced_entries': replaced,
            'parent_handoff': str(handoff.relative_to(ROOT)),
            'parent_sha256': sha(handoff),
        }
        write_light_handoff(handoff, report, out)
        out.rename(output)
    return output / LIGHT_ARCHIVE


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor', type=Path, required=True)
    parser.add_argument('--handoff', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--proximity', action='store_true')
    args = parser.parse_args()
    print(prepare(args.vendor.resolve(), args.handoff.resolve(), args.output.resolve(),
                  proximity=args.proximity))
