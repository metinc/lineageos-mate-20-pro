#!/usr/bin/env python3
"""Check VINTF metadata extracted from the diagnostic system and built vendor."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

from check_image import Ext4
from check_vendor_compatibility import check_apex_activation

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-mali-built-vendor-vintf'
REPORT = ROOT / 'reports/ack-mali-built-vendor-vintf.json'


def sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    global OUT, REPORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--system-report', type=Path, default=ROOT / 'reports/ack-mali-four-buffer-system.json')
    parser.add_argument('--vendor-report', type=Path, default=ROOT / 'reports/ack-mali-vendorimage.json')
    parser.add_argument('--work-dir', type=Path, default=OUT)
    parser.add_argument('--report', type=Path, default=REPORT)
    args = parser.parse_args()
    default_out = OUT
    if args.work_dir.is_symlink():
        raise ValueError('work directory must not be a symlink')
    OUT, REPORT = args.work_dir.resolve(), args.report.resolve()
    if not OUT.is_relative_to(ROOT / 'work') or not REPORT.is_relative_to(ROOT / 'reports'):
        raise ValueError('Output paths must be inside work/ and reports/')
    inputs = [args.system_report.resolve(), args.vendor_report.resolve()]
    if any(not p.is_relative_to(ROOT / 'reports') for p in inputs):
        raise ValueError('Input reports must be inside reports/')
    specs = [json.loads(p.read_text()) for p in inputs]
    images = [(ROOT / x['image']['path']).resolve() for x in specs]
    for path, spec in zip(images, specs):
        if not (path.is_relative_to(ROOT / 'work') or path.is_relative_to(ROOT / 'artifacts')) or sha(path) != spec['image']['sha256']:
            raise ValueError('image hash mismatch: ' + str(path))
    if OUT.is_symlink():
        raise ValueError('work directory must not be a symlink')
    if OUT.exists():
        if OUT != default_out:
            raise ValueError('custom work directory already exists')
        shutil.rmtree(OUT)
    OUT.mkdir()
    system, vendor = [Ext4(p, OUT) for p in images]
    mapping = {'/system': OUT / 'system', '/system_ext': OUT / 'system_ext',
               '/product': OUT / 'product', '/vendor': OUT / 'vendor',
               '/odm': OUT / 'odm', '/apex': OUT / 'apex'}
    for p in mapping.values():
        p.mkdir(exist_ok=True)
    (OUT / 'tmp').mkdir(exist_ok=True)
    inventory = {}
    for part, prefix, fs in (('/system', '/system', system),
                             ('/system_ext', '/system/system_ext', system),
                             ('/product', '/system/product', system),
                             ('/vendor', '', vendor)):
        for folder in ('etc/vintf', 'apex'):
            for entry in fs.walk(prefix + '/' + folder, depth=8):
                remote = entry['path'].removeprefix(prefix)
                if folder == 'apex' and not remote.endswith(('.apex', '.capex')):
                    continue
                dest = mapping[part] / remote.lstrip('/')
                dest.parent.mkdir(parents=True, exist_ok=True)
                fs.dump(entry['path'], dest)
                inventory[part + remote] = sha(dest)
        build_prop = prefix + '/build.prop'
        if fs.stat(build_prop):
            dest = mapping[part] / 'build.prop'
            fs.dump(build_prop, dest)
            inventory[part + '/build.prop'] = sha(dest)
    host = ROOT / 'work/out-gapps/host/linux-x86'
    commands = [[host / 'bin/apexd_host', '--tool_path', host, '--apex_path', mapping['/apex']]]
    for partition in ('system', 'system_ext', 'product', 'vendor', 'odm'):
        commands[0] += ['--' + partition + '_path', mapping['/' + partition]]
    # Fixed identity values are from the existing LYA reference profile. No
    # kernel config is supplied, so no kernel compatibility is claimed.
    props = {'ro.product.first_api_level': '28', 'ro.boot.product.hardware.sku': 'LYA-L29',
             'ro.boot.product.vendor.sku': '', 'ro.vndk.version': '28',
             'ro.boot.vbmeta.avb_version': '0.0'}
    prop_args = [item for key, value in props.items() for item in ('--property', key + '=' + value)]
    for option, parts in (('--check-one', ('/system', '/product', '/system_ext', '/apex')),
                          ('--check-compat', tuple(sorted(mapping)))):
        cmd = [host / 'bin/checkvintf', option]
        for part in parts:
            cmd += ['--dirmap', part + ':' + str(mapping[part])]
        commands.append(cmd + prop_args)
    results = []
    for i, cmd in enumerate(commands):
        proc = subprocess.run([str(x) for x in cmd], capture_output=True, text=True,
                              timeout=300, cwd=OUT,
                              env={**os.environ, 'LC_ALL': 'C', 'TMPDIR': str(OUT / 'tmp')})
        (OUT / f'check-{i}.stdout').write_text(proc.stdout)
        (OUT / f'check-{i}.stderr').write_text(proc.stderr)
        results.append({'index': i, 'returncode': proc.returncode,
                        'result': proc.stdout.split()[-1] if proc.stdout.split() else None})
        if proc.returncode:
            break
        if i == 0:
            check_apex_activation(mapping)
    passed = len(results) == 3 and all(x['returncode'] == 0 for x in results) and results[-1]['result'] == 'COMPATIBLE'
    report = {'status': 'vintf_metadata_compatible' if passed else 'vintf_check_failed',
              'system_sha256': specs[0]['image']['sha256'], 'vendor_sha256': specs[1]['image']['sha256'],
              'results': results, 'properties': props, 'extracted_files': inventory,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in [Path(__file__).resolve(), *inputs,
                         host / 'bin/checkvintf', host / 'bin/apexd_host']},
              'limitations': ['Uses the exact system and vendor image hashes above and an empty ODM.',
                              'Kernel version and config are not checked.',
                              'Host metadata checks do not establish HAL operation or a successful boot.']}
    REPORT.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({'status': report['status'], 'results': results,
                      'extracted_file_count': len(inventory)}, indent=2))
    if not passed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
