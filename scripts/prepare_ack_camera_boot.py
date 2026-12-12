"""Build the matched Android 17 vendor and handoff for rear camera capture."""
import json
from pathlib import Path
import shutil
import tempfile

from build_ack_gnss_hal import OUT, ROOT
from prepare_ack_recovery_runtime import elf_info
from prepare_ack_speaker_boot import digest_key, prepare_handoff, sha
from prepare_ack_torch_boot import BINARY, FILES, HAL, prepare_vendor
from stage_ack_camera_prebuilts import FIRMWARE

CAPTURE = 'android.hardware.camera.provider-V4-lya-capture'
PRODUCT = OUT / 'target/product/lya_ack'
ALLOCATOR_LIBRARY = '/lib64/libminigbm_gralloc.so'
# Platform and APEX libraries already exported to the vendor namespace.
PLATFORM_RUNTIME = {
    'libbinder_ndk.so', 'libc.so', 'libcamera_metadata.so', 'libdl.so', 'liblog.so', 'libm.so',
    'libnativewindow.so', 'libsync.so', 'libvndksupport.so',
}


def camera_files():
    files = dict(FILES)
    del files['/etc/init/torch-lya.rc']
    files['/etc/init/capture-lya.rc'] = ('capture-lya.rc', 0o644, 'vendor_configs_file')
    files['/etc/media_profiles_V1_0.xml'] = (
        'media_profiles_V1_0.xml', 0o644, 'vendor_configs_file')
    name = 'android.hardware.camera.xml'
    files['/etc/permissions/' + name] = (name, 0o644, 'vendor_configs_file')

    binary = PRODUCT / 'vendor/bin/hw' / CAPTURE
    if not binary.is_file():
        raise FileNotFoundError('Build the capture provider with scripts/build_ack_camera_hal.sh')
    sources = {BINARY: binary}
    allocator = PRODUCT / 'vendor' / ALLOCATOR_LIBRARY.lstrip('/')
    if not allocator.is_file():
        raise FileNotFoundError('Build the LYA JPEG allocator with scripts/build_ack_camera_hal.sh')
    files[ALLOCATOR_LIBRARY] = (allocator.name, 0o644, 'same_process_hal_file')
    sources[allocator.name] = allocator
    pending = set(elf_info(binary)['needed']) - PLATFORM_RUNTIME
    while pending:
        name = min(pending)
        pending.remove(name)
        if name in sources:
            continue
        library = PRODUCT / 'vendor/lib64' / name
        if not library.is_file():
            raise FileNotFoundError(f'Camera vendor runtime library missing from the build: {name}')
        sources[name] = library
        files['/lib64/lya-camera/' + name] = (name, 0o644, 'vendor_file')
        pending.update(set(elf_info(library)['needed']) - PLATFORM_RUNTIME - sources.keys())

    for name, (relative, expected) in FIRMWARE.items():
        path = ROOT / 'work' / relative
        if sha(path) != expected:
            raise ValueError(f'Camera firmware input identity mismatch: {name}')
        sources[name] = path
        files['/firmware/lya/' + name] = (name, 0o400, 'vendor_firmware_file')
    return files, sources


def prepare(vendor, handoff, mounts, cache):
    cache.mkdir(exist_ok=True)
    files, sources = camera_files()
    inputs = {name: sha(path) for name, path in
              (('vendor', vendor), ('handoff', handoff), ('mounts', mounts))}
    payload = {name: sha(sources.get(name, HAL / name))
               for name, _, _ in files.values()}
    key = digest_key([*inputs.values(), *payload.values(), sha(Path(__file__)),
                      sha(Path(__file__).with_name('prepare_ack_torch_boot.py'))])
    result = cache / key
    names = (f'v-cam-{key[:12]}.img', 'camera-handoff.cpio', 'mounts.sh')
    if not result.exists():
        if shutil.disk_usage(cache).free < 2 * vendor.stat().st_size:
            raise ValueError('Insufficient space to derive the camera vendor image')
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            out = Path(tmp) / key
            out.mkdir()
            image = out / names[0]
            checks, replaced = prepare_vendor(
                out, vendor, image, files, sources,
                (('/lib64/lya-camera', 'vendor_file'),
                 ('/firmware', 'vendor_firmware_file'),
                 ('/firmware/lya', 'vendor_firmware_file')),
                replace=(ALLOCATOR_LIBRARY,))
            cpio, script = prepare_handoff(out, vendor, image, handoff, mounts, checks, replaced)
            cpio = cpio.rename(out / names[1])
            (out / 'manifest.json').write_text(json.dumps({
                'inputs': inputs, 'payload': payload,
                'files': {p.name: sha(p) for p in (image, cpio, script)},
            }, indent=2) + '\n')
            out.rename(result)
    report = json.loads((result / 'manifest.json').read_text())
    if (report['inputs'] != inputs or report['payload'] != payload or
            set(report['files']) != set(names) or
            any(sha(result / name) != digest for name, digest in report['files'].items())):
        raise ValueError('Camera vendor and handoff readback mismatch')
    return tuple(result / name for name in names), report
