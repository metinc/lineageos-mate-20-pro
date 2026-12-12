#!/usr/bin/env python3
"""Build a separate authenticated diagnostic initramfs; never alter kernel inputs."""
from lya_local import NATIVE_SERIAL
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import tempfile

from prepare_ack_recovery_runtime import elf_info
from sync_ack_build import ROOT, WORK

RUNTIME = ROOT / 'device/huawei/lya/ack/runtime'
ANDROID = ROOT / 'work/android'
OUT = ROOT / 'work/out-vanilla'
WORKDIR = WORK / 'usb-userspace'
CLANG = ANDROID / 'prebuilts/clang/host/linux-x86/clang-r596125'
RECOVERY_ID = '23a5fbf9e20078d79d1f3b8c9f637d4b0a5729e8a3ac037973fc244da4b27dfd'
LIBC_SHA = '59251d3a7f4f9c16d071fecee809148143de107c77f393ca6551366ac0fc30e6'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def run(argv, **kwargs):
    kwargs.setdefault('cwd', ROOT)
    result = subprocess.run([str(a) for a in argv], capture_output=True,
                            text=True, timeout=120, **kwargs)
    if result.returncode:
        raise RuntimeError('Command failed: ' + ' '.join(str(a) for a in argv) + '\n' + result.stderr)
    return {'argv': [str(a) for a in argv], 'stdout': result.stdout, 'stderr': result.stderr,
            'returncode': result.returncode}


