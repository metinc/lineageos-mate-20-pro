#!/usr/bin/env python3
"""Prepare the matched USB 500 mA system/handoff pair; never access the phone."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

from check_image import Ext4, debug_quote
from prepare_ack_usb_startup_initramfs import read_archive
import prepare_ack_usb_initramfs as runtime

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT/'work/ack-charging-system-v1'
PARENT = ROOT/'work/ack-display-integration-v1'
BASE = ROOT/'work/ack-country-system-v2/system.img'
SYSTEM_SHA = '822e08af7b9450519c7ac828829a005269394220070d6200277b07d6a98294c8'
CPIO_SHA = '24e7e133f43c26dea816ce1a9c1c0b9361cfdab6edbea276ca857434bb18190e'
MOUNTS_SHA = '0feb7785f22c1d200bc42028c7b774becacc85e5568109cd27675824c157a6e7'
USB = ROOT/'device/huawei/lya/ack/android-init/init.lya-ack-usb.rc'
TARGET = '/system/etc/init/init.lya-ack-usb.rc'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    OUT.mkdir(mode=0o700, exist_ok=True)
    assert not (OUT/'system.img').exists(), 'Preserve prior candidate outputs'
    assert shutil.disk_usage(OUT).free > 8*1024**3
    assert sha(BASE) == SYSTEM_SHA
    parent_cpio = PARENT/'display-handoff.cpio'
    assert sha(parent_cpio) == CPIO_SHA
    mounts = PARENT/'prepare-mounts-display.sh'
    assert sha(mounts) == MOUNTS_SHA
    original = Ext4(BASE, OUT)
    old = original.read(TARGET)
    updated_rc = USB.read_bytes()
    assert updated_rc.count(b'/MaxPower 500') == 1
    assert updated_rc.replace(b'/MaxPower 500', b'/MaxPower 100') == old
    label = OUT/'usb-label'
    original.command('ea_get -f '+debug_quote(str(label))+' '+debug_quote(TARGET)+' security.selinux')
    image = OUT/'system.img'
    subprocess.run(['cp', '--reflink=auto', '--sparse=always', str(BASE), str(image)], check=True)
    batch = OUT/'patch.cmd'
    batch.write_text('\n'.join([
        'rm '+debug_quote(TARGET),
        'write '+debug_quote(str(USB))+' '+debug_quote(TARGET),
        'set_inode_field '+debug_quote(TARGET)+' mode 0100644',
        'set_inode_field '+debug_quote(TARGET)+' uid 0',
        'set_inode_field '+debug_quote(TARGET)+' gid 0',
        'ea_set -f '+debug_quote(str(label))+' '+debug_quote(TARGET)+' security.selinux',
    ])+'\n')
    result = subprocess.run(['debugfs', '-w', '-f', str(batch), str(image)], capture_output=True, check=True)
    (OUT/'debugfs.log').write_bytes(result.stdout+result.stderr)
    changed = Ext4(image, OUT)
    assert changed.read(TARGET) == updated_rc
    label_check = OUT/'usb-label-check'
    changed.command('ea_get -f '+debug_quote(str(label_check))+' '+debug_quote(TARGET)+' security.selinux')
    assert label_check.read_bytes() == label.read_bytes()
    result = subprocess.run(['e2fsck', '-fn', str(image)], capture_output=True)
    (OUT/'e2fsck.log').write_bytes(result.stdout+result.stderr)
    assert result.returncode == 0
    assert image.stat().st_size == BASE.stat().st_size
    before = read_archive(parent_cpio.read_bytes())
    assert before['sbin/lya-usb-init'][1] == (PARENT/'runtime-build/init').read_bytes()
    staged = OUT/'runtime'
    shutil.copytree(PARENT/'runtime', staged)
    ids = staged/'android-handoff-ids.h'
    old_rc_sha = hashlib.sha256(old).hexdigest()
    ids_before = ids.read_text()
    assert ids_before.count(old_rc_sha) == 1
    ids.write_text(ids_before.replace(old_rc_sha, sha(USB)))
    # Frozen runtime sources retain the GPU gate, watchdog, data and loop checks.
    changes = [p.relative_to(staged).as_posix() for p in staged.rglob('*') if p.is_file()
               and p.read_bytes() != (PARENT/'runtime'/p.relative_to(staged)).read_bytes()]
    assert changes == ['android-handoff-ids.h']
    runtime.RUNTIME = staged
    runtime.WORKDIR = OUT/'runtime-build'
    binary, unused, commands, inputs = runtime.compile_runtime(False)
    after = dict(before)
    mode, unused, major, minor = before['sbin/lya-usb-init']
    after['sbin/lya-usb-init'] = mode, binary.read_bytes(), major, minor
    payload = runtime.archive([(name, *entry) for name, entry in after.items()])
    assert read_archive(payload) == after
    assert [name for name in before if before[name] != after[name]] == ['sbin/lya-usb-init']
    handoff = OUT/'charging-handoff.cpio'
    handoff.write_bytes(payload)
    inputs.update({str(p.relative_to(ROOT)): sha(p) for p in
                   [Path(__file__).resolve(), USB, *sorted(staged.rglob('*.h')), *sorted(staged.rglob('*.cpp'))]})
    report = {'status': 'usb_500_matched_system_handoff_prepared_not_device_staged',
              'system_base_sha256': SYSTEM_SHA, 'system_sha256': sha(image),
              'system_bytes': image.stat().st_size, 'parent_cpio_sha256': CPIO_SHA,
              'handoff_sha256': sha(handoff), 'mounts_sha256': MOUNTS_SHA,
              'usb_rc_sha256': sha(USB), 'old_usb_rc_sha256': old_rc_sha,
              'selinux_label_preserved': True, 'ext4_check_passed': True,
              'runtime_changed_files': changes, 'cpio_changed_files': ['sbin/lya-usb-init'],
              'compile_commands': commands, 'inputs': inputs}
    (OUT/'manifest.json').write_text(json.dumps(report, indent=2)+'\n')
    (ROOT/'reports/ack-charging-system-host.json').write_text(json.dumps(report, indent=2)+'\n')
    print('USB_500_MATCHED_SYSTEM_HANDOFF_PREPARED', report['system_sha256'], report['handoff_sha256'])


if __name__ == '__main__':
    main()
