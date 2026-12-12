#!/usr/bin/env python3
"""Prepare the stock fingerprint runtime offline from the matched EMUI 9 images."""
import argparse
from collections import deque
import hashlib
import io
import json
from pathlib import Path
import tempfile

from elftools.elf.elffile import ELFFile

from huawei_vendor_erofs import HuaweiVendor
from verify_lya_erofs_huawei_vle import IMAGE_SHA as VENDOR_SHA

ROOT = Path(__file__).resolve().parents[1]
SYSTEM_SHA = 'bd81799306e7e7c8104fba27185949db1696144733e395395c48f09361fb47a6'
TEE_MANIFEST_SHA = '678efd167eaa51cbc2fa16a7f4ef48fa153d41815b0d773490f4b2ba63fbcabe'

# Inodes from dump.erofs --path, pinned by the full image hashes.
VENDOR_FILES = {
    'bin/hw/vendor.huawei.hardware.biometrics.fingerprint@2.1-service': 1405795,
    'bin/hw/android.hardware.gatekeeper@1.0-service': 762473,
    'bin/fd1bbfb2-9a62-4b27-8fdb-a503529076af.sec': 374784,
    'bin/fpkit_goodix_baikal_ud_ta.sec': 795648,
    'bin/fpkit_goodix_baikal_ud_tony_ta.sec': 982400,
    'lib64/hw/udfingerprint.kirin980.so': 5202204,
    'lib64/hw/android.hardware.gatekeeper@1.0-impl.so': 5201503,
    'lib64/hw/gatekeeper.kirin980.so': 5201774,
    'lib64/lib_ud_fpc_tac_shared.so': 5206272,
    'lib64/libhwlog.so': 5214492,
    'lib64/libiawareperf_client.so': 5214513,
    'lib64/libimonitor.so': 5214538,
    'lib64/libxcollie.so': 5220826,
    'lib64/vendor.huawei.hardware.biometrics.fingerprint@2.1.so': 5221361,
    'lib64/vendor.huawei.hardware.hwvibrator@1.0.so': 5222361,
    'lib64/vendor.huawei.hardware.iawareperf@1.0.so': 5222383,
}
SYSTEM_FILES = {
    'system/lib64/vndk-28/android.hardware.biometrics.fingerprint@2.1.so': 4576590,
    'system/lib64/vndk-28/android.hardware.gatekeeper@1.0.so': 4576953,
    'system/lib64/vndk-28/android.hardware.vibrator@1.0.so': 4577792,
    'system/lib64/vndk-sp-28/liblzma.so': 4580332,
    'system/lib64/vndk-sp-28/libunwindstack.so': 4580363,
}
KEYMASTER_VENDOR_FILES = {
    'bin/hw/android.hardware.keymaster@3.0-service': 795753,
    'lib64/hw/android.hardware.keymaster@3.0-impl.so': 5201664,
    'lib64/hw/keystore.kirin980.so': 5202035,
    'lib64/libbyodca.so': 5207673,
    'lib64/libkeymaster3device.so': 5214689,
}
KEYMASTER_SYSTEM_FILES = {
    'system/lib64/vndk-28/android.hardware.keymaster@3.0.so': 4577152,
    'system/lib64/vndk-28/libclang_rt.ubsan_standalone-aarch64-android.so': 4578304,
    'system/lib64/vndk-28/libkeymaster_messages.so': 4578798,
    'system/lib64/vndk-28/libkeymaster_portable.so': 4578816,
    'system/lib64/vndk-28/libpuresoftkeymasterdevice.so': 4579034,
}
KEYMASTER_MODULE = Path('vendor/lib64/hw/keystore.kirin980.so')
KEYMASTER_NAMESPACE = Path('vendor/lib64/lya-keymaster-v28')
BIONIC_LIBS = {'libc.so', 'libdl.so', 'libm.so', 'ld-android.so'}