def compile_runtime(dummy_test=False, *, source_dir=None, output_dir=None):
    """Link to the exact recovery libc and compile two unmodified AOSP classes."""
    source_dir = RUNTIME if source_dir is None else source_dir
    output_dir = WORKDIR if output_dir is None else output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    intermediates = OUT / 'soong/.intermediates/bionic/libc'
    libc = intermediates / 'libc/android_recovery_arm64_armv8-a_shared/libc.so'
    # Link against the installed, exact recovery ELF, not an NDK stub or host libc.
    installed_libc = ROOT / ('artifacts/ack-usb-recovery-runtime-' + RECOVERY_ID[:12]) / 'root/system/lib64/libc.so'
    installed_selinux = installed_libc.with_name('libselinux.so')
    if digest(installed_libc.read_bytes()) != LIBC_SHA:
        raise ValueError('Pinned recovery libc changed')
    compiler = CLANG / 'bin/clang++'
    flags = ['--target=aarch64-linux-android', '-std=gnu++17', '-Os', '-g',
             '-fPIE', '-fvisibility=hidden', '-fno-exceptions', '-fno-rtti',
             '-fno-stack-protector', '-ffunction-sections', '-fdata-sections',
             '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
             '-D__ANDROID_API__=10000', '-D__ANDROID_RECOVERY__',
             f'-DLYA_DIAGNOSTIC_SERIAL="{NATIVE_SERIAL}"',
             '--sysroot=' + str(OUT / 'soong/ndk/sysroot'), '-nostdinc++',
             '-isystem', str(CLANG / 'include/c++/v1'),
             '-isystem', str(OUT / 'soong/ndk/sysroot/usr/include/aarch64-linux-android'),
             '-I' + str(ANDROID / 'bionic/libc'),
             '-I' + str(ANDROID / 'bionic/libc/system_properties/include'),
             '-I' + str(ANDROID / 'bionic/libc/async_safe/include'),
             '-I' + str(ANDROID / 'external/selinux/libselinux/include')]
    crtbegin = intermediates / 'crtbegin_dynamic/android_recovery_arm64_armv8-a/crtbegin_dynamic.o'
    crtend = intermediates / 'crtend_android/android_recovery_arm64_armv8-a/crtend_android.o'
    async_safe = intermediates / 'async_safe/libasync_safe/android_recovery_arm64_armv8-a_static/libasync_safe.a'
    builtins = CLANG / 'lib/clang/22/lib/linux/libclang_rt.builtins-aarch64-android.a'
    commands = []
    aosp = [ANDROID / 'bionic/libc/system_properties' / name for name in ['prop_area.cpp', 'prop_info.cpp']]
    objects = []
    for source in aosp + [source_dir / 'properties.cpp', source_dir / 'init.cpp']:
        target = output_dir / (source.stem + '.o')
        test_flag = ['-DLYA_DUMMY_USB_TEST'] if dummy_test and source.name == 'init.cpp' else []
        commands.append(run([compiler, *flags, *test_flag, '-c', source, '-o', target]))
        objects.append(target)
    link = [compiler, '--target=aarch64-linux-android', '-fuse-ld=lld', '-nostdlib',
            '-pie', '-Wl,--gc-sections,--build-id=none,-z,relro,-z,now',
            '-Wl,--dynamic-linker=/system/bin/linker64']
    binary = output_dir / 'init'
    commands.append(run([*link, crtbegin, *objects, async_safe, installed_selinux, installed_libc,
                         builtins, crtend, '-o', binary]))
    prop_test_obj = output_dir / 'properties-test.o'
    commands.append(run([compiler, *flags, '-DLYA_PROPERTY_TEST', '-c', source_dir / 'properties.cpp', '-o', prop_test_obj]))
    prop_test = output_dir / 'property-test'
    commands.append(run([*link, crtbegin, *objects[:2], prop_test_obj, async_safe, installed_libc, builtins,
                         crtend, '-o', prop_test]))
    if dummy_test:
        client_obj = output_dir / 'test_usbfs.o'
        commands.append(run([compiler, *flags, '-Wno-deprecated-declarations',
            '-I' + str(ANDROID / 'external/boringssl/src/include'),
            '-c', source_dir / 'test_usbfs.cpp', '-o', client_obj]))
        commands.append(run([*link, crtbegin, client_obj, installed_libc.with_name('libcrypto.so'),
            installed_libc, builtins, crtend, '-o', output_dir / 'test_usbfs']))
        socket_obj = output_dir / 'socket-probe.o'
        commands.append(run([compiler, *flags, '-c', source_dir / 'test_socket_filter.cpp', '-o', socket_obj]))
        commands.append(run([*link, crtbegin, socket_obj, installed_libc, builtins, crtend,
                             '-o', output_dir / 'socket-probe']))
    inputs = aosp + [source_dir / n for n in ['properties.cpp', 'init.cpp', 'socket_filter.h',
                                         'test_socket_filter.cpp', 'test_usbfs.cpp']]
    inputs += [ANDROID / 'bionic/libc/system_properties/include/system_properties' / n
               for n in ['prop_area.h', 'prop_info.h', 'contexts_pre_split.h']]
    inputs += [ANDROID / 'bionic/libc/system_properties/system_properties.cpp',
               ANDROID / 'bionic/libc/bionic/system_property_api.cpp',
               crtbegin, crtend, async_safe, installed_libc, installed_selinux, builtins, Path(__file__)]
    return binary, prop_test, commands, {str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in inputs}


