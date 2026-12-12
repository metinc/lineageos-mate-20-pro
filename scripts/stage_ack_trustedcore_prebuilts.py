#!/usr/bin/env python3
"""Stage the verified EMUI TrustedCore inputs for both ACK user products."""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from prepare_lya_stock import PREPARED, expected_files, verify_prepared

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/ack-emui9-tee-trigger-v1/stock-services/empty-sec-storage.img'
DEST = ROOT / 'work/android/vendor/huawei/lya_auth_generated'
AUTH = ROOT / 'work/ack-fingerprint/release-integration/trustedcore-runtime/stock-auth-runtime-v2'
SEED_SHA256 = '9e7fa29a48d290dc9458cd0d1e959fc962e33e5e48c0a20fe442be83766ef234'
TEE_INVENTORY_SHA256 = '678efd167eaa51cbc2fa16a7f4ef48fa153d41815b0d773490f4b2ba63fbcabe'
AUTH_INVENTORY_SHA256 = '26562d2b1540eaab5347f5c2fdf1ee250c751b342db94b5c3737e133c0fd426a'
BLUEPRINT = '''soong_namespace {}

prebuilt_etc {
    name: "lya_trustedcore_empty_store",
    src: "empty-store.img",
    filename_from_src: true,
    sub_dir: "lya-trustedcore",
}
'''

