#!/usr/bin/env python3
"""Prepare verified LYA stock inputs from local firmware or manufacturer URLs."""

import argparse
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path
from urllib.parse import urlsplit

from lya_stock_image import StockImages

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / 'config/stock-inputs.json'
PREPARED = ROOT / 'work/stock-inputs'
VARIANTS = ('emui9', 'emui12')
ISP = 'emui9/isp_firmware.bin'
PCIE = 'emui9/pcie-phy.bin'
UFS = 'emui9/ufs-mphy.bin'
LIBTEEC = 'trustedcore/vendor/etc/vintf/manifest/lya-libteec.xml'
LIBTEEC_MATRIX = ROOT / 'device/huawei/lya_ack/authentication/trustedcore/compatibility_matrix.xml'
SPECIAL = {
    ISP: '596ae1c9dc09abc532fc52eb8187fa7d9a62b8021f0baabc59f614d313a048b3',
    PCIE: '4f33011baf50feb8b71eb3ba99fbb37695c493d9260a8ab44eff57e50d078e08',
    UFS: 'b9d5dfcde013fc1a63f0cf6594bdffa3347c0cbdef0d7cb4517307baf63d9b9e',
    LIBTEEC: '5157af4b72ba94b8458816f23eb72bb15cb3e1db407019aaae96ebe3b1531e5b',
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def file_hash(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def inventory():
    return json.loads(CONFIG.read_text())


def camera_input(path):
    return path == ISP or path.startswith(('emui9/odm/lib64/hwcam/', 'emui12/camera/'))


def expected_files(*, include_camera=True):
    files = {path: record['sha256'] for path, record in inventory()['files'].items()} | SPECIAL
    return {path: digest for path, digest in files.items() if include_camera or not camera_input(path)}


def verify_prepared(directory, paths=None, *, include_camera=True):
    expected = expected_files(include_camera=include_camera)
    requested = sorted(expected if paths is None else paths)
    missing = []
    changed = []
    for relative in requested:
        path = directory / relative
        if not path.is_file():
            missing.append(relative)
        elif path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()) or file_hash(path) != expected[relative]:
            changed.append(relative)
    if missing or changed:
        diagnostics = [*(f'missing {item}' for item in missing), *(f'hash mismatch {item}' for item in changed)]
        raise ValueError('Stock preparation is incomplete\n' + '\n'.join(diagnostics))


def acquire(source, expected, role, cache):
    if source.startswith(('https://', 'http://')):
        url = urlsplit(source)
        if url.scheme != 'https' or not url.netloc or url.username or url.password:
            raise ValueError(f'{role} must use a public HTTPS download URL')
        cache.mkdir(exist_ok=True, mode=0o700)
        path = cache / f'{role}-{digest(source.encode())}.zip'
        if path.is_file() and (expected is None or file_hash(path) == expected):
            return path
        with tempfile.TemporaryDirectory(dir=cache) as temporary:
            download = Path(temporary) / 'firmware.zip'
            # Avoid writing URLs and optional CDN tokens into progress logs.
            print(f'Downloading {role} stock firmware', flush=True)
            result = subprocess.run(['curl', '--fail', '--location', '--silent', '--show-error',
                                     '--proto', '=https', '--proto-redir', '=https', '--retry', '2',
                                     '--connect-timeout', '20', '--max-filesize', str(16 * 1024**3),
                                     '--output', download, '--', source], capture_output=True)
            if result.returncode:
                raise ValueError(f'{role} download failed (curl exit {result.returncode})')
            if expected and file_hash(download) != expected:
                raise ValueError(f'{role} archive SHA-256 does not match the stock package pin')
            download.replace(path)
        return path
    path = Path(source).expanduser().resolve()
    if not path.is_file() and not path.is_dir():
        raise ValueError(f'{role} firmware input does not exist: {path}')
    if expected and (not path.is_file() or file_hash(path) != expected):
        raise ValueError(f'{role} archive SHA-256 does not match the stock package pin')
    return path


def read_isp(image):
    if image is None:
        return None
    if image.stat().st_size > 16 * 1024**2:
        raise ValueError('Unexpected ISP partition size')
    return image.read_bytes()


def read_kernel(kernel):
    if kernel is None or kernel.stat().st_size > 32 * 1024**2:
        return None
    packed = kernel.read_bytes()
    header = next((i for i in (0, 4096) if packed[i:i + 8] == b'ANDROID!'), None)
    if header is None:
        return None
    unpack = zlib.decompressobj(wbits=31)
    data = unpack.decompress(packed[header + 2048:], 64 * 1024**2)
    if not unpack.eof:
        raise ValueError('Invalid or oversized EMUI 9 kernel gzip payload')
    return data


def libteec_manifest():
    interface = ET.parse(LIBTEEC_MATRIX).getroot().find("hal[name='vendor.huawei.hardware.libteec']")
    if interface is None:
        raise ValueError('The TrustedCore compatibility matrix is missing LibTEEC')
    manifest = ET.Element('manifest', version='9.0', type='device')
    hal = ET.SubElement(manifest, 'hal', format=interface.attrib['format'])
    ET.SubElement(hal, 'name').text = interface.findtext('name')
    ET.SubElement(hal, 'transport').text = 'hwbinder'
    version = interface.findtext('version')
    name = interface.findtext('interface/name')
    instance = interface.findtext('interface/instance')
    ET.SubElement(hal, 'fqname').text = f'@{version}::{name}/{instance}'
    ET.indent(manifest, space='    ')
    return ET.tostring(manifest, encoding='utf-8') + b'\n'


def put(directory, relative, data, expected):
    if data is None or digest(data) != expected:
        return False
    output = directory / relative
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    return True


def erofs_tool(value, name):
    if value:
        return value
    local = ROOT / 'work/host-erofs/bin' / name
    return local if local.is_file() else name


def prepare(args, output, config, download_cache):
    options = vars(args)
    sources = {}
    for key in VARIANTS:
        stock = config['firmware'][key]
        source = options[key] or stock['url']
        if not source:
            raise ValueError(f'Provide --{key} with the stock archive or its HTTPS URL')
        expected = options[f'{key}_sha256'] or (stock['sha256'] if source == stock['url'] else None)
        sources[key] = acquire(source, expected, key, download_cache)
    missing = []
    with tempfile.TemporaryDirectory(prefix='.stock-images-', dir=output.parent) as tmp:
        for key in VARIANTS:
            inputs = {path: identity for path, identity in config['files'].items()
                      if identity['firmware'] == key and (not args.without_camera or not camera_input(path))}
            partitions = {identity['partition'] for identity in inputs.values()}
            if key == 'emui9':
                partitions.add('kernel')
                if not args.without_camera and args.isp_firmware is None:
                    partitions.add('isp_firmware')
            images = StockImages(sources[key], Path(tmp) / key, legacy=key == 'emui9',
                                 dump=erofs_tool(args.dump_erofs, 'dump.erofs'), fsck=erofs_tool(args.fsck_erofs, 'fsck.erofs'))
            images.load(partitions)
            staged = {}
            for path, record in inputs.items():
                reference = (record['partition'], record['path'])
                original = staged.get(reference)
                data = original.read_bytes() if original else images.read(*reference)
                if put(output, path, data, record['sha256']):
                    staged[reference] = output / path
                else:
                    missing.append(path)
            if key == 'emui9':
                kernel = read_kernel(images.raw('kernel')) or b''
                extras = {PCIE: kernel[36683480:36683480 + 8560],
                          UFS: kernel[40503184:40503184 + 12288],
                          LIBTEEC: libteec_manifest()}
                if not args.without_camera:
                    extras[ISP] = read_isp(args.isp_firmware or images.raw('isp_firmware'))
                for path, data in extras.items():
                    if not put(output, path, data, SPECIAL[path]):
                        missing.append(path)
            shutil.rmtree(images.scratch)
            print(f'Checked {key} stock inputs', flush=True)
    (output / 'status.json').write_text(json.dumps({'missing': sorted(missing)}, indent=2) + '\n')
    return missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in VARIANTS:
        parser.add_argument(f'--{name}', help='Stock ZIP, UPDATE.APP, super.img, image directory or HTTPS URL')
        parser.add_argument(f'--{name}-sha256', help='SHA-256 of the entire stock archive when available')
    parser.add_argument('--isp-firmware', type=Path, help='Full, read-only isp_firmware partition dump from matching EMUI 9')
    parser.add_argument('--without-camera', action='store_true',
                        help='Prepare stock inputs without Huawei Camera support')
    parser.add_argument('--camera-if-available', action='store_true',
                        help='Include camera inputs when a matching ISP partition is supplied or already prepared')
    parser.add_argument('--output', type=Path, default=PREPARED)
    parser.add_argument('--dump-erofs', type=Path)
    parser.add_argument('--fsck-erofs', type=Path)
    parser.add_argument('--allow-incomplete', action='store_true', help='Stage the verified subset and list missing files')
    args = parser.parse_args()
    if args.without_camera and args.isp_firmware is not None:
        parser.error('--isp-firmware requires camera inputs')
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work') or output == ROOT / 'work':
        parser.error('Choose an output directory below work/')
    if args.camera_if_available and args.isp_firmware is None and not (output / ISP).exists():
        args.without_camera = True
    os.umask(0o077)
    output.parent.mkdir(parents=True, exist_ok=True)
    with (output.parent / '.lya-stock.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            if args.isp_firmware and (
                    not args.isp_firmware.is_file() or digest(read_isp(args.isp_firmware)) != SPECIAL[ISP]):
                raise ValueError('Supply the matching full EMUI 9 ISP partition. The OTA payload has different bytes.')
            missing_camera = []
            if output.exists():
                if args.allow_incomplete or any(vars(args)[key] for key in VARIANTS):
                    raise ValueError('The output exists. Reuse it or choose a separate --output directory.')
                expected = expected_files(include_camera=not args.without_camera)
                if args.isp_firmware:
                    # The build uses the ISP file to detect a completed camera input set.
                    missing_camera = [name for name in sorted(expected, key=lambda name: (name == ISP, name))
                                      if camera_input(name) and not (output / name).exists()
                                      and not (output / name).is_symlink()]
                verify_prepared(output, set(expected) - set(missing_camera))
                if not missing_camera:
                    print(f'Stock inputs already verified in {output}')
                    return
                for name in missing_camera:
                    if not (output / name).resolve().is_relative_to(output):
                        raise ValueError(f'Camera input destination escapes the prepared directory: {name}')
            with tempfile.TemporaryDirectory(prefix=f'.{output.name}-', dir=output.parent) as temp:
                stage = Path(temp) / 'inputs'
                stage.mkdir()
                missing = prepare(args, stage, inventory(), output.parent / 'stock-downloads')
                if missing and not args.allow_incomplete:
                    raise ValueError('Missing or different stock bytes\n' + '\n'.join(sorted(missing)) +
                                     '\nUse --allow-incomplete to keep the verified subset.')
                if missing_camera:
                    for name in missing_camera:
                        target = output / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        (stage / name).replace(target)
                    (stage / 'status.json').replace(output / 'status.json')
                    print(f'Added {len(missing_camera)} verified camera inputs to {output}')
                    return
                stage.rename(output)
            count = len(expected_files(include_camera=not args.without_camera)) - len(missing)
            print(f'Staged {count} verified inputs in {output}')
            if missing:
                print('Missing or different stock inputs\n' + '\n'.join(sorted(missing)))
        except (OSError, ValueError, subprocess.CalledProcessError, zlib.error) as error:
            parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