def disposable_keys():
    """Fresh lab credentials only; never opens or derives the user's private key."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    directory = WORKDIR / 'dummy-test-keys'
    directory.mkdir(mode=0o700, exist_ok=True)
    for name in ['trusted', 'untrusted']:
        path = directory / (name + '.pem')
        if not path.exists():
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
            path.chmod(0o600)
    key = serialization.load_pem_private_key((directory / 'trusted.pem').read_bytes(), password=None)
    numbers = key.public_key().public_numbers()
    n = numbers.n
    payload = (struct.pack('<II', 64, (-pow(n, -1, 1 << 32)) % (1 << 32)) +
               n.to_bytes(256, 'little') + pow(2, 4096, n).to_bytes(256, 'little') +
               struct.pack('<I', numbers.e))
    public = directory / 'trusted.pub'
    public.write_bytes(base64.b64encode(payload) + b' disposable-qemu-only@lya-test\n')
    return public, directory


def public_key(path):
    # Never discover/read adbkey: only the exact explicitly supplied .pub file.
    if path.suffix != '.pub' or path.is_symlink() or not path.is_file():
        raise ValueError('An explicit regular .pub file is required')
    content = path.read_bytes()
    text = content.decode('ascii').strip()
    if '\n' in text or '\r' in text or not 700 <= len(content) <= 4096:
        raise ValueError('Expected exactly one Android ADB public key')
    payload = base64.b64decode(text.split()[0], validate=True)
    if len(payload) != 524 or struct.unpack_from('<I', payload)[0] != 64:
        raise ValueError('Not an Android RSA-2048 public key')
    exponent = struct.unpack_from('<I', payload, 520)[0]
    modulus = int.from_bytes(payload[8:264], 'little')
    if exponent != 65537 or modulus.bit_length() != 2048 or not modulus & 1:
        raise ValueError('Unexpected Android RSA public-key parameters')
    n0inv = struct.unpack_from('<I', payload, 4)[0]
    rr = int.from_bytes(payload[264:520], 'little')
    if n0inv != (-pow(modulus, -1, 1 << 32)) % (1 << 32) or rr != pow(2, 4096, modulus):
        raise ValueError('Invalid Android RSA Montgomery parameters')
    return content, {'source': str(path.resolve()), 'sha256': digest(content),
                     'android_rsa_payload_sha256': digest(payload), 'private_key_read': False}


def archive(entries):
    data = bytearray()
    for ino, (name, mode, content, major, minor) in enumerate(entries + [('TRAILER!!!', 0, b'', 0, 0)], 1):
        encoded = name.encode() + b'\0'
        fields = [ino, mode, 0, 0, 2 if stat.S_ISDIR(mode) else 1,
                  0, len(content), 0, 0, major, minor, len(encoded), 0]
        data += b'070701' + ''.join(f'{v:08x}' for v in fields).encode() + encoded
        data += bytes(-len(data) % 4)
        data += content
        data += bytes(-len(data) % 4)
    data += bytes(-len(data) % 512)
    return bytes(data)


def smoke(root, property_test):
    # QEMU's pathname prefix uses the staged /dev/__properties__ once it exists.
    # User namespace makes its real owner UID/GID 0 without host root or chown.
    emulator = shutil.which('qemu-aarch64')
    if not emulator:
        raise ValueError('qemu-aarch64 required')
    with tempfile.TemporaryDirectory(prefix='property-smoke-', dir=WORKDIR) as temp:
        testroot = Path(temp) / 'root'
        shutil.copytree(root, testroot)
        (testroot / 'dev').mkdir(exist_ok=True)
        property_path = testroot / 'dev/__properties__'
        prefix = ['unshare', '-Ur', emulator, '-L', testroot, '-E', 'LD_LIBRARY_PATH=/system/lib64']
        create = run([*prefix, property_test, '--create', property_path])
        verify = run([*prefix, property_test, '--verify'])
        if 'LYA_PROPERTIES_ACTUAL_RECOVERY_LIBC_OK' not in verify['stdout']:
            raise ValueError('Actual libc did not verify properties')
        # A non-root file owner must be rejected by the real property reader.
        reject = subprocess.run([emulator, '-L', str(testroot), '-E', 'LD_LIBRARY_PATH=/system/lib64',
                                 str(property_test), '--verify'], capture_output=True, text=True, timeout=30)
        if reject.returncode != 1:
            raise ValueError('Non-root property ownership was not rejected')
        property_path.chmod(0o666)
        writable_reject = subprocess.run([str(x) for x in [*prefix, property_test, '--verify']],
                                         capture_output=True, text=True, timeout=30)
        if writable_reject.returncode != 1:
            raise ValueError('Writable property-area permissions were not rejected')
        property_path.chmod(0o444)
        native_test = WORKDIR / 'test_socket_filter'
        compile_filter = run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O2',
                              RUNTIME / 'test_socket_filter.cpp', '-o', native_test])
        filter_result = run([native_test])
        if 'LYA_SOCKET_FILTER_UNIX_ONLY_OK checks=24' not in filter_result['stdout']:
            raise ValueError('Native inherited socket-filter test failed')
        return {'create': create, 'actual_recovery_libc_verify': verify,
                'wrong_owner_rejected': True, 'wrong_owner_exit_code': reject.returncode,
                'group_world_writable_area_rejected': True,
                'property_area_bytes': property_path.stat().st_size,
                'property_area_sha256': digest(property_path.read_bytes()),
                'native_socket_filter_compile': compile_filter,
                'native_socket_filter_test': filter_result,
                'unmodified_recovery_adbd_version': run([*prefix, testroot / 'system/bin/adbd', '--version'])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public-key', type=Path)
    parser.add_argument('--udc', default='ff100000.dwc3')
    parser.add_argument('--dummy-test', action='store_true',
                        help='Separate QEMU-only CPIO with disposable credentials and USBFS test client')
    parser.add_argument('--verified-dummy-report', type=Path,
                        help='Bind a successful complete QEMU USB/auth/shell test to this production build')
    args = parser.parse_args()
    if args.dummy_test:
        if args.public_key or args.udc not in ['ff100000.dwc3', 'dummy_udc.0']:
            parser.error('--dummy-test uses only generated disposable keys and dummy_udc.0')
        args.udc = 'dummy_udc.0'
        args.public_key, test_keys = disposable_keys()
    elif not args.public_key:
        parser.error('--public-key is required outside the isolated dummy test')
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,100}', args.udc) or args.udc in ['.', '..']:
        parser.error('Invalid exact UDC name')
    key, key_info = public_key(args.public_key)
    previous = json.loads((ROOT / 'reports/kernel-ack-usb-recovery-runtime.json').read_text())
    if (previous['identity_sha256'] != RECOVERY_ID or previous['file_count'] != 19 or
            digest(json.dumps(previous['files'], sort_keys=True).encode()) != RECOVERY_ID):
        raise ValueError('Pinned recovery closure changed')
    runtime = ROOT / previous['runtime_root']
    binary, property_test, commands, inputs = compile_runtime(args.dummy_test)
    evidence = None
    if args.verified_dummy_report:
        if args.dummy_test:
            parser.error('--verified-dummy-report applies to production archives only')
        passed = json.loads(args.verified_dummy_report.read_text())
        if passed['status'] != 'passed' or not passed['test_credentials_only'] or passed['physical_device_used']:
            raise ValueError('Expected successful isolated dummy USB proof')
        test_cpio = Path(passed['argv'][passed['argv'].index('-initrd') + 1])
        if not test_cpio.is_absolute():
            test_cpio = ROOT / test_cpio
        test_manifest_path = test_cpio.with_name('manifest.json')
        test_manifest = json.loads(test_manifest_path.read_text())
        log = Path(passed['log'])
        if not log.is_absolute():
            log = ROOT / log
        if (digest(test_cpio.read_bytes()) != passed['cpio_sha256'] or
                digest(test_manifest_path.read_bytes()) != passed['manifest_sha256'] or
                digest(log.read_bytes()) != passed['log_sha256'] or
                not test_manifest['dummy_test_only'] or test_manifest['physical_device_allowed'] or
                test_manifest['recovery_runtime_identity'] != RECOVERY_ID):
            raise ValueError('Dummy evidence identity mismatch')
        for source, value in inputs.items():
            # Packaging/report bookkeeping may evolve; compiled source and library inputs may not.
            if source == str(Path(__file__).relative_to(ROOT)):
                continue
            if test_manifest['source_hashes'].get(source) != value:
                raise ValueError('Compiled source/library differs from passed dummy test: ' + source)
        evidence = {'report': str(args.verified_dummy_report), 'sha256': digest(args.verified_dummy_report.read_bytes()),
                    'kernel_sha256': passed['kernel_sha256'], 'test_cpio_sha256': passed['cpio_sha256'],
                    'log': str(log.relative_to(ROOT)), 'log_sha256': passed['log_sha256'],
                    'scope': 'Shared production code with only test-client launcher enabled; dummy USB, not phone hardware.'}
    info = elf_info(binary)
    if info['interpreter'] != '/system/bin/linker64' or set(info['needed']) != {'libc.so', 'libselinux.so'}:
        raise ValueError('Unexpected bootstrap dependency closure: ' + repr(info))
    files = {}
    for name, record in previous['files'].items():
        payload = (runtime / name).read_bytes()
        if digest(payload) != record['sha256']:
            raise ValueError('Recovery file changed: ' + name)
        files[name] = (stat.S_IFREG | 0o755, payload, 0, 0)
    files.update({
        'init': (stat.S_IFREG | 0o755, binary.read_bytes(), 0, 0),
        'adb_keys': (stat.S_IFREG | 0o444, key, 0, 0),
        'etc/lya-udc': (stat.S_IFREG | 0o444, (args.udc + '\n').encode(), 0, 0),
        'linkerconfig/ld.config.txt': (stat.S_IFREG | 0o444,
            b'dir.default = /system/bin\n[default]\nnamespace.default.isolated = false\nnamespace.default.search.paths = /system/lib64\n', 0, 0),
        'dev/console': (stat.S_IFCHR | 0o600, b'', 5, 1),
        'dev/kmsg': (stat.S_IFCHR | 0o600, b'', 1, 11),
    })
    if args.dummy_test:
        files.update({
            'test/trusted.pem': (stat.S_IFREG | 0o400, (test_keys / 'trusted.pem').read_bytes(), 0, 0),
            'test/untrusted.pem': (stat.S_IFREG | 0o400, (test_keys / 'untrusted.pem').read_bytes(), 0, 0),
            'system/bin/lya-usb-test': (stat.S_IFREG | 0o755, (WORKDIR / 'test_usbfs').read_bytes(), 0, 0),
            'system/bin/lya-property-test': (stat.S_IFREG | 0o755, property_test.read_bytes(), 0, 0),
            'system/bin/lya-socket-probe': (stat.S_IFREG | 0o755, (WORKDIR / 'socket-probe').read_bytes(), 0, 0),
        })
    # Recovery shell convenience tools resolve to the already verified Toybox.
    for applet in ['cat', 'ls', 'id', 'uname', 'dmesg', 'mount', 'ps', 'grep', 'sleep',
                   'readlink', 'sha256sum', 'hexdump', 'find', 'stat', 'getprop', 'env', 'printf']:
        files['system/bin/' + applet] = (stat.S_IFLNK | 0o777, b'toybox', 0, 0)
    dirs = {'dev', 'proc', 'sys', 'tmp', 'etc', 'linkerconfig', 'data', 'data/local', 'data/local/tmp'}
    for name in files:
        parent = Path(name).parent
        while str(parent) != '.':
            dirs.add(str(parent))
            parent = parent.parent
    entries = [(name, stat.S_IFDIR | (0o1777 if name in ['tmp', 'data/local/tmp'] else 0o755), b'', 0, 0)
               for name in sorted(dirs, key=lambda p: (p.count('/'), p))]
    entries += [(name, *files[name]) for name in sorted(files)]
    cpio = archive(entries)
    artifact = ROOT / 'artifacts' / (('ack-usb-dummy-test-' if args.dummy_test else 'ack-usb-initramfs-') + digest(cpio)[:12])
    stage = artifact / 'root'
    stage.mkdir(parents=True, exist_ok=True)
    for name, mode, payload, _, _ in entries:
        path = stage / name
        if stat.S_ISDIR(mode):
            path.mkdir(parents=True, exist_ok=True)
        elif stat.S_ISREG(mode):
            if path.exists() or path.is_symlink():
                if (path.is_symlink() or not path.is_file() or path.read_bytes() != payload or
                        stat.S_IMODE(path.stat().st_mode) != stat.S_IMODE(mode)):
                    raise ValueError('Refusing changed artifact file: ' + str(path))
            else:
                path.write_bytes(payload)
                path.chmod(stat.S_IMODE(mode))
        elif stat.S_ISLNK(mode):
            if path.is_symlink():
                if os.readlink(path) != payload.decode():
                    raise ValueError('Artifact symlink changed')
            else:
                path.symlink_to(payload.decode())
        # Device nodes are represented in cpio only, never created on the host.
    checks = smoke(stage, property_test)
    archive_path = artifact / 'lya-usb-initramfs.cpio'
    archive_path.write_bytes(cpio)
    report = {'status': ('built_qemu_usb_auth_shell_verified_phone_not_tested' if evidence else
                         'built_actual_libc_property_smoke_passed_not_usb_tested'),
              'artifact': str(artifact.relative_to(ROOT)), 'cpio': str(archive_path.relative_to(ROOT)),
              'cpio_sha256': digest(cpio), 'cpio_bytes': len(cpio), 'init_elf': info,
              'init_sha256': digest(binary.read_bytes()), 'source_hashes': inputs,
              'recovery_runtime_identity': RECOVERY_ID, 'public_key': key_info,
              'dummy_test_only': args.dummy_test,
              'contains_disposable_test_private_keys': args.dummy_test,
              'physical_device_allowed': not args.dummy_test,
              'ready_for_kernel_integration': bool(evidence) and not args.dummy_test,
              'associated_qemu_usb_evidence': evidence,
              'exact_udc': args.udc, 'usb_identity': {'vid': '18d1', 'pid': '4ee7',
                  'serial': NATIVE_SERIAL, 'purpose': 'temporary diagnostic ADB'},
              'entries': {n: {'mode': oct(m), 'bytes': len(p), 'sha256': digest(p),
                              'uid': 0, 'gid': 0, 'rdev_major': ma, 'rdev_minor': mi}
                          for n, m, p, ma, mi in entries},
              'compile_commands': commands, 'checks': checks,
              'required_kernel_y': ['CONFIG_BINFMT_ELF', 'CONFIG_BLK_DEV_INITRD', 'CONFIG_DEVTMPFS',
                  'CONFIG_TMPFS', 'CONFIG_PROC_FS', 'CONFIG_SYSFS', 'CONFIG_AIO', 'CONFIG_TTY',
                  'CONFIG_UNIX98_PTYS', 'CONFIG_NET', 'CONFIG_UNIX', 'CONFIG_INET', 'CONFIG_SECCOMP',
                  'CONFIG_SECCOMP_FILTER', 'CONFIG_CONFIGFS_FS', 'CONFIG_USB_GADGET',
                  'CONFIG_USB_CONFIGFS', 'CONFIG_USB_CONFIGFS_F_FS', 'CONFIG_SECURITY',
                  'CONFIG_SECURITYFS', 'CONFIG_SECURITY_SELINUX', 'CONFIG_AUDIT'],
              'required_kernel_n': ['CONFIG_IPV6', 'CONFIG_VSOCKETS'],
              'inet_reason': 'Pinned ACK SELinux depends on INET; inherited seccomp denies every non-UNIX socket family.',
              'kernel_inputs_changed': False, 'device_contacted': False,
              'authentication_disabled': False, 'tcp_fallback_allowed': False,
              'limits': ['No physical Mate 20 Pro USB enumeration or authenticated shell has yet been tested.',
                         'QEMU-user verifies the real Bionic compatibility reader, not a booted PID1.',
                         'No property service or Android framework. Properties are fixed at boot.',
                         'Root is intentional after host RSA authentication; this is not Android security parity.',
                         'Kernel transport/configuration and Huawei container size need separate validation.']}
    (artifact / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    (WORKDIR / ('dummy-preparation.json' if args.dummy_test else 'preparation.json')).write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_USB_INITRAMFS_BUILT', archive_path, len(cpio), digest(cpio))


if __name__ == '__main__':
    main()
