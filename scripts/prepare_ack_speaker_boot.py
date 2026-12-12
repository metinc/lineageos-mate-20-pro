#!/usr/bin/env python3
"""Build the diagnostic speaker APEX and derive a checked vendor/handoff set."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

from check_image import Ext4, debug_quote
from prepare_ack_mtp_system import replace
from prepare_ack_persistent_data import read_archive, sha
from prepare_ack_radio_vendor import PRIVATE_LIBS, logged, read_label
import prepare_ack_usb_initramfs as runtime

ROOT = Path(__file__).resolve().parents[1]
ANDROID = ROOT / 'work/android'
OUT = Path('out/gapps')
HOST = ANDROID / OUT / 'host/linux-x86'
NINJA_FILE = 'combined-lineage_lya_ack_mali_gapps.ninja'
BROKER_CRT = Path('soong/.intermediates/bionic/libc/crtbegin_dynamic/'
                  'android_vendor_arm64_armv8-a_apex10000/crtbegin_dynamic.o')
AUDIO = ROOT / 'device/huawei/lya_ack/audio'
PATCHES = tuple(AUDIO.parent / 'patches' / name for name in (
    '0006-audio-lya-speaker.patch', '0007-audio-lya-microphone.patch',
    '0008-silence-lya-telephony-stub-input.patch', '0009-audio-lya-voice-mode.patch',
    '0032-use-confined-lya-audio-broker.patch'))
APEX_NAME = 'com.android.hardware.audio.apex'
APEX_PATH = '/apex/' + APEX_NAME
BASE_APEX = '02b4299923f9a8af7ccfabc0bdb5c5a3b457a2d230cb4c82dfc6cd7855532ae0'
HAL = 'android.hardware.audio.service-aidl.example'
BROKER = 'lya-speaker-broker'
RC = 'lya-speaker.rc'
CACHE_VERSION = 'v1'
VENDOR_EXTENSION_RESERVE = 128 * 1024**2
BALONG_CALL_LIST_INPUTS = {
    'libbalong-ril.so': '50a8646deafbd52808cef47546a12edfc369d09b38d6a2e3ebbf6dddaedb006f',
    'libbalong-ril-1.so': '10bb5fc17ba8dcac54957c7370a9cc8c38e8a6ef594e4f0075d82a936281aa90',
    'libbalong-ril-2.so': 'f83d2084b38678a2b2cfef0ad8ce7d15131fa08d476d7d2e3072e4ad00609363',
}


def run(argv, **kwargs):
    return subprocess.run(argv, cwd=ANDROID, check=True, **kwargs)


def find_build_output():
    for build in (OUT, Path('out/lya-signed-user')):
        if all((ANDROID / build / path).is_file()
               for path in (NINJA_FILE, BROKER_CRT, 'host/linux-x86/bin/apexer')):
            return build
    raise ValueError('The speaker profile needs a built LYA GApps tree in '
                     'work/android/out/gapps or work/android/out/lya-signed-user.')


def build_hal(out, build):
    checkout = ANDROID / 'hardware/interfaces'
    apply = ['git', '-C', checkout, 'apply']
    # The capture patch extends the speaker hunks. Once capture is present,
    # the speaker patch can no longer be reversed in isolation.
    for patch in reversed(PATCHES):
        if subprocess.run([*apply, '--reverse', '--check', patch],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
            remaining = PATCHES[PATCHES.index(patch) + 1:]
            break
    else:
        remaining = PATCHES
    for patch in remaining:
        run([*apply, patch])

    top = build / 'soong/.intermediates/hardware/interfaces/audio/aidl/default'
    static = top / 'libaudioserviceexampleimpl/android_vendor_arm64_armv8-a_static_apex10000'
    src_obj = static / 'obj/hardware/interfaces/audio/aidl/default'
    lib = static / 'libaudioserviceexampleimpl.a'
    target = top / HAL / 'android_vendor_arm64_armv8-a_apex10000/unstripped' / HAL
    objects = [src_obj / name for name in ('primary/StreamPrimary.o', 'ModulePrimary.o', 'Module.o')]
    commands = run([
        'prebuilts/build-tools/linux-x86/bin/ninja', '-f',
        build / NINJA_FILE, '-t', 'commands', '-s',
        *objects, lib, target,
    ], stdout=subprocess.PIPE, text=True).stdout.splitlines()
    if len(commands) != len(objects) + 2:
        raise ValueError('Unexpected audio compile, archive or link recipe')
    rewritten = {str(obj): str(out / obj.name) for obj in objects}

    def compile_object(command, obj):
        argv = shlex.split(command)
        env = os.environ.copy()
        if argv[0] != 'PWD=/proc/self/cwd':
            raise ValueError('Unexpected audio compile environment')
        env['PWD'] = '/proc/self/cwd'
        run([arg.replace(str(obj), rewritten[str(obj)]) for arg in argv[1:]], env=env)

    with ThreadPoolExecutor(max_workers=24) as tasks:
        jobs = [tasks.submit(compile_object, cmd, obj) for cmd, obj in zip(commands, objects)]
        for job in jobs:
            job.result()

    archive = out / lib.name
    archive_rsp = archive.with_suffix('.a.rsp')
    args = (ANDROID / (str(lib) + '.rsp')).read_text()
    for before, after in rewritten.items():
        args = replace(args, before, after)
    archive_rsp.write_text(args)
    _, sep, recipe = commands[-2].partition(' && ')
    if not sep:
        raise ValueError('Unexpected audio archive recipe')
    run([str(archive) if arg == str(lib) else '@' + str(archive_rsp)
         if arg == '@' + str(lib) + '.rsp' else arg for arg in shlex.split(recipe)])

    link_rsp = out / 'audio-link.rsp'
    link_rsp.write_text(replace((ANDROID / (str(target) + '.rsp')).read_text(),
                                str(lib), str(archive)))
    unstripped = out / (HAL + '.unstripped')
    argv = [str(unstripped) if arg == str(target) else '@' + str(link_rsp)
            if arg == '@' + str(target) + '.rsp' else arg for arg in shlex.split(commands[-1])]
    run(argv)
    binary = out / HAL
    run([Path(argv[0]).with_name('llvm-strip'), '--strip-all', '-o', binary, unstripped])
    return binary


def build_broker(out, build):
    clang = ANDROID / 'prebuilts/clang/host/linux-x86/clang-r596125/bin/clang'
    lib = build / 'soong/.intermediates/bionic/libc'
    includes = ['include', 'kernel/uapi/asm-arm64', 'kernel/uapi',
                'kernel/android/scsi', 'kernel/android/uapi']
    obj = out / 'broker.o'
    flags = [clang, '-target', 'aarch64-linux-android37']
    run([*flags, '-O2', '-Wall', '-Wextra', '-Werror', '-fPIE', '-nostdlibinc',
         *[arg for sub in includes for arg in ('-isystem', 'bionic/libc/' + sub)],
         '-Isystem/core/libcutils/include', '-Isystem/core/libsystem/include',
         '-c', AUDIO / (BROKER + '.c'), '-o', obj])
    binary = out / BROKER
    crt = 'android_vendor_arm64_armv8-a_apex10000'
    shared = 'android_vendor_arm64_armv8-a_shared'
    cutils = build / 'soong/.intermediates/system/core/libcutils/libcutils'
    run([*flags, '-fuse-ld=lld', '-pie', '-nostdlib',
         '-Wl,-dynamic-linker,/system/bin/linker64', '-Wl,-z,max-page-size=4096',
         build / BROKER_CRT, obj,
         cutils / shared / 'libcutils.so', lib / f'libc/{shared}/libc.so',
         lib / f'crtend_android/{crt}/crtend_android.o', '-o', binary])
    return binary


def build_apex(out, original, hal, build):
    host = ANDROID / build / 'host/linux-x86'
    tool = host / 'bin'
    assets = ANDROID / build / ('soong/.intermediates/hardware/interfaces/audio/aidl/default/apex/'
                              'com.android.hardware.audio/com.android.hardware.audio/'
                              'android_common_cfi_com.android.hardware.audio')
    key = ANDROID / 'hardware/interfaces/apexkey/com.android.hardware'
    tree = out / 'apex'
    extract = [tool / 'deapexer', '--debugfs_path', tool / 'debugfs_static',
               '--fsckerofs_path', tool / 'fsck.erofs']
    logged([*extract, 'extract', original, tree], out / 'deapexer.log')
    service = tree / 'bin/hw' / HAL
    shutil.copyfile(hal, service)
    manifest = out / 'apex_manifest.pb'
    (tree / manifest.name).rename(manifest)
    unsigned = out / (APEX_NAME + '.unsigned')
    env = os.environ | {'APEXER_TOOL_PATH': f'{tool}:{ANDROID}/prebuilts/sdk/tools/linux/bin'}
    run([tool / 'apexer', '--manifest', manifest, '--file_contexts', assets / 'file_contexts',
         '--canned_fs_config', assets / 'canned_fs_config', '--include_build_info',
         '--payload_type', 'image', '--key', key.with_suffix('.hardware.pem'),
         '--pubkey', key.with_suffix('.hardware.avbpubkey'), '--target_sdk_version', '37',
         '--min_sdk_version', '37', '--assets_dir', assets / 'NOTICE', '--payload_fs_type', 'ext4',
         tree, unsigned], env=env)
    signed = out / APEX_NAME
    java = ANDROID / 'prebuilts/jdk/jdk21/linux-x86/bin/java'
    run([java, f'-Djava.library.path={host}/lib64', '-jar', host / 'framework/signapk.jar',
         '--disable-v1', '-a', '4096', '--align-file-size', key.with_suffix('.hardware.x509.pem'),
         key.with_suffix('.hardware.pk8'), unsigned, signed])
    import zipfile
    with zipfile.ZipFile(signed) as archive, zipfile.ZipFile(original) as previous:
        for name in ('apex_manifest.pb', 'apex_pubkey'):
            if archive.read(name) != previous.read(name):
                raise ValueError(f'APEX repack changed {name}')
        payload = out / 'verified-payload.img'
        payload.write_bytes(archive.read('apex_payload.img'))
    logged([tool / 'avbtool', 'verify_image', '--image', payload,
            '--key', key.with_suffix('.hardware.pem')], out / 'avb-verify.log')
    fs = Ext4(payload, out)
    label = read_label(fs, '/bin/hw/' + HAL, out / 'hal-label')
    if (sha(fs.dump('/bin/hw/' + HAL, out / 'readback-hal')) != sha(hal) or
            label != b'u:object_r:hal_audio_default_exec:s0\0'):
        raise ValueError('Signed APEX service content or label differs')
    return signed


def digest_key(inputs):
    return hashlib.sha256(''.join(inputs).encode()).hexdigest()[:20]


def get_bundle(base_vendor, cache):
    fingerprint = digest_key([*(sha(patch) for patch in PATCHES),
                              sha(AUDIO / (BROKER + '.c')), sha(AUDIO / RC),
                              sha(Path(__file__)), BASE_APEX])
    bundle = cache / ('bundle-' + fingerprint)
    if not bundle.is_dir():
        build = find_build_output()
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            out = Path(tmp) / bundle.name
            out.mkdir()
            original = Ext4(base_vendor, out).dump(APEX_PATH, out / 'original.apex')
            if sha(original) != BASE_APEX:
                raise ValueError('The selected vendor has a different audio APEX')
            with ThreadPoolExecutor(max_workers=24) as tasks:
                hal = tasks.submit(build_hal, out, build)
                broker = tasks.submit(build_broker, out, build)
                apex = build_apex(out, original, hal.result(), build)
                broker = broker.result()
            (out / 'hashes.json').write_text(json.dumps({f.name: sha(f) for f in (apex, broker)}) + '\n')
            out.rename(bundle)
    expected = set((APEX_NAME, BROKER))
    hashes = json.loads((bundle / 'hashes.json').read_text())
    if set(hashes) != expected or any(sha(bundle / name) != value for name, value in hashes.items()):
        raise ValueError('Cached speaker bundle has changed')
    return bundle, hashes


def patch_modem_managed_calls(name, original):
    if hashlib.sha256(original).hexdigest() != BALONG_CALL_LIST_INPUTS[name]:
        raise ValueError(f'Unexpected Balong call parser in {name}')
    # Both call-list paths invoke the same CLCC parser and bail out on error.
    # On success it stores 1 for CS or 2 for IMS (CINC followed by STR).
    parser = bytes.fromhex('0807981a683a00b9')
    if original[0x61eb0:0x61eb8] != parser:
        raise ValueError(f'Unexpected CLCC domain encoding in {name}')
    patched = bytearray(original)
    for offset, expected in ((0x61850, '81050054'), (0x6e3cc, '61060054')):
        if patched[offset:offset + 4] != bytes.fromhex(expected):
            raise ValueError(f'Unexpected call list filter in {name} at {offset:#x}')
        # Keep both modem-managed domains on the standard radio interface.
        patched[offset:offset + 4] = bytes.fromhex('1f2003d5')  # nop
    return bytes(patched)


def prepare_vendor(out, base, image, bundle, *, radio_vendor=False):
    original = Ext4(base, out)
    props = out / 'build.prop'
    old_props = original.read('/build.prop')
    properties = {'media.c2.hal.selection': 'aidl', 'audio.offload.disable': 'true'}
    if radio_vendor:
        properties['persist.radio.multisim.config'] = 'dsds'
    if any(re.search(rb'^\s*' + re.escape(key.encode()) + rb'\s*=', old_props, re.M)
           for key in properties):
        raise ValueError('Existing vendor properties conflict with the diagnostic profile')
    props.write_bytes(old_props.rstrip() + b'\n\n# LYA diagnostic framework properties\n' +
                      ''.join(f'{name}={value}\n' for name, value in properties.items()).encode())
    if sha(original.dump(APEX_PATH, out / 'parent.apex')) != BASE_APEX:
        raise ValueError('Parent APEX hash mismatch')
    files = {
        APEX_PATH: (bundle / APEX_NAME, 0o644, None),
        '/build.prop': (props, 0o644, None),
        '/bin/' + BROKER: (bundle / BROKER, 0o755, b'u:object_r:vendor_file:s0\0'),
        '/etc/init/' + RC: (AUDIO / RC, 0o644, b'u:object_r:vendor_configs_file:s0\0'),
    }
    if radio_vendor:
        for name in BALONG_CALL_LIST_INPUTS:
            path = f'{PRIVATE_LIBS}/{name}'
            patched = out / name
            patched.write_bytes(patch_modem_managed_calls(name, original.read(path)))
            files[path] = (patched, original.stat(path)['mode'], None)
    verifier = ANDROID / find_build_output() / 'host/linux-x86/bin/host_init_verifier'
    logged([verifier, AUDIO / RC], out / 'init-verifier.log')
    replaced = {}
    checks = {}
    edits = []
    labels = {}
    for index, (path, (source, mode, label)) in enumerate(files.items()):
        exists = original.stat(path)
        if label is None:
            if not exists:
                raise ValueError(f'Parent vendor is missing {path}')
            label = read_label(original, path, out / f'original-label-{index}')
            before = sha(original.dump(path, out / f'original-{index}'))
            digest = sha(source)
            replaced[before] = digest
            edits.append(f'rm {path}')
        elif exists:
            raise ValueError(f'Will not overwrite vendor entry {path}')
        else:
            checks['/mnt/lya-a17-vendor' + path] = sha(source)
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
    # This image runs from a loop device, so it can be smaller than the
    # original vendor partition. Leave room for the camera/torch derivatives.
    parent_size = base.stat().st_size
    logged(['resize2fs', '-M', image], out / 'vendor-compact.log')
    target_size_kib = min(parent_size, image.stat().st_size + VENDOR_EXTENSION_RESERVE) // 1024
    if target_size_kib * 1024 > image.stat().st_size:
        logged(['resize2fs', image, f'{target_size_kib}K'], out / 'vendor-reserve.log')
    logged(['e2fsck', '-fn', image], out / 'e2fsck.log')
    updated = Ext4(image, out)
    for index, (path, (source, mode, _)) in enumerate(files.items()):
        readback = updated.dump(path, out / f'readback-{index}')
        if (updated.stat(path)['mode'] != mode or sha(readback) != sha(source) or
                read_label(updated, path, out / f'readback-label-{index}') != labels[path]):
            raise ValueError(f'Updated vendor readback failed at {path}')
    return checks, replaced


def prepare_handoff(out, vendor, image, handoff, mounts, checks, replaced, *,
                    system=None, gpu_header=None):
    rt = out / 'runtime'
    shutil.copytree(handoff.parent / 'runtime', rt)
    if gpu_header:
        staged_guard = rt / 'gpu-diagnostic-arm.h'
        enabled = '#define LYA_GPU_ANDROID_HANDOFF 1\n'
        if not staged_guard.read_text().startswith(enabled):
            raise ValueError('Parent runtime is missing the guarded GPU handoff')
        staged_guard.write_text(enabled + '#define LYA_KBASE_ANDROID_HANDOFF 1\n' + gpu_header.read_text())
    header = rt / 'android-handoff.h'
    text = replace(header.read_text(), vendor.name, image.name, count=2)
    script = replace(mounts.read_text(), vendor.name, image.name)
    if system:
        before, after = system
        if before.stat().st_size != after.stat().st_size:
            raise ValueError('Modified system image must retain its size')
        text = replace(text, before.name, after.name, count=4)
        script = replace(script, before.name, after.name)
    old_size, new_size = vendor.stat().st_size, image.stat().st_size
    # loop1/size is in 512-byte sectors, while the shell checks byte counts.
    # Both guards must agree before PID 1 can detach the backing mount.
    if old_size % 512 or new_size % 512:
        raise ValueError('Vendor image size is not sector aligned')
    text = replace(text, f'handoff_read_equals("/sys/class/block/loop1/size", "{old_size // 512}")',
                   f'handoff_read_equals("/sys/class/block/loop1/size", "{new_size // 512}")')
    for command in ('tb stat -c %s "$file"', 'tb blockdev --getsize64 /dev/loop1'):
        script = replace(script, f'[ "$({command})" = {old_size} ]',
                         f'[ "$({command})" = {new_size} ]')
    for before, after in replaced.items():
        text = replace(text, before, after)
        script = replace(script, before, after)
    anchor = 'static bool handoff_graphics_images() {\n    const struct { const char *path, *sha; } checks[] = {\n'
    header.write_text(replace(text, anchor, anchor + ''.join(
        f'        {{"{path}", "{digest}"}},\n' for path, digest in checks.items())))
    anchor = 'file="$stage/unencrypted/lya-ack/userdata.img"'
    updated_mounts = out / 'mounts.sh'
    updated_mounts.write_text(replace(script, anchor, ''.join(
        f'[ "$(tb sha256sum {path})" = "{digest}  {path}" ]\n'
        for path, digest in checks.items()) + anchor))

    binary, _, _, _ = runtime.compile_runtime(source_dir=rt, output_dir=out / 'runtime-build')
    entries = read_archive(handoff.read_bytes())
    name = 'sbin/lya-usb-init'
    mode, previous, major, minor = entries[name]
    if previous != (handoff.parent / 'runtime-build/init').read_bytes():
        raise ValueError('Parent handoff runtime is not matched to its CPIO')
    entries[name] = mode, binary.read_bytes(), major, minor
    cpio = out / 'speaker-handoff.cpio'
    cpio.write_bytes(runtime.archive([(path, *entry) for path, entry in entries.items()]))
    if read_archive(cpio.read_bytes()) != entries:
        raise ValueError('Speaker CPIO readback mismatch')
    return cpio, updated_mounts


def prepare(vendor, handoff, mounts, cache):
    if not cache.resolve().is_relative_to(ROOT / 'work'):
        raise ValueError('Speaker cache must be under work/')
    cache.mkdir(exist_ok=True)
    bundle, hashes = get_bundle(vendor, cache)
    inputs = {name: sha(path) for name, path in
              (('vendor', vendor), ('handoff', handoff), ('mounts', mounts))}
    modem_manifest = None
    radio_vendor = False
    if handoff.name == 'modem-nv-handoff.cpio':
        modem_manifest = handoff.with_name('manifest.json')
        inputs['modem_manifest'] = sha(modem_manifest)
        radio_vendor = 'radio_vendor_manifest_sha256' in json.loads(modem_manifest.read_text())
    key = digest_key([*inputs.values(), *hashes.values(), sha(AUDIO / RC), sha(Path(__file__))])
    result = cache / ('speaker-' + key)
    # The legacy loop ioctl has a 64-byte backing-path buffer including NUL.
    files = [f'v-aud-{key[:12]}.img', 'speaker-handoff.cpio', 'mounts.sh']
    if len('/mnt/lya-a17-stage/unencrypted/lya-ack/' + files[0]) >= 64:
        raise ValueError('Speaker vendor path does not fit the loop driver')
    if not result.exists():
        if shutil.disk_usage(cache).free < 2 * vendor.stat().st_size:
            raise ValueError('Insufficient space to derive the speaker vendor image')
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            out = Path(tmp) / result.name
            out.mkdir()
            image = out / files[0]
            checks, replaced = prepare_vendor(out, vendor, image, bundle, radio_vendor=radio_vendor)
            cpio, script = prepare_handoff(out, vendor, image, handoff, mounts, checks, replaced)
            if modem_manifest:
                shutil.copyfile(modem_manifest, out / 'modem-parent.json')
            (out / 'manifest.json').write_text(json.dumps({
                'inputs': inputs, 'files': {p.name: sha(p) for p in (image, cpio, script)},
                'apex_sha256': hashes[APEX_NAME], 'broker_sha256': hashes[BROKER],
            }, indent=2) + '\n')
            out.rename(result)
    report = json.loads((result / 'manifest.json').read_text())
    if (report['inputs'] != inputs or set(report['files']) != set(files) or
            any(sha(result / name) != digest for name, digest in report['files'].items())):
        raise ValueError('Speaker vendor/handoff cache readback mismatch')
    if modem_manifest and sha(result / 'modem-parent.json') != inputs['modem_manifest']:
        raise ValueError('Speaker modem parent manifest mismatch')
    return tuple(result / name for name in files), report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('vendor', 'handoff', 'mounts'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    files, _ = prepare(args.vendor.resolve(), args.handoff.resolve(), args.mounts.resolve(),
                       ROOT / ('work/ack-speaker-boot-' + CACHE_VERSION))
    print(files[0].parent / 'manifest.json')


if __name__ == '__main__':
    main()
