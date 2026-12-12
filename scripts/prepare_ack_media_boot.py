"""Derive the matched vendor and handoff for LYA software video surfaces."""
import json
from pathlib import Path
import shutil
import tempfile

from prepare_ack_speaker_boot import ANDROID, OUT, ROOT, digest_key, prepare_handoff, sha
from prepare_ack_torch_boot import prepare_vendor

PROFILE_RC = ROOT / 'device/huawei/lya_ack_mali/media-lya.rc'
BUILD_VENDOR = ANDROID / OUT / 'target/product/lya_ack/vendor'
LIBRARIES = {
    f'/{abi}/{target}': (f'{abi}-{name}', BUILD_VENDOR / abi / source)
    for abi in ('lib', 'lib64')
    for target, source, name in (
        ('libminigbm_gralloc.so', 'libminigbm_gralloc.so', 'allocator'),
        ('hw/gralloc.default.so', 'hw/gralloc.minigbm.so', 'metadata'),
    )
}
FILES = {
    **{path: (name, 0o644, 'same_process_hal_file')
       for path, (name, _) in LIBRARIES.items()},
    '/etc/init/media-lya.rc': (PROFILE_RC.name, 0o644, 'vendor_configs_file'),
}


def prepare(vendor, handoff, mounts, cache, *, mesa_candidate=None):
    cache.mkdir(exist_ok=True)
    inputs = {name: sha(path) for name, path in
              (('vendor', vendor), ('handoff', handoff), ('mounts', mounts))}
    libraries = LIBRARIES.copy()
    files = FILES.copy()
    if mesa_candidate is not None:
        from prepare_ack_mesa_candidate import ARTIFACTS, info

        mesa_candidate = mesa_candidate.resolve()
        for abi, bits, machine in (('lib', 32, 'EM_ARM'), ('lib64', 64, 'EM_AARCH64')):
            for destination, soname in ARTIFACTS.values():
                path = mesa_candidate / abi / destination
                elf = info(path)
                if (elf['bits'], elf['machine'], elf['soname']) != (bits, machine, soname):
                    raise ValueError(f'Unexpected Mesa library at {path}')
                target = f'/{abi}/{destination}'
                name = f'{abi}-{soname}'
                libraries[target] = (name, path)
                files[target] = (name, 0o644, 'same_process_hal_file')
    sources = {name: path for name, path in libraries.values()}
    if any(not source.is_file() for source in sources.values()):
        raise FileNotFoundError('Build libminigbm_gralloc and gralloc.minigbm for the LYA Mali product')
    sources[PROFILE_RC.name] = PROFILE_RC
    payload = {name: sha(source) for name, source in sources.items()}
    parent = str(handoff.resolve().relative_to(ROOT))
    tools = [Path(__file__), Path(__file__).with_name('prepare_ack_torch_boot.py'),
             Path(__file__).with_name('prepare_ack_speaker_boot.py')]
    key = digest_key([parent, *inputs.values(), *payload.values(), *(sha(path) for path in tools)])
    result = cache / key
    names = (f'v-media-{key[:12]}.img', 'media-handoff.cpio', 'mounts.sh')
    if not result.exists():
        if shutil.disk_usage(cache).free < 2 * vendor.stat().st_size:
            raise ValueError('Insufficient space to derive the media vendor image')
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            out = Path(temp) / key
            out.mkdir()
            image = out / names[0]
            checks, replaced = prepare_vendor(
                out, vendor, image, files=files, sources=sources,
                replace=libraries)
            cpio, script = prepare_handoff(out, vendor, image, handoff, mounts, checks, replaced)
            cpio = cpio.rename(out / names[1])
            (out / 'manifest.json').write_text(json.dumps({
                'inputs': inputs, 'payload': payload, 'parent_handoff_path': parent,
                'files': {path.name: sha(path) for path in (image, cpio, script)},
            }, indent=2) + '\n')
            out.rename(result)
    report = json.loads((result / 'manifest.json').read_text())
    if (report['inputs'] != inputs or report['payload'] != payload or
            report['parent_handoff_path'] != parent or
            set(report['files']) != set(names) or
            any(sha(result / name) != expected for name, expected in report['files'].items())):
        raise ValueError('Media vendor and handoff readback mismatch')
    return tuple(result / name for name in names), report


def verify_media_handoff(handoff):
    manifest = json.loads(handoff.with_name('manifest.json').read_text())
    parent = (ROOT / manifest['parent_handoff_path']).resolve()
    if (not parent.is_relative_to(ROOT / 'work') or parent.name == handoff.name or
            sha(parent) != manifest['inputs']['handoff'] or
            sha(handoff) != manifest['files'][handoff.name]):
        raise ValueError('Media handoff does not match its preparation manifest')
    return parent