TEE_SERVICE = 'vendor.huawei.hardware.libteec@2.0-service'
TEE_IMPL = 'hw/vendor.huawei.hardware.libteec@2.0-impl.so'
GATEKEEPER_SERVICE = 'android.hardware.gatekeeper@1.0-service'
SYSTEM_CLIENT_LINK = 'SYSTEM/etc/native_packages.xml'
CLIENT_LINKS = {
    SYSTEM_CLIENT_LINK: '/vendor/etc/lya-trustedcore/system-native_packages.xml',
    'ROOT/res/native_packages.xml': '/vendor/etc/lya-trustedcore/res-native_packages.xml',
}
CLIENT_LINK_MODULE = 'lya_trustedcore_system_native_packages_link'
TEE_FILES = {
    'teecd': 'vendor/bin/teecd',
    'tee_auth_daemon': 'system/bin/lya-tee-auth/tee_auth_daemon',
    TEE_SERVICE: f'vendor/bin/lya-libteec/{TEE_SERVICE}',
    # The stock HIDL loader enumerates the standard HAL directories.
    TEE_IMPL: f'vendor/lib64/{TEE_IMPL}',
    'facts/libteec.xml': 'vendor/etc/vintf/manifest/lya-libteec.xml',
    'system-native_packages.xml': CLIENT_LINKS[SYSTEM_CLIENT_LINK].lstrip('/'),
    'vendor-native_packages.xml': 'vendor/etc/native_packages.xml',
    'res-native_packages.xml': CLIENT_LINKS['ROOT/res/native_packages.xml'].lstrip('/'),
    'legacy-vendor/libteec_vendor.so': 'vendor/lib64/libteec_vendor.so',
    'libc_secshared.so': 'vendor/lib64/libc_secshared.so',
    'legacy-vendor/libhardware.so': 'vendor/lib64/lya-gatekeeper/libhardware.so',
}
AUTH_FILES = {
    'vendor/lib64/hw/gatekeeper.kirin980.so',
    'vendor/lib64/hw/udfingerprint.kirin980.so',
    'vendor/lib64/lib_ud_fpc_tac_shared.so',
    'vendor/lib64/libhwlog.so',
    'vendor/lib64/libimonitor.so',
    'vendor/lib64/libxcollie.so',
    'vendor/bin/fd1bbfb2-9a62-4b27-8fdb-a503529076af.sec',
    'vendor/bin/fpkit_goodix_baikal_ud_ta.sec',
    'vendor/bin/fpkit_goodix_baikal_ud_tony_ta.sec',
}
KEYMASTER_FILES = {
    'vendor/bin/hw/android.hardware.keymaster@3.0-service':
        'vendor/bin/hw/android.hardware.keymaster@3.0-service',
    # HIDL accepts an implementation suffix. Keep the AOSP module's install path free.
    'vendor/lib64/hw/android.hardware.keymaster@3.0-impl.so':
        'vendor/lib64/hw/android.hardware.keymaster@3.0-impl-lya.so',
    'vendor/lib64/hw/keystore.kirin980.so': 'vendor/lib64/hw/keystore.kirin980.so',
    'vendor/lib64/libkeymaster3device.so': 'vendor/lib64/lya-keymaster/libkeymaster3device.so',
    **{f'legacy-vendor/{name}': f'vendor/lib64/lya-keymaster/{name}' for name in (
        'android.hardware.keymaster@3.0.so', 'libclang_rt.ubsan_standalone-aarch64-android.so',
        'libkeymaster_messages.so', 'libpuresoftkeymasterdevice.so',
    )},
}
GATEKEEPER_FILES = {
    f'vendor/bin/hw/{GATEKEEPER_SERVICE}': f'vendor/bin/hw/{GATEKEEPER_SERVICE}',
    'vendor/lib64/hw/android.hardware.gatekeeper@1.0-impl.so':
        'vendor/lib64/hw/android.hardware.gatekeeper@1.0-impl.so',
    'vendor/lib64/hw/gatekeeper.kirin980.so': 'vendor/lib64/hw/gatekeeper.kirin980.so',
    'legacy-vendor/android.hardware.gatekeeper@1.0.so':
        'vendor/lib64/lya-gatekeeper/android.hardware.gatekeeper@1.0.so',
}
TEE_PRIVATE = {
    'legacy-system': 'system/lib64/lya-teec-system',
    'legacy-vendor': 'vendor/lib64/lya-teec-vendor',
    'hw': 'vendor/lib64/lya-teec-vendor/hw',
}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def runtime_files():
    if PREPARED.is_dir():
        files = expected_files()
        paths = sorted(path for path in files if path.startswith('trustedcore/'))
        verify_prepared(PREPARED, paths)
        for path in paths:
            yield Path(path).relative_to('trustedcore'), PREPARED / path, files[path]
        return
    inventory = SOURCE.parent / 'sha256sums'
    if sha(inventory) != TEE_INVENTORY_SHA256:
        raise ValueError('Unexpected EMUI TrustedCore inventory')
    stock = {}
    for row in inventory.read_text().splitlines():
        digest, name = row.split('  ', 1)
        stock[name] = digest
    expected_auth = AUTH / 'manifest.json'
    if sha(expected_auth) != AUTH_INVENTORY_SHA256:
        raise ValueError('Expected the verified EMUI authentication runtime with the VNDK 28 namespace')
    auth = json.loads(expected_auth.read_text())['files']
    for src, dst in TEE_FILES.items():
        yield Path(dst), SOURCE.parent / src, stock[src]
    for name in sorted(stock):
        src = Path(name)
        if name != TEE_IMPL and src.suffix == '.so' and src.parent.as_posix() in TEE_PRIVATE:
            yield Path(TEE_PRIVATE[src.parent.as_posix()]) / src.name, SOURCE.parent / src, stock[name]
    modules = AUTH_FILES | {name for name in auth if '/lya-keymaster-v28/' in name}
    for name in sorted(modules):
        src = Path(name)
        dst = Path('vendor/lib64/lya-trustedcore-v28') / src.name if src.suffix == '.so' else src
        yield dst, AUTH / name, auth[name]['sha256']
    for files in (KEYMASTER_FILES, GATEKEEPER_FILES):
        for src, dst in files.items():
            yield Path(dst), AUTH / src, auth[src]['sha256']


def seed():
    if not PREPARED.is_dir():
        return SOURCE, SEED_SHA256
    directory = ROOT / 'work/generated-stock'
    directory.mkdir(mode=0o700, exist_ok=True)
    image = directory / 'empty-store.img'
    if not image.exists():
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            new_image = Path(tmp) / 'empty-store.img'
            subprocess.run(['mke2fs', '-q', '-F', '-t', 'ext4', '-b', '1024',
                            '-U', '5cb5b850-7f5b-417d-bbf8-3be8ab02c3da',
                            '-E', 'root_owner=0:0,lazy_itable_init=0,lazy_journal_init=0',
                            new_image, '12288'], check=True, umask=0o077)
            # Keep the first locally generated seed if another process staged it.
            try:
                os.link(new_image, image)
            except FileExistsError:
                pass
    return image, sha(image)


