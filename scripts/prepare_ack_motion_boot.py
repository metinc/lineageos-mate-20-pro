"""Derive the matched LSM6DSM vendor image and guarded handoff."""
import json
from pathlib import Path
import shutil
import tempfile

from build_ack_motion_hal import BINARY, HAL, ROOT, build_hal
from prepare_ack_speaker_boot import digest_key, prepare_handoff, sha
from prepare_ack_torch_boot import prepare_vendor

FILES = {
    '/bin/hw/' + BINARY: (BINARY, 0o755, 'hal_sensors_default_exec'),
    '/etc/init/motion-lya.rc': ('motion-lya.rc', 0o644, 'vendor_configs_file'),
    '/etc/vintf/manifest/motion-lya.xml': ('motion-lya.xml', 0o644, 'vendor_configs_file'),
    '/etc/permissions/lya-motion-features.xml': ('lya-motion-features.xml', 0o644, 'vendor_configs_file'),
}


def prepare(vendor, handoff, mounts, cache):
    cache.mkdir(exist_ok=True)
    inputs = {name: sha(path) for name, path in
              (('vendor', vendor), ('handoff', handoff), ('mounts', mounts))}
    tools = [Path(__file__), Path(__file__).with_name('build_ack_motion_hal.py')]
    sources = {name: HAL / name for name, _, _ in FILES.values() if name != BINARY}
    parent = str(handoff.resolve().relative_to(ROOT))
    key = digest_key([parent, *inputs.values(), *(sha(path) for path in tools),
                      *(sha(path) for path in sources.values()),
                      sha(HAL / 'MotionService.cpp'), sha(HAL / 'lya-motion.h')])
    result = cache / key
    files = (f'v-imu-{key[:12]}.img', 'motion-handoff.cpio', 'mounts.sh')
    if len('/mnt/lya-a17-stage/unencrypted/lya-ack/' + files[0]) >= 64:
        raise ValueError('Motion vendor path does not fit the loop driver')
    if not result.exists():
        if shutil.disk_usage(cache).free < 2 * vendor.stat().st_size:
            raise ValueError('Insufficient space to derive the motion vendor image')
        with tempfile.TemporaryDirectory(dir=cache) as temp:
            out = Path(temp) / key
            out.mkdir()
            image = out / files[0]
            sources[BINARY] = build_hal(out)
            checks, replaced = prepare_vendor(out, vendor, image, files=FILES, sources=sources)
            cpio, script = prepare_handoff(out, vendor, image, handoff, mounts, checks, replaced)
            cpio = cpio.rename(out / files[1])
            (out / 'manifest.json').write_text(json.dumps({
                'inputs': inputs, 'parent_handoff_path': parent, 'files': {p.name: sha(p) for p in (image, cpio, script)},
                'hal_sha256': sha(sources[BINARY]),
            }, indent=2) + '\n')
            out.rename(result)
    report = json.loads((result / 'manifest.json').read_text())
    if (report['inputs'] != inputs or report['parent_handoff_path'] != parent or set(report['files']) != set(files) or
            any(sha(result / name) != digest for name, digest in report['files'].items())):
        raise ValueError('Motion vendor/handoff cache readback mismatch')
    return tuple(result / name for name in files), report


def verify_motion_handoff(handoff):
    manifest = json.loads(handoff.with_name('manifest.json').read_text())
    parent = (ROOT / manifest['parent_handoff_path']).resolve()
    if (not parent.is_relative_to(ROOT / 'work') or parent.name == handoff.name or
            sha(parent) != manifest['inputs']['handoff'] or
            sha(handoff) != manifest['files'][handoff.name]):
        raise ValueError('Motion handoff does not match its preparation manifest')
    return parent
