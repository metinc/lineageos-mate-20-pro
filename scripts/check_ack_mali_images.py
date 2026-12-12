#!/usr/bin/env python3
"""Read back final graphics image labels and verify their combined init scripts."""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import subprocess
from check_image import Ext4, debug_quote

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-graphics-images-check'
TOOLS = ROOT / 'work/out-gapps/host/linux-x86/bin'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--system-report',type=Path,default=ROOT/'reports/kernel-ack-graphics-system-v1-image.json')
    parser.add_argument('--vendor-report',type=Path,default=ROOT/'reports/kernel-ack-graphics-vendor.json')
    parser.add_argument('--vendor-work-dir',type=Path,default=ROOT/'work/ack-graphics-vendor-v1')
    parser.add_argument('--work-dir',type=Path,default=OUT)
    parser.add_argument('--report',type=Path,default=ROOT/'reports/ack-mali-images-check.json')
    args=parser.parse_args()
    OUT=args.work_dir.resolve()
    assert OUT.is_relative_to(ROOT/'work')
    report_path=args.report.resolve()
    assert report_path.is_relative_to(ROOT/'reports')
    OUT.mkdir(exist_ok=True)
    reports = [args.system_report.resolve(),args.vendor_report.resolve()]
    specs = [json.loads(p.read_text()) for p in reports]
    images = [ROOT / d['image']['path'] for d in specs]
    for spec, image in zip(specs, images):
        assert sha(image) == spec['image']['sha256']
        for name, digest in spec['inputs'].items():
            assert sha(ROOT / name) == digest, name
    system, vendor = [Ext4(p, OUT) for p in images]
    props = []
    paths = {}
    for partition, prefix, fs in [('system', '/system', system),
                                  ('system_ext', '/system/system_ext', system),
                                  ('product', '/system/product', system),
                                  ('vendor', '', vendor)]:
        tree = OUT / partition
        tree.mkdir(exist_ok=True)
        paths[partition] = tree
        for entry in fs.walk(prefix + '/etc/init', depth=4):
            dest = tree / entry['path'].removeprefix(prefix).lstrip('/')
            dest.parent.mkdir(parents=True, exist_ok=True)
            fs.dump(entry['path'], dest)
        kind = {'system': 'plat', 'system_ext': 'system_ext', 'product': 'product', 'vendor': 'vendor'}[partition]
        context = tree / (kind + '_property_contexts')
        fs.dump(prefix + '/etc/selinux/' + context.name, context)
        props.extend(['--property-contexts=' + str(context)])
    audio=specs[1].get('audio_reference_apex')
    if audio:
        rc=ROOT/audio['init_rc']['path'];assert sha(rc)==audio['init_rc']['sha256']
        dest=paths['vendor']/'etc/init/ack-audio-apex.rc';assert not dest.exists()
        dest.write_bytes(rc.read_bytes())
    command = [str(TOOLS / 'host_init_verifier'), *['--out_' + p + '=' + str(tree) for p, tree in paths.items()], *props]
    result = subprocess.run(command, capture_output=True, text=True, timeout=120)
    (OUT / 'init-verifier.log').write_text(result.stdout + result.stderr)
    assert result.returncode == 0, (result.stdout[-1000:], result.stderr[-3000:])
    # Use Android's real selabel implementation to resolve expected vendor labels.
    library = ROOT / 'work/out-gapps/host/linux-x86/lib64/libselinux.so'
    lib = ctypes.CDLL(str(library), use_errno=True)
    class Option(ctypes.Structure):
        _fields_ = [('type', ctypes.c_int), ('value', ctypes.c_char_p)]
    lib.selabel_open.argtypes = [ctypes.c_uint, ctypes.POINTER(Option), ctypes.c_uint]
    lib.selabel_open.restype = ctypes.c_void_p
    lib.selabel_lookup_raw.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p), ctypes.c_char_p, ctypes.c_int]
    lib.selabel_lookup_raw.restype = ctypes.c_int
    lib.freecon.argtypes = [ctypes.c_void_p]
    lib.selabel_close.argtypes = [ctypes.c_void_p]
    contexts = args.vendor_work_dir.resolve() / 'combined-file-contexts'
    assert contexts.is_relative_to(ROOT/'work')
    handle = lib.selabel_open(0, ctypes.byref(Option(3, str(contexts).encode())), 1)
    assert handle, ctypes.get_errno()
    entries = [{'path': '/', 'mode': 0o40755}]
    def walk(path):
        for entry in vendor.listdir(path):
            yield entry
            if entry['mode'] & 0o170000 == 0o040000:
                yield from walk(entry['path'])
    entries += list(walk('/'))
    regular_paths={entry['path'] for entry in entries
                   if entry['mode'] & 0o170000 == 0o100000}
    assert {'vendor'+path for path in regular_paths} == set(specs[1]['files'])
    manifest = {}
    for entry in entries:
        path = entry['path']
        name = '/vendor' + (path if path != '/' else '')
        expected = ctypes.c_char_p()
        assert lib.selabel_lookup_raw(handle, ctypes.byref(expected), name.encode(), entry['mode']) == 0, name
        value = expected.value
        lib.freecon(ctypes.cast(expected, ctypes.c_void_p))
        readback = OUT / 'label-readback'
        readback.unlink(missing_ok=True)
        vendor.command('ea_get -f ' + debug_quote(str(readback)) + ' ' + debug_quote(path) + ' security.selinux')
        assert readback.read_bytes() == value + b'\0', name
        manifest[name] = value.decode()
    lib.selabel_close(handle)
    label_manifest = OUT / 'vendor-labels.json'
    label_manifest.write_text(json.dumps(manifest, indent=2) + '\n')
    # Check native-HAL lookup from the bytes actually installed in the image.
    service_contexts=OUT/'vendor_service_contexts'
    vendor.dump('/etc/selinux/vendor_service_contexts',service_contexts)
    manifests=OUT/'native-manifests';manifests.mkdir(exist_ok=True)
    for entry in vendor.walk('/etc/vintf/manifest',depth=1):
        vendor.dump(entry['path'],manifests/Path(entry['path']).name)
    from check_ack_native_hal_contexts import check as check_native_contexts
    native_services=check_native_contexts(service_contexts,manifests)
    from check_ack_sphal_labels import audit as audit_sphal
    sphal=audit_sphal(lambda p:vendor.read(p,limit=128*1024*1024),
                      lambda p:vendor.stat(p) is not None,
                      lambda p:manifest['/vendor'+p])
    for abi in ('lib', 'lib64'):
        for name in ('libEGL_mesa.so', 'libGLESv1_CM_mesa.so', 'libGLESv2_mesa.so'):
            assert '/vendor/' + abi + '/egl/' + name in sphal['checked']
    assert '/vendor/lib/libz.so' in sphal['checked']
    assert not sphal['violations'],sphal['violations']
    sphal_manifest=OUT/'sphal-labels.json';sphal_manifest.write_text(json.dumps(sphal,indent=2)+'\n')
    inputs = [Path(__file__), *reports, *images, contexts, library, TOOLS / 'host_init_verifier',
              label_manifest, OUT / 'init-verifier.log',ROOT/'scripts/check_ack_native_hal_contexts.py',
              ROOT/'scripts/check_ack_sphal_labels.py',sphal_manifest,service_contexts,*manifests.glob('*.xml')]
    report = {'status': 'graphics_image_vendor_labels_and_combined_init_verified_not_device_tested',
              'vendor_entries_labels_checked': len(manifest), 'combined_init_verified': True,
              'vendor_files_labels_checked':len(regular_paths),
              'audio_apex_init_verified':bool(audio),
              'native_hal_service_contexts_verified':native_services,
              'sphal_dependency_labels_verified':True,'sphal_files_checked':len(sphal['checked']),
              'hardware_tested': False, 'android_ui_verified': False,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in inputs}}
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_GRAPHICS_IMAGES_CHECKED', len(manifest), 'vendor labels and combined init')


if __name__ == '__main__':
    main()
