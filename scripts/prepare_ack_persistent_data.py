#!/usr/bin/env python3
"""Prepare a 4-GiB file-backed /data and paired handoff; never access the phone.

Reuse the current unified kernel's runtime and system image. No repartitioning,
automatic reformat on boot, or changes to Huawei system/vendor partitions.
"""
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from check_image import Ext4, debug_quote
from prepare_ack_usb_startup_initramfs import read_archive
import prepare_ack_usb_initramfs as runtime

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-persistent-data-v1'
PARENT = ROOT / 'work/lya-wifi-private-build/policy-v44'
BASE = ROOT / 'work/ack-setup-no-bluetooth-v2/system.img'
BASE_SHA = '6684442db45cc917c216ae259cbf311e0ba8d05d713e675856d3cbd3a1ee2307'
FILES = ROOT / 'device/huawei/lya/ack/android-init'
SIZE = 4 * 1024**3


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Unexpected input at ' + old[:100])
    return text.replace(old, new, 1)


def run(name, argv, **kwargs):
    result = subprocess.run(list(map(str, argv)), capture_output=True, timeout=300, **kwargs)
    (OUT / (name + '.log')).write_bytes(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(name + ': ' + result.stderr.decode(errors='replace')[-2000:])
    return result


def main():
    os.umask(0o077)
    OUT.mkdir(mode=0o700, exist_ok=True)
    assert not (OUT / 'manifest.json').exists(), 'Do not overwrite a frozen candidate'
    assert sha(BASE) == BASE_SHA
    assert shutil.disk_usage(OUT).free > 8 * 1024**3
    rc = FILES / 'diagnostic/init.lya-ack-persistent-platform.rc'
    target = '/system/etc/init/hw/init.lya-ack-platform.rc'
    original = Ext4(BASE, OUT)
    old_rc = original.read(target)
    assert b'exec_start lya_ack_ramdata_format' in old_rc
    label = OUT / 'platform-label'
    original.command('ea_get -f ' + debug_quote(str(label)) + ' ' + debug_quote(target) + ' security.selinux')
    image = OUT / 'system.img'
    assert not image.exists()
    run('copy-system', ['cp', '--reflink=auto', '--sparse=always', BASE, image])
    batch = OUT / 'system-debugfs.cmd'
    batch.write_text('\n'.join([
        'rm ' + debug_quote(target),
        'write ' + debug_quote(str(rc)) + ' ' + debug_quote(target),
        'set_inode_field ' + debug_quote(target) + ' mode 0100644',
        'set_inode_field ' + debug_quote(target) + ' uid 0',
        'set_inode_field ' + debug_quote(target) + ' gid 0',
        'ea_set -f ' + debug_quote(str(label)) + ' ' + debug_quote(target) + ' security.selinux',
    ]) + '\n')
    run('system-debugfs', ['debugfs', '-w', '-f', batch, image])
    updated = Ext4(image, OUT)
    assert updated.read(target) == rc.read_bytes()
    checklabel = OUT / 'platform-label-check'
    updated.command('ea_get -f ' + debug_quote(str(checklabel)) + ' ' + debug_quote(target) + ' security.selinux')
    assert checklabel.read_bytes() == label.read_bytes()
    run('system-e2fsck', ['e2fsck', '-fn', image])
    userdata = OUT / 'userdata.empty.img'
    assert not userdata.exists()
    with userdata.open('xb') as stream:
        stream.truncate(SIZE)
    tools = ROOT / 'work/out-gapps/host/linux-x86/bin'
    conf = ROOT / 'work/out-gapps/target/product/lya/system/etc/mke2fs.conf'
    assert conf.exists()
    run('userdata-format', [tools / 'mke2fs', '-t', 'ext4', '-b', '4096', '-I', '256',
        '-m', '0', '-L', 'lya-android17', '-O', 'verity', '-E',
        'lazy_itable_init=0,lazy_journal_init=0,nodiscard', '-F', userdata],
        env={**os.environ, 'MKE2FS_CONFIG': str(conf)})
    run('userdata-e2fsck', [tools / 'e2fsck', '-fn', userdata])
    with userdata.open('rb') as stream:
        stream.seek(1024 + 104)
        import uuid
        fs_uuid = str(uuid.UUID(bytes=stream.read(16)))
    with userdata.open('rb') as src, (OUT / 'userdata.empty.img.gz').open('xb') as dst:
        with gzip.GzipFile(filename='', fileobj=dst, mode='wb', compresslevel=1, mtime=0) as packed:
            shutil.copyfileobj(src, packed, 1024**2)
    staged = OUT / 'runtime'
    assert not staged.exists()
    shutil.copytree(PARENT / 'runtime', staged)
    ids = staged / 'android-handoff-ids.h'
    text = ids.read_text()
    text = replace(text, hashlib.sha256(old_rc).hexdigest(), sha(rc))
    ids.write_text(text)
    header = staged / 'android-handoff.h'
    text = header.read_text()
    text = replace(text, 'static bool handoff_graphics_loops(bool detached) {',
                   '#include "persistent-data.h"\n\nstatic bool handoff_graphics_loops(bool detached) {')
    text = replace(text, 'if (!handoff_graphics_loops(false) || getpid() != 1 ||',
                   'if (!lya_persistent_data_ready(false) || !handoff_graphics_loops(false) || getpid() != 1 ||')
    for node in ('sdd', 'sdd67'):
        text = replace(text, f'        !handoff_read_equals("/sys/class/block/{node}/ro", "1") ||\n', '')
    text = replace(text, '        !handoff_graphics_loops(true) ||',
                   '        !lya_persistent_data_ready(true) || !handoff_graphics_loops(true) ||')
    header.write_text(text)
    shutil.copyfile(FILES / 'persistent-data.h', staged / 'persistent-data.h')
    runtime.RUNTIME = staged
    runtime.WORKDIR = OUT / 'runtime-build'
    binary, _, commands, _ = runtime.compile_runtime(False)
    parent_cpio = PARENT / 'lya-wifi-handoff.cpio'
    before = read_archive(parent_cpio.read_bytes())
    after = dict(before)
    mode, _, major, minor = after['sbin/lya-usb-init']
    after['sbin/lya-usb-init'] = mode, binary.read_bytes(), major, minor
    payload = runtime.archive([(name, *record) for name, record in after.items()])
    assert read_archive(payload) == after
    assert [name for name in before if before[name] != after[name]] == ['sbin/lya-usb-init']
    (OUT / 'lya-wifi-handoff.cpio').write_bytes(payload)
    # Reuse existing content checks, but require GPU arming while all disks are
    # still RO. Only then allow the userdata partition and its parent writable.
    mount_source = ROOT / 'work/ack-setup-audiofx-system-v1/prepare-mounts.sh'
    mounts = mount_source.read_text()
    mounts = replace(mounts, 'stage=/mnt/lya-a17-stage',
        '[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]\n'
        'stage=/mnt/lya-a17-stage')
    mounts = replace(mounts, 'tb mount -t f2fs -o ro,norecovery,nosuid,nodev,noexec /dev/sdd67 "$stage"',
        'tb blockdev --setrw /dev/sdd\ntb blockdev --setrw /dev/sdd67\n'
        'tb mount -t f2fs -o rw,nosuid,nodev,noexec,noatime,nodiscard,background_gc=off /dev/sdd67 "$stage"')
    mounts = replace(mounts, 'for loop in loop0 loop1; do', 'for loop in loop2 loop0 loop1; do')
    # e2fsck and its libraries execute from this RO loop during preparation.
    mounts = replace(mounts,
        'tb mount -t ext4 -o ro,noload,nosuid,nodev,noexec /dev/loop0 "$system"',
        'tb mount -t ext4 -o ro,noload,nosuid,nodev /dev/loop0 "$system"')
    mounts = replace(mounts,
        ' if [ "$mounted_stage" = 1 ]; then tb umount "$stage" || true; fi',
        ' tb sync\n if [ "$mounted_stage" = 1 ]; then tb umount "$stage" || return 1; fi\n'
        ' tb blockdev --setro /dev/sdd67\n tb blockdev --setro /dev/sdd')
    mounts = replace(mounts, '[ ! -e /sys/class/block/loop1/loop/backing_file ]',
        '[ ! -e /sys/class/block/loop1/loop/backing_file ]\n[ ! -e /sys/class/block/loop2/loop/backing_file ]')
    addition = f'''file="$stage/unencrypted/lya-ack/userdata.img"
[ -f "$file" ] && [ ! -L "$file" ]
[ "$(tb stat -c %s "$file")" = {SIZE} ]
[ "$(tb stat -c %h "$file")" = 1 ]
tb losetup /dev/loop2 "$file"
[ "$(tb blockdev --getro /dev/loop2)" = 0 ]
[ "$(tb blockdev --getsize64 /dev/loop2)" = {SIZE} ]
tb blkid /dev/loop2 | tb grep -F 'UUID="{fs_uuid}"' >/dev/null
# Check/replay only this EXT4 image before exposing it to Android. No mkfs.
set +e
LD_LIBRARY_PATH="$system/system/lib64:$system/system/lib64/bootstrap" \\
 "$system/system/bin/bootstrap/linker64" "$system/system/bin/e2fsck" -p /dev/loop2
fsck_status=$?
set -e
[ "$fsck_status" -le 1 ]
'''
    mounts = replace(mounts, 'trap - EXIT\necho ACK_GRAPHICS_HANDOFF_MOUNTS_READY',
                     addition + 'trap - EXIT\necho ACK_PERSISTENT_HANDOFF_MOUNTS_READY')
    (OUT / 'prepare-mounts.sh').write_text(mounts)
    report = {'status': 'host_prepared_not_device_tested', 'userdata_bytes': SIZE,
        'userdata_uuid': fs_uuid, 'userdata_empty_sha256': sha(userdata),
        'system_base_sha256': BASE_SHA, 'system_sha256': sha(image),
        'parent_cpio_sha256': sha(parent_cpio), 'cpio_sha256': sha(OUT / 'lya-wifi-handoff.cpio'),
        'inputs': {str(p.relative_to(ROOT)): sha(p) for p in [Path(__file__), rc,
            FILES / 'persistent-data.h', conf, mount_source, tools / 'mke2fs']},
        'compile_commands': commands,
        'limitations': ['Unencrypted diagnostic data; no file encryption.',
            'Huawei F2FS writable compatibility and two Android boots remain untested.',
            'System/vendor loops remain RO; userdata partition becomes writable.']}
    (OUT / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    print('PERSISTENT_DATA_PREPARED', report['system_sha256'], fs_uuid)


if __name__ == '__main__':
    main()
