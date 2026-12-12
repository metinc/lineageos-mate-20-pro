"""Derive a matched vendor, mounts and handoff for the LYA torch provider."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

from build_ack_torch_hal import BINARY, HAL, build_hal
from check_image import Ext4, debug_quote
from prepare_ack_radio_vendor import logged, read_label
from prepare_ack_speaker_boot import HOST, digest_key, prepare_handoff, sha

FILES = {
    '/bin/hw/' + BINARY: (BINARY, 0o755, 'hal_camera_default_exec'),
    '/etc/init/torch-lya.rc': ('torch-lya.rc', 0o644, 'vendor_configs_file'),
    '/etc/vintf/manifest/torch-lya.xml': ('torch-lya.xml', 0o644, 'vendor_configs_file'),
    '/etc/permissions/android.hardware.camera.flash.xml': (
        'android.hardware.camera.flash.xml', 0o644, 'vendor_configs_file'),
}


def prepare_vendor(out, base, image, files=FILES, sources=None, directories=(), replace=()):
    if sources is None:
        sources = {BINARY: build_hal(out)}
    original = Ext4(base, out)
    edits = []
    checks = {}
    replaced = {}
    labels = {}
    init = next((name for path, (name, _, _) in files.items() if path.startswith('/etc/init/')), None)
    if init:
        logged([HOST / 'bin/host_init_verifier', sources.get(init, HAL / init)], out / 'init-verifier.log')
    for path, context in directories:
        if original.stat(path):
            continue
        label = out / f'dir-{len(edits)}-label'
        label.write_bytes(f'u:object_r:{context}:s0\0'.encode())
        edits.extend([f'mkdir {path}', f'ea_set -f {debug_quote(str(label))} {path} security.selinux'])
    for index, (path, (name, mode, context)) in enumerate(files.items()):
        source = sources.setdefault(name, HAL / name)
        digest = sha(source)
        label = f'u:object_r:{context}:s0\0'.encode()
        existing = original.stat(path)
        if path in replace:
            if (not existing or existing['mode'] != mode or
                    read_label(original, path, out / f'original-label-{index}') != label):
                raise ValueError(f'Unexpected vendor entry at {path}')
            replaced[sha(original.dump(path, out / f'original-{index}'))] = digest
            edits.append(f'rm {path}')
        elif existing:
            raise ValueError(f'Camera vendor entry already exists: {path}')
        else:
            checks['/mnt/lya-a17-vendor' + path] = digest
        label_path = out / f'label-{index}'
        label_path.write_bytes(label)
        labels[path] = label
        edits.extend([f'write {debug_quote(str(source))} {path}',
                      f'set_inode_field {path} mode {0o100000 | mode:07o}',
                      f'ea_set -f {debug_quote(str(label_path))} {path} security.selinux'])

    subprocess.run(['cp', '--reflink=auto', '--sparse=always', base, image], check=True)
    batch = out / 'vendor-edits'
    batch.write_text('\n'.join(edits) + '\n')
    logged(['debugfs', '-w', '-f', batch, image], out / 'debugfs.log')
    logged(['e2fsck', '-fn', image], out / 'e2fsck.log')
    updated = Ext4(image, out)
    for index, (path, (name, mode, _)) in enumerate(files.items()):
        readback = updated.dump(path, out / f'readback-{index}')
        if (updated.stat(path)['mode'] != mode or sha(readback) != sha(sources[name]) or
                read_label(updated, path, out / f'readback-label-{index}') != labels[path]):
            raise ValueError(f'Camera vendor readback failed at {path}')
    return checks, replaced


def prepare(vendor, handoff, mounts, cache):
    cache.mkdir(exist_ok=True)
    inputs = {name: sha(path) for name, path in
              (('vendor', vendor), ('handoff', handoff), ('mounts', mounts))}
    key = digest_key([*inputs.values(), sha(Path(__file__)),
                      sha(Path(__file__).with_name('build_ack_torch_hal.py')),
                      *(sha(HAL / file) for file in sorted(
                          {'TorchProvider.cpp', *(entry[0] for entry in FILES.values() if entry[0] != BINARY)}))])
    result = cache / key
    files = (f'v-torch-{key[:12]}.img', 'torch-handoff.cpio', 'mounts.sh')
    if not result.exists():
        if shutil.disk_usage(cache).free < 2 * vendor.stat().st_size:
            raise ValueError('Insufficient space to derive the torch vendor image')
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            out = Path(tmp) / key
            out.mkdir()
            image = out / files[0]
            checks, replaced = prepare_vendor(out, vendor, image)
            cpio, script = prepare_handoff(out, vendor, image, handoff, mounts, checks, replaced)
            cpio = cpio.rename(out / files[1])
            (out / 'manifest.json').write_text(json.dumps({
                'inputs': inputs, 'files': {p.name: sha(p) for p in (image, cpio, script)},
            }, indent=2) + '\n')
            out.rename(result)
    report = json.loads((result / 'manifest.json').read_text())
    if (report['inputs'] != inputs or set(report['files']) != set(files) or
            any(sha(result / name) != digest for name, digest in report['files'].items())):
        raise ValueError('Torch vendor/handoff cache readback mismatch')
    return tuple(result / name for name in files), report
