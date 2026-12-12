#!/usr/bin/env python3
"""Stage the pinned EMUI 9 GNSS runtime for the LYA user products."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from stage_ack_trustedcore_prebuilts import ROOT, runtime_blueprint, sha, stage, write


GNSS_SOURCE = ROOT / 'device/huawei/lya/ack/gnss'
GNSS_EXE = 'bin/hignss_hisi'
GNSS_NEEDED = (
    'android.frameworks.sensorservice@1.0', 'android.hardware.sensors@1.0',
    'libcrypto', 'libcutils', 'libhardware_legacy', 'libhidlbase', 'libhidltransport',
    'liblog', 'libssl', 'libutils', 'libz',
)


def gnss_files():
    inputs = json.loads((GNSS_SOURCE / 'emui9-sha256.json').read_text())
    for source, digest in inputs.items():
        path = Path(source)
        destination = Path('lib64/lya-gnss') / path.name if path.parts[0] == 'lib64' else path
        yield Path('vendor') / destination, path, digest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock_vendor', type=Path)
    parser.add_argument('--output', type=Path, default=ROOT / 'work/android/vendor/huawei/lya_gnss_reference')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work'):
        parser.error('Output must be under work/')
    source = args.stock_vendor.resolve()
    files = list(gnss_files())
    for _, path, digest in files:
        if sha(source / path) != digest:
            raise ValueError(f'EMUI 9 GNSS reference differs at {path}')
    output.mkdir(parents=True, exist_ok=True)
    modules = []
    blueprint = ['soong_namespace {}\n']
    with TemporaryDirectory(dir=output) as temp:
        for destination, path, digest in files:
            stage(source / path, output / 'stock' / destination, digest, Path(temp))
            module, definition = runtime_blueprint(destination, 'lya_gnss',
                                                   GNSS_NEEDED if path.as_posix() == GNSS_EXE else ())
            modules.append(module)
            blueprint.append(definition)
        write(output / 'Android.bp', ''.join(blueprint), Path(temp))
        write(output / 'runtime.mk', 'PRODUCT_PACKAGES += ' + ' '.join(modules) + '\n', Path(temp))
    print(f'Staged {len(files)} verified GNSS runtime files in {output}')


if __name__ == '__main__':
    main()