def runtime_blueprint(destination, prefix='lya_auth', shared_libraries=()):
    partition, area, *components = destination.parts
    path = '/'.join(components[:-1])
    name = destination.name
    module = prefix + '_' + re.sub(r'[^a-zA-Z0-9_]', '_', destination.as_posix())
    source = f"stock/{destination.as_posix()}"
    shared = area == 'lib64'
    binary = area == 'bin' and destination.suffix != '.sec'
    if shared or binary:
        kind = 'cc_prebuilt_library_shared' if shared else 'cc_prebuilt_binary'
        stem = name.removesuffix('.so') if shared else name
        props = (f'    stem: "{stem}",\n    compile_multilib: "64",\n'
                 '    stl: "none",\n    system_shared_libs: [],\n'
                 '    strip: { none: true },\n    check_elf_files: false,\n')
        props += f'    srcs: ["{source}"],\n'
        if shared_libraries:
            props += '    shared_libs: [' + ', '.join(f'"{lib}"' for lib in shared_libraries) + '],\n'
    else:
        kind = 'prebuilt_bin' if area == 'bin' else 'prebuilt_etc'
        props = f'    src: "{source}",\n    filename_from_src: true,\n'
    if path:
        props += f'    relative_install_path: "{path}",\n'
    if partition == 'vendor':
        props += '    vendor: true,\n'
    return module, f'\n{kind} {{\n    name: "{module}",\n{props}}}\n'


def stage(source, destination, expected, temporary):
    if sha(source) != expected:
        raise ValueError(f'Reference input hash mismatch: {source}')
    if destination.is_file() and sha(destination) == expected:
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    copy = temporary / 'next-file'
    shutil.copyfile(source, copy)
    if sha(copy) != expected:
        raise ValueError(f'Reference prebuilt readback failed: {destination}')
    copy.replace(destination)


def write(path, contents, temporary):
    if not path.is_file() or path.read_text() != contents:
        copy = temporary / 'next-text'
        copy.write_text(contents)
        copy.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--include-runtime', action='store_true',
                        help='Include the OEM agents, HAL modules and private legacy libraries')
    parser.add_argument('--output', type=Path, default=DEST)
    args = parser.parse_args()
    dest = args.output.resolve()
    if not dest.is_relative_to(ROOT / 'work'):
        parser.error('Output must be under work/')
    dest.mkdir(parents=True, exist_ok=True)
    with_runtime = args.include_runtime or (dest / 'runtime.mk').is_file()
    blueprint = [BLUEPRINT]
    packages = []
    with tempfile.TemporaryDirectory(dir=dest) as directory:
        temp = Path(directory)
        image, digest = seed()
        stage(image, dest / 'empty-store.img', digest, temp)
        if with_runtime:
            installed = {}
            for path, source, digest in runtime_files():
                if path in installed:
                    if installed[path] != digest or sha(source) != digest:
                        raise ValueError(f'Conflicting TrustedCore prebuilts for {path}')
                    continue
                installed[path] = digest
                stage(source, dest / 'stock' / path, digest, temp)
                name, definition = runtime_blueprint(path)
                packages.append(name)
                blueprint.append(definition)
            blueprint.append(f'''
install_symlink {{
    name: "{CLIENT_LINK_MODULE}",
    installed_location: "{SYSTEM_CLIENT_LINK.removeprefix('SYSTEM/')}",
    symlink_target: "{CLIENT_LINKS[SYSTEM_CLIENT_LINK]}",
}}
''')
            packages.append(CLIENT_LINK_MODULE)
            write(dest / 'runtime.mk', 'PRODUCT_PACKAGES += \\\n    ' +
                  ' \\\n    '.join(packages) + '\n', temp)
        write(dest / 'Android.bp', ''.join(blueprint), temp)
    if packages:
        print(f'Staged {len(installed)} verified TrustedCore runtime files and the authorization link.')
    print('Staged the verified empty TrustedCore store.')


if __name__ == '__main__':
    main()
