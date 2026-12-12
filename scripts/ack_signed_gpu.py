"""Verify the GPU backend selected by a signed LYA vendor payload."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
R18_RUNTIME = ROOT / 'work/ack-signed-r18-runtime'
ADAPTER = 'libGLES_mesa.so'
RENDERER = 'libGLES_huawei_r18.so'
SECURE_LIB = 'liblya_r18_secshared.so'
PRIVATE_DEPS = ('libion.so', 'libutilscallstack.so', 'libunwindstack.so', 'liblzma.so')
PAYLOAD = {f'{abi}/egl/{name}' for abi in ('lib', 'lib64')
           for name in (ADAPTER, RENDERER, SECURE_LIB, *PRIVATE_DEPS)}
R18_PAYLOADS = {f'VENDOR/{name}' for name in PAYLOAD}
GPU_DRIVERS = {'panfrost': 'panfrost', 'kbase': 'mali'}
R18_BUFFER_IMPORTS = {
    'AHardwareBuffer_acquire', 'AHardwareBuffer_allocate', 'AHardwareBuffer_describe',
    'AHardwareBuffer_getNativeHandle', 'AHardwareBuffer_release',
}
R18_DISPLAY_PROPERTIES = {
    'drm.gpu.vendor_name': 'mali',
    'debug.hwui.use_partial_updates': 'false',
    'debug.sf.disable_transparent_region_hint': 'false',
    'debug.sf.use_phase_offsets_as_durations': 'false',
    'ro.surface_flinger.min_acquired_buffers': '2',
    'ro.surface_flinger.vsync_event_phase_offset_ns': '2000000',
    'ro.surface_flinger.vsync_sf_event_phase_offset_ns': '2000000',
}


def r18_hashes(runtime=R18_RUNTIME):
    record = json.loads((runtime / 'manifest.json').read_text())['files']
    if set(record) != PAYLOAD:
        raise ValueError('The verified R18 manifest must cover both architectures')
    return record


def require_r18_nativewindow(target):
    from elftools.elf.elffile import ELFFile

    for abi, bits, machine in (('lib', 32, 'EM_ARM'), ('lib64', 64, 'EM_AARCH64')):
        path = f'SYSTEM/{abi}/libnativewindow.so'
        with target.open(path) as stream:
            elf = ELFFile(stream)
            if (elf.elfclass, elf['e_machine']) != (bits, machine):
                raise ValueError(f'The R18 renderer needs the ARM{bits} provider at {path}')
            definitions = elf.get_section_by_name('.gnu.version_d')
            versions = elf.get_section_by_name('.gnu.version')
            if definitions is None or versions is None:
                raise ValueError(f'The R18 renderer needs versioned exports from {path}')
            ids = {definition['vd_ndx'] for definition, names in definitions.iter_versions()
                   if next(names).name == 'LIBNATIVEWINDOW'}
            exports = {symbol.name for i, symbol in enumerate(elf.get_section_by_name('.dynsym').iter_symbols())
                       if symbol.name in R18_BUFFER_IMPORTS and symbol['st_shndx'] != 'SHN_UNDEF'
                       and symbol['st_info']['bind'] == 'STB_GLOBAL'
                       and symbol['st_other']['visibility'] == 'STV_DEFAULT'
                       and versions.get_symbol(i)['ndx'] in ids}
            if missing := R18_BUFFER_IMPORTS - exports:
                raise ValueError(f'The R18 renderer needs these LIBNATIVEWINDOW exports from {path}: {sorted(missing)}')


def require_r18_display_profile(props):
    for key, value in R18_DISPLAY_PROPERTIES.items():
        if [line for line in props if line.startswith(f'{key}=')] != [f'{key}={value}']:
            raise ValueError(f'The R18 display profile requires {key}={value}')


def require_signed_gpu(target):
    entries = set(target.namelist())
    props = target.read('SYSTEM/build.prop').decode().splitlines()
    tuned = 'drm.gpu.vendor_name=mali' in props
    if not R18_PAYLOADS.intersection(entries):
        if tuned:
            raise ValueError('The R18 display profile requires the Huawei EGL payload')
        return 'panfrost'
    if missing := R18_PAYLOADS - entries:
        raise ValueError(f'The signed Huawei R18 runtime is incomplete: {sorted(missing)}')
    if 'ro.hardware.egl=mesa' not in props:
        raise ValueError('The R18 adapter must match Android’s EGL loader suffix')
    if tuned:
        require_r18_display_profile(props)
    rules = [line.split() for line in target.read('VENDOR/etc/ueventd.rc').decode().splitlines()]
    if [rule for rule in rules if rule[:1] == ['/dev/mali0']] != [['/dev/mali0', '0666', 'root', 'root']]:
        raise ValueError('Unexpected ueventd permissions for the Mali device')
    for name, digest in r18_hashes().items():
        with target.open(f'VENDOR/{name}') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError(f'The signed R18 file differs from the verified input: {name}')
    require_r18_nativewindow(target)
    return 'kbase'
