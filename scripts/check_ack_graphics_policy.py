#!/usr/bin/env python3
"""Verify the matching modern ACK policy bundle before image integration.

This checks build outputs, not a flashed image or runtime SELinux behavior.
The image assembler must independently link the policies actually installed.
"""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / 'work/out-gapps/target/product/lya_ack'
TOOLS = ROOT / 'work/out-gapps/host/linux-x86/bin'
OUT = ROOT / 'work/ack-graphics-policy-check'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    variables_path = ROOT / 'work/out-gapps/soong/soong.lineage_lya_ack_gapps.variables'
    variables = json.loads(variables_path.read_text())
    assert variables['SelinuxIgnoreNeverallows'] is False
    assert variables['RequiresInsecureExecmemForSwiftshader'] is True
    assert variables['BoardSepolicyM4Defs'] == []
    assert 'device/phh/treble/sepolicy' not in variables['SystemExtPrivateSepolicyDirs']
    vendor = PRODUCT / 'vendor/etc/selinux'
    version = (vendor / 'plat_sepolicy_vers.txt').read_text().strip()
    assert version == str(variables['PlatformSepolicyVersion'])
    cils = []
    contexts = []
    inputs = [Path(__file__), variables_path, ROOT / 'scripts/build_ack_graphics_policy.sh']
    inputs.extend(p for p in (ROOT / 'device/huawei/lya_ack').rglob('*') if p.is_file())
    for partition, kind in [('system', 'plat'), ('system/system_ext', 'system_ext'),
                            ('system/product', 'product')]:
        directory = PRODUCT / partition / 'etc/selinux'
        policy = directory / (kind + '_sepolicy.cil')
        context = directory / (kind + '_file_contexts')
        assert policy.is_file() and context.is_file(), directory
        cils.append(policy)
        contexts.append(context)
        mapping = directory / 'mapping' / (version + '.cil')
        if mapping.exists():
            cils.append(mapping)
        inputs.extend(p for p in directory.rglob('*') if p.is_file())
    cils.extend(vendor / name for name in ['plat_pub_versioned.cil', 'vendor_sepolicy.cil'])
    battery_genfs = '(genfscon sysfs "/devices/platform/battery-power/power_supply" (u object_r sysfs_batteryinfo ((s0) (s0))))'
    assert (vendor / 'vendor_sepolicy.cil').read_text().splitlines().count(battery_genfs) == 1
    contexts.append(vendor / 'vendor_file_contexts')
    inputs.extend(p for p in vendor.rglob('*') if p.is_file())
    binary = OUT / 'policy'
    combined_contexts = OUT / 'file_contexts'
    combined_contexts.write_text('\n'.join(p.read_text() for p in contexts))
    commands = [
        [TOOLS / 'secilc', '-m', '-M', 'true', '-G', '-c', '30', *cils,
         '-o', binary, '-f', '/dev/null'],
        [TOOLS / 'checkfc', binary, combined_contexts],
    ]
    for name, flag in [('property', '-p'), ('service', '-s'), ('hwservice', '-l')]:
        commands.append([TOOLS / 'checkfc', flag, '-e', binary,
                         vendor / ('vendor_' + name + '_contexts')])
    for index, command in enumerate(commands):
        result = subprocess.run([str(a) for a in command], capture_output=True, text=True, timeout=180)
        (OUT / f'check-{index}.log').write_text(result.stdout + result.stderr)
        assert result.returncode == 0, (index, result.stdout[-2000:], result.stderr[-2000:])
        inputs.append(OUT / f'check-{index}.log')
    inputs.extend([TOOLS / 'secilc', TOOLS / 'checkfc', combined_contexts, binary])
    report = {
        'status': 'matching_ack_policy_bundle_linked_with_neverallows_not_image_tested',
        'neverallows_disabled': False,
        'requires_insecure_execmem_for_swiftshader': True,
        'phh_legacy_policy_included': False,
        'policy_version': version,
        'commands': [[str(a.relative_to(ROOT)) if isinstance(a, Path) else a for a in c]
                     for c in commands],
        'inputs': {str(p.relative_to(ROOT)): sha(p) for p in sorted(set(inputs))},
        'actual_system_image_checked': False,
        'hardware_tested': False,
        'battery_power_supply_genfs_label_verified': True,
    }
    (ROOT / 'reports/kernel-ack-graphics-policy.json').write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_GRAPHICS_POLICY_BUNDLE_VERIFIED', version, flush=True)


if __name__ == '__main__':
    main()