def read_files(path, expected, files):
    with path.open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
            raise ValueError(f'Unexpected image hash for {path}')
        image = HuaweiVendor(stream)
        return {Path(name): image.read_inode(nid)[0] for name, nid in files.items()}


def needed(data):
    elf = ELFFile(io.BytesIO(data))
    if elf.elfclass != 64 or elf.header.e_machine != 'EM_AARCH64':
        raise ValueError('Expected an AArch64 stock runtime')
    return [tag.needed for tag in elf.get_section_by_name('.dynamic').iter_tags('DT_NEEDED')]


def keymaster_namespace(files, runtime):
    libraries = dict(runtime)
    libraries.update((path.name, data) for path, data in files.items() if path.suffix == '.so')
    pending = deque([KEYMASTER_MODULE.name])
    seen = set(BIONIC_LIBS)
    isolated = {}
    while pending:
        name = pending.popleft()
        if name in seen:
            continue
        seen.add(name)
        if name not in libraries:
            raise ValueError(f'The private Keymaster namespace needs {name}')
        data = libraries[name]
        isolated[KEYMASTER_NAMESPACE / name] = data
        pending.extend(needed(data))
    return isolated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor', required=True, type=Path, help='Raw stock vendor.img')
    parser.add_argument('--system', required=True, type=Path, help='Expanded stock system image')
    parser.add_argument('--stock-services', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--with-keymaster', action='store_true',
                        help='Include the matched legacy Keymaster libraries for adapter development')
    args = parser.parse_args()

    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work') or output.exists():
        parser.error('--output must be a new directory under work/')
    stock = args.stock_services.resolve()
    if hashlib.sha256((stock / 'sha256sums').read_bytes()).hexdigest() != TEE_MANIFEST_SHA:
        raise ValueError('Expected the verified original TrustedCore service bundle')
    runtime = {}
    for entry in (stock / 'sha256sums').read_text().splitlines():
        digest, name = entry.split('  ', 1)
        path = Path(name)
        if path.parent != Path('legacy-vendor'):
            continue
        data = (stock / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f'Mismatched runtime dependency {path}')
        runtime[path.name] = data

    vendor_files = VENDOR_FILES | KEYMASTER_VENDOR_FILES if args.with_keymaster else VENDOR_FILES
    system_files = SYSTEM_FILES | KEYMASTER_SYSTEM_FILES if args.with_keymaster else SYSTEM_FILES
    vendor = read_files(args.vendor, VENDOR_SHA, vendor_files)
    system = read_files(args.system, SYSTEM_SHA, system_files)
    files = {Path('vendor') / name: data for name, data in vendor.items()}
    files.update({Path('legacy-vendor') / name.name: data for name, data in system.items()})
    if args.with_keymaster:
        files.update(keymaster_namespace(files, runtime))
    available = set(runtime) | {path.name for path in files} | BIONIC_LIBS
    manifest_files = {}
    for path, data in files.items():
        dependencies = [] if path.suffix == '.sec' else needed(data)
        if missing := set(dependencies) - available:
            raise ValueError(f'{path} needs missing libraries {sorted(missing)}')
        manifest_files[str(path)] = {
            'sha256': hashlib.sha256(data).hexdigest(),
            'dt_needed': dependencies,
        }

    manifest = {
        'status': 'archive_prepared_no_device_execution',
        'source_sha256': {'vendor': VENDOR_SHA, 'system': SYSTEM_SHA},
        'stock_tee_manifest_sha256': TEE_MANIFEST_SHA,
        'files': manifest_files,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / 'runtime'
        staging.mkdir(mode=0o700)
        for path, data in files.items():
            dest = staging / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            if path.parent == Path('vendor/bin/hw'):
                dest.chmod(0o700)
        (staging / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        staging.rename(output)
    print(f'STOCK_FINGERPRINT_RUNTIME_PREPARED {len(files)} files {output.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
