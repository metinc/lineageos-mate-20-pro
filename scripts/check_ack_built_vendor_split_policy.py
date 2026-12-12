#!/usr/bin/env python3
"""Compile SELinux CIL extracted from the built vendor and diagnostic system."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/ack-mali-built-vendor-split-policy'
REPORT = ROOT / 'reports/ack-mali-built-vendor-split-policy.json'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    global OUT, REPORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--system-report', type=Path, default=ROOT / 'reports/ack-mali-four-buffer-system.json')
    parser.add_argument('--vendor-report', type=Path, default=ROOT / 'reports/ack-mali-vendorimage.json')
    parser.add_argument('--work-dir', type=Path, default=OUT)
    parser.add_argument('--report', type=Path, default=REPORT)
    args = parser.parse_args()
    OUT, REPORT = args.work_dir.resolve(), args.report.resolve()
    if not OUT.is_relative_to(ROOT / 'work') or not REPORT.is_relative_to(ROOT / 'reports'):
        raise ValueError('Output paths must be inside work/ and reports/')
    report_paths = [args.system_report.resolve(), args.vendor_report.resolve()]
    if any(not p.is_relative_to(ROOT / 'reports') for p in report_paths):
        raise ValueError('Input reports must be inside reports/')
    specs = [json.loads(p.read_text()) for p in report_paths]
    images = [(ROOT / d['image']['path']).resolve() for d in specs]
    for image, spec in zip(images, specs):
        if not (image.is_relative_to(ROOT / 'work') or image.is_relative_to(ROOT / 'artifacts')) or sha(image) != spec['image']['sha256']:
            raise ValueError(f'image hash mismatch: {image}')
    OUT.mkdir(exist_ok=True)
    system, vendor = [Ext4(image, OUT) for image in images]
    version = vendor.read('/etc/selinux/plat_sepolicy_vers.txt').decode().strip()
    genfs = vendor.read('/etc/selinux/genfs_labels_version.txt').decode().strip()
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', version) or not re.fullmatch(r'[0-9]+', genfs):
        raise ValueError('invalid policy version')
    inputs = []
    def extract(fs, path, dest, required=True):
        if not fs.stat(path):
            if required:
                raise ValueError(f'missing {path}')
            return None
        target = OUT / dest
        fs.dump(path, target)
        inputs.append(target)
        return target

    cils = []
    contexts = []
    for prefix, kind in (('/system', 'plat'), ('/system/system_ext', 'system_ext'),
                         ('/system/product', 'product')):
        base = prefix + '/etc/selinux/'
        cils.append(extract(system, base + kind + '_sepolicy.cil', kind + '_sepolicy.cil'))
        contexts.append(extract(system, base + kind + '_file_contexts', kind + '_file_contexts'))
        for suffix in ('.cil', '.compat.cil'):
            path = extract(system, base + 'mapping/' + version + suffix,
                           kind + '-mapping-' + version + suffix,
                           required=(kind == 'plat' and suffix == '.cil'))
            if path:
                cils.append(path)
    genfs_path = extract(system, '/system/etc/selinux/plat_sepolicy_genfs_' + genfs + '.cil',
                         'plat_genfs_' + genfs + '.cil', required=int(genfs) >= 202504)
    if genfs_path:
        cils.append(genfs_path)
    for name in ('plat_pub_versioned.cil', 'vendor_sepolicy.cil'):
        cils.append(extract(vendor, '/etc/selinux/' + name, name))
    contexts.append(extract(vendor, '/etc/selinux/vendor_file_contexts', 'vendor_file_contexts'))
    for name in ('property', 'service', 'hwservice'):
        extract(vendor, '/etc/selinux/vendor_' + name + '_contexts',
                'vendor_' + name + '_contexts')
    context_file = OUT / 'combined-file-contexts'
    context_file.write_text('\n'.join(p.read_text() for p in contexts))
    tools = ROOT / 'work/out-gapps/host/linux-x86/bin'
    binary = OUT / 'policy'
    commands = [[tools / 'secilc', '-m', '-M', 'true', '-G', '-c', '30', *cils,
                 '-o', binary, '-f', '/dev/null'],
                [tools / 'checkfc', binary, context_file]]
    for name, flag in (('property', '-p'), ('service', '-s'), ('hwservice', '-l')):
        commands.append([tools / 'checkfc', flag, '-e', binary,
                         OUT / ('vendor_' + name + '_contexts')])
    results = []
    for index, cmd in enumerate(commands):
        result = subprocess.run([str(x) for x in cmd], capture_output=True, text=True, timeout=180)
        log = OUT / f'check-{index}.log'
        log.write_text(result.stdout + result.stderr)
        inputs.append(log)
        results.append({'index': index, 'returncode': result.returncode})
        if result.returncode:
            break
    result = {'status': 'split_policy_link_and_contexts_passed' if len(results) == len(commands)
              and all(x['returncode'] == 0 for x in results) else 'failed',
              'system_sha256': specs[0]['image']['sha256'],
              'vendor_sha256': specs[1]['image']['sha256'],
              'policy_version': version, 'genfs_version': genfs, 'results': results,
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in
                         [Path(__file__).resolve(), *report_paths, *inputs, tools / 'secilc',
                          tools / 'checkfc', context_file]},
              'limitations': ['Host CIL linking and context checks do not establish runtime permissions or VINTF compatibility.',
                              'The policy is checked for the exact image hashes recorded above.',
                              'The policy version passed to secilc is 30, matching the existing host policy check.']}
    REPORT.write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps(result, indent=2))
    if result['status'] != 'split_policy_link_and_contexts_passed':
        raise SystemExit(1)


if __name__ == '__main__':
    main()
