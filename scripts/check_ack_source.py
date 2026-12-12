#!/usr/bin/env python3
"""Verify the selected pristine ACK checkout and inventory critical binding names.

Read-only source checks; no build, device access or claim of driver compatibility.
"""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    pin = json.loads((ROOT/'config/kernel-ack.json').read_text())
    source = ROOT/pin['work_directory']
    def git(*args):
        return subprocess.check_output(['git', '-C', str(source), *args], text=True).strip()
    assert git('rev-parse', 'HEAD') == pin['commit']
    assert git('rev-parse', 'refs/tags/'+pin['release_tag']) == pin['tag_object']
    assert git('rev-parse', 'refs/tags/'+pin['release_tag']+'^{commit}') == pin['commit']
    assert not git('status', '--porcelain'), 'Inspect modifications separately from pristine ACK evidence'
    keys = ['VERSION', 'PATCHLEVEL', 'SUBLEVEL', 'EXTRAVERSION']
    version = {}
    for line in (source/'Makefile').read_text().splitlines():
        if '=' in line and line.split('=', 1)[0].strip() in keys:
            key, value = line.split('=', 1);version[key.strip()] = value.strip()
    assert version['VERSION'] == '6' and version['PATCHLEVEL'] == '18'
    bindings = ['hisilicon,mar-dwc3', 'snps,dwc3', 'hisilicon,kirin-ufs',
                'hisilicon,spmi-controller', 'hisilicon,clk-crgctrl']
    locations = ['drivers', 'arch/arm64/boot/dts', 'Documentation/devicetree/bindings']
    matches = {}
    for binding in bindings:
        p = subprocess.run(['rg', '-l', '-F', binding, *locations], cwd=source,
                           text=True, capture_output=True, check=False)
        assert p.returncode in [0, 1], p.stderr
        matches[binding] = sorted(p.stdout.splitlines())
    report = {'status': 'pristine_source_pin_verified', 'scope': 'source_inventory_only',
              'commit': pin['commit'],
              'release_tag': pin['release_tag'], 'version_fields': version,
              'config_sha256': hashlib.sha256((ROOT/'config/kernel-ack.json').read_bytes()).hexdigest(),
              'binding_text_occurrences': matches,
              'hisilicon_device_tree_files': sorted(str(p.relative_to(source)) for p in
                  (source/'arch/arm64/boot/dts/hisilicon').glob('*') if p.is_file()),
              'baseline_build_report': 'reports/kernel-ack-baseline-build.json',
              'limitations': ['Binding text occurrences are an inventory, not proof of hardware compatibility.',
                             'Clock/PHY/register, firmware, DT and bootloader contracts still require auditing.',
                             'Build results and device support are tracked in separate ACK build and hardware reports.']}
    (ROOT/'reports/kernel-ack-source.json').write_text(json.dumps(report, indent=2)+'\n')
    print('ACK_SOURCE_PIN_VERIFIED', pin['commit'], version)
    for binding, paths in matches.items():
        print(binding, len(paths), 'text matches')


if __name__ == '__main__':
    main()
