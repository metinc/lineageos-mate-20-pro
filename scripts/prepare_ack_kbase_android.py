"""Prepare the matched Android vendor and handoff for the guarded Mali renderer."""
import json
from pathlib import Path
import shutil
import tempfile

from build_ack_kbase_egl_probe import (EMUI, GAPPS, GLES_SHA256, GPU, SYSROOT, WORK,
                                       build_adapter, cxx_flags)
from check_image import Ext4
from prepare_ack_speaker_boot import ROOT, digest_key, prepare_handoff, sha
from prepare_ack_torch_boot import prepare_vendor
from prepare_lya_stock import PREPARED

HANDOFF = 'kbase-android-handoff.cpio'
GPU_HEADER = GPU.parent / 'android-init/gpu-diagnostic-arm.h'
FOREGROUND_FILES = {
    '/etc/task_profiles.json': ('lya-foreground-task-profiles.json', 0o644, 'vendor_configs_file'),
    '/etc/init/lya-foreground-scheduling.rc': ('lya-foreground-scheduling.rc', 0o644, 'vendor_configs_file'),
}
STOCK = {
    'lib': ('67f68fc9be25d2b3ce5acda786140bb5b5156503f86a8cd91339e846c2bcc844',
            '9f7c5a75f2ad356a4838d53b3ddf480826ae437f2f3016826f43d8fbbc34aa18'),
    'lib64': (GLES_SHA256, '2cbf4b0b02a654fc82602082ac2154e84a95f5b1c31e3d64bf78b5fcef273e87'),
}
DEPENDENCIES = ('libion.so', 'libutilscallstack.so', 'libunwindstack.so', 'liblzma.so')


def sources(system=GAPPS / 'system'):
    paths = {}
    vendor = PREPARED / 'emui12/vendor' if PREPARED.is_dir() else EMUI.parent
    for abi, expected in STOCK.items():
        parent = vendor / abi
        stock = (parent / 'egl/libGLES_mali.so', parent / 'libc_secshared.so')
        if tuple(map(sha, stock)) != expected:
            raise ValueError(f'The {abi} Huawei libraries do not match the retained EMUI image')
        paths.update({f'{abi}/{path.name}': path for path in stock})
        paths.update({f'{abi}/{name}': system / abi / name for name in DEPENDENCIES})
    return paths


def prepare(vendor, handoff, mounts, cache, *, foreground_sched=False):
    cache.mkdir(exist_ok=True)
    libraries = sources()
    foreground_assets = {
        name: GPU_HEADER.with_name(name) for name, _, _ in FOREGROUND_FILES.values()
    } if foreground_sched else {}
    inputs = {name: sha(path) for name, path in (
        ('vendor', vendor), ('handoff', handoff), ('mounts', mounts), *libraries.items(),
        *foreground_assets.items(),
        ('adapter', GPU / 'mali-linear-image.cpp'), ('guard', GPU_HEADER),
        ('afbc_layout', WORK / 'android/external/minigbm/cros_gralloc/lya_afbc.h'),
        *((name, Path(__file__).with_name(name)) for name in (
            Path(__file__).name, 'build_ack_kbase_egl_probe.py', 'prepare_ack_speaker_boot.py',
            'prepare_ack_torch_boot.py')))}
    parent = str(handoff.resolve().relative_to(ROOT))
    key = digest_key([parent, *inputs.values()])
    result = cache / key
    names = (f'v-kbase-{key[:12]}.img', HANDOFF, 'mounts.sh')
    if not result.exists():
        if shutil.disk_usage(cache).free < 2 * vendor.stat().st_size:
            raise ValueError('Insufficient space to derive the Mali vendor image')
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            out = Path(temp) / key
            out.mkdir()
            image = out / names[0]
            files = {'/etc/ueventd.rc': ('ueventd.rc', 0o644, 'vendor_configs_file')}
            ueventd = Ext4(vendor, out).dump('/etc/ueventd.rc', out / 'ueventd.rc')
            content = ueventd.read_text()
            if '/dev/mali0' in content:
                raise ValueError('Unexpected existing Mali device permissions')
            ueventd.write_text(content + '\n/dev/mali0 0666 root root\n')
            payload = {ueventd.name: ueventd}
            replace = ['/etc/ueventd.rc']
            if foreground_sched:
                files.update(FOREGROUND_FILES)
                payload.update(foreground_assets)
            for abi, target, crt in (
                ('lib', 'armv7a-linux-androideabi31', WORK / 'ack-mesa-host/crt32'),
                ('lib64', 'aarch64-linux-android35', SYSROOT / 'usr/lib/aarch64-linux-android/31'),
            ):
                lib = out / abi
                lib.mkdir()
                front, driver = lib / 'libGLES_mesa.so', lib / 'libGLES_huawei_r18.so'
                build_adapter(front, driver, libraries[f'{abi}/libGLES_mali.so'],
                              [*cxx_flags(target), f'-B{crt}', f'-L{GAPPS / "system" / abi}'])
                entries = {f'/egl/{path.name}': path for path in (front, driver)}
                entries.update({f'/{name}': libraries[f'{abi}/{name}']
                                for name in ('libc_secshared.so', *DEPENDENCIES)})
                for destination, path in entries.items():
                    name = f'{abi}-{path.name}'
                    files[f'/{abi}{destination}'] = (name, 0o644, 'same_process_hal_file')
                    payload[name] = path
            checks, replaced = prepare_vendor(
                out, vendor, image, files=files, sources=payload, replace=replace)
            cpio, script = prepare_handoff(out, vendor, image, handoff, mounts, checks, replaced,
                                           gpu_header=GPU_HEADER)
            cpio = cpio.rename(out / HANDOFF)
            (out / 'manifest.json').write_text(json.dumps({
                'inputs': inputs, 'parent_handoff_path': parent,
                'files': {path.name: sha(path) for path in (image, cpio, script)},
            }, indent=2) + '\n')
            out.rename(result)
    report = json.loads((result / 'manifest.json').read_text())
    if (report['inputs'] != inputs or report['parent_handoff_path'] != parent or
            set(report['files']) != set(names) or
            any(sha(result / name) != expected for name, expected in report['files'].items())):
        raise ValueError('Mali vendor and handoff readback mismatch')
    return tuple(result / name for name in names), report


def verify_kbase_handoff(handoff):
    manifest = json.loads(handoff.with_name('manifest.json').read_text())
    parent = (ROOT / manifest['parent_handoff_path']).resolve()
    if (not parent.is_relative_to(WORK) or parent.name != 'media-handoff.cpio' or
            sha(parent) != manifest['inputs']['handoff'] or
            sha(handoff) != manifest['files'][HANDOFF]):
        raise ValueError('Mali handoff does not match the prepared media handoff')
    return parent
