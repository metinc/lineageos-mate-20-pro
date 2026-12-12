#!/usr/bin/env python3
"""Independently bind the rebind runtime to the exact linked board kernel.

This is a static candidate comparison, not a guest or physical USB test. Historical
kernel proofs retain their original runtime scope. No kernel sources are modified.
"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import subprocess
import sys

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT/'work/kernel-ack-6.18'
BASE = ROOT/'artifacts/kernel-ack-usb-no-lse-test-16fe0cae8d0f'
TARGET = WORK/'bazel-bin/devices/huawei/lya/lya_usb2_rebind'
SOURCE = WORK/'lya-kernel'
sys.path.insert(0, str(ROOT/'scripts'))
from prepare_ack_usb_startup_initramfs import read_archive, verify_entries


def sha(data):
    return hashlib.sha256(data).hexdigest()


def need(value, message):
    if not value:
        raise ValueError(message)


def item(path):
    return {'path': str(path.relative_to(ROOT)), 'sha256': sha(path.read_bytes())}


def checked(record):
    path = ROOT/record['path']
    need(sha(path.read_bytes()) == record['sha256'], 'Changed input: '+str(path))
    return path


def newc_records(data):
    """Independent raw metadata comparison, including fields omitted by manifests."""
    read_archive(data)
    records, offset = [], 0
    while True:
        start = offset
        fields = [int(data[offset+6+n*8:offset+14+n*8], 16) for n in range(13)]
        name_start = offset+110
        name = data[name_start:name_start+fields[11]-1].decode()
        data_start = (name_start+fields[11]+3) & ~3
        data_end = data_start+fields[6]
        offset = (data_end+3) & ~3
        records.append((name, fields, data[start:offset], data[data_start:data_end]))
        if name == 'TRAILER!!!':
            return records, data[offset:]


def compare_archives(before, after, supervisor):
    old, oldpad = newc_records(before)
    new, newpad = newc_records(after)
    need(len(old) == len(new) == 58 and oldpad == newpad, 'Archive shape/padding changed')
    for a, b in zip(old, new):
        need(a[0] == b[0], 'Archive order changed')
        if a[0] != 'sbin/lya-usb-init':
            need(a == b, 'Unexpected archive change: '+a[0])
        else:
            fields = list(a[1])
            fields[6] = len(supervisor)
            need(b[1] == fields and b[3] == supervisor, 'Supervisor metadata/content differs')


def elf_facts(path, raw):
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        need(elf['e_machine'] == 'EM_AARCH64' and elf.elfclass == 64, 'Unexpected ELF')
        table = elf.get_section_by_name('.symtab')

        def symbol(name):
            found = table.get_symbol_by_name(name)
            need(found is not None and len(found) == 1, 'Missing/ambiguous symbol: '+name)
            return found[0]['st_value']

        def read(address, length):
            for section in elf.iter_sections():
                start, size = section['sh_addr'], section['sh_size']
                if section['sh_type'] != 'SHT_NOBITS' and start <= address and address+length <= start+size:
                    return section.data()[address-start:address-start+length]
            raise ValueError('ELF virtual range not file-backed')

        base = symbol('_text')
        allocated = []
        for section in elf.iter_sections():
            if not section['sh_flags'] & 2 or section['sh_type'] == 'SHT_NOBITS' or not section['sh_size']:
                continue
            start, size = section['sh_addr']-base, section['sh_size']
            need(0 <= start and start+size <= len(raw), 'Allocated section outside Image: '+section.name)
            need(raw[start:start+size] == section.data(), 'Image disagrees with ELF: '+section.name)
            allocated.append({'name': section.name, 'bytes': size, 'sha256': sha(section.data())})
        start = symbol('__initramfs_start')
        size = struct.unpack('<Q', read(symbol('__initramfs_size'), 8))[0]
        need(0 < size < len(raw), 'Invalid embedded initramfs size')
        cpio = read(start, size)
        dt = read(symbol('__dtb_kirin980_lya_usb2_begin'),
                  symbol('__dtb_kirin980_lya_usb2_end')-symbol('__dtb_kirin980_lya_usb2_begin'))
        config = gzip.decompress(read(symbol('kernel_config_data'),
                                     symbol('kernel_config_data_end')-symbol('kernel_config_data')))
        section = elf.get_section_by_name('.altinstructions')
        data, address = section.data(), section['sh_addr']
        need(len(data) % 12 == 0, 'Malformed alternatives')
        alternatives = []
        for offset in range(0, len(data), 12):
            original, target, capability, olen, alen = struct.unpack_from('<iiHBB', data, offset)
            alternatives.append({'original': address+offset+original, 'capability': capability & 0x7fff,
                                 'callback': bool(capability & 0x8000), 'length': olen})
        names = {s.name for s in table.iter_symbols()}
        need(not {'cpu_enable_cnp', 'has_useable_cnp'} & names, 'CnP activation callback still linked')
        return {'cpio': cpio, 'dtb': dt, 'config': config, 'allocated_sections': allocated,
                'alternatives': alternatives, 'cpio_address': hex(start), 'cpio_size': size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime-manifest', type=Path, required=True)
    parser.add_argument('--report', type=Path, default=ROOT/'reports/kernel-ack-usb2-rebind-compiled-tests.json')
    args = parser.parse_args()
    args.runtime_manifest = args.runtime_manifest.resolve()
    baseline = json.loads((BASE/'manifest.json').read_text())
    old_inputs = ROOT/baseline['input_pin_report']
    need(sha(old_inputs.read_bytes()) == baseline['input_pin_report_sha256'], 'Baseline pin report changed')
    inputs = json.loads(old_inputs.read_text())
    before_series_path = ROOT/inputs['source_snapshot']['directory']/'patches/kernel-ack/series.json'
    need(sha(before_series_path.read_bytes()) == baseline['series_sha256'] == inputs['series_sha256'],
         'Historical series changed')
    before_series = json.loads(before_series_path.read_text())
    series = json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
    need(series['patches'] == before_series['patches'] and len(series['patches']) == 20,
         'Kernel patch series changed')
    for patch in series['patches']:
        checked(patch)
    need(series['expected_files'] == before_series['expected_files'] == inputs['expected_files']
         and len(inputs['expected_files']) == 73, 'Expected kernel source set changed')
    for path, digest in inputs['expected_files'].items():
        need(sha((SOURCE/path).read_bytes()) == digest, 'Kernel source changed: '+path)
    need(series['copies'] == before_series['copies'], 'Hardware source-copy set changed')
    for path, digest in before_series['generated_files'].items():
        need(series['generated_files'][path] == digest and sha((SOURCE/path).read_bytes()) == digest,
             'Historical generated input changed')
    need(set(series['generated_files'])-set(before_series['generated_files']) == {'usr/lya-usb-rebind-initramfs.cpio'},
         'Unexpected generated kernel input')
    old_raw = checked(baseline['artifacts']['Image']).read_bytes()
    old_elf = checked(baseline['artifacts']['vmlinux'])
    oldfacts = elf_facts(old_elf, old_raw)
    raw = (TARGET/'Image').read_bytes()
    need(gzip.decompress((TARGET/'Image.gz').read_bytes()) == raw, 'Image.gz mismatch')
    facts = elf_facts(TARGET/'vmlinux', raw)
    config_path = WORK/'bazel-bin/devices/huawei/lya/lya_usb2_rebind_config/out_dir/.config'
    config = config_path.read_bytes()
    oldconfig = checked(baseline['artifacts']['kernel.config']).read_bytes()
    need(facts['config'] == config and oldfacts['config'] == oldconfig, 'Embedded/generated config mismatch')
    oldline = b'CONFIG_INITRAMFS_SOURCE="usr/lya-usb-startup-initramfs.cpio"'
    newline = b'CONFIG_INITRAMFS_SOURCE="usr/lya-usb-rebind-initramfs.cpio"'
    need(oldconfig.count(oldline) == config.count(newline) == 1 and config.replace(newline, oldline) == oldconfig,
         'Config delta exceeds INITRAMFS_SOURCE')
    for disabled in (b'# CONFIG_ARM64_CNP is not set', b'# CONFIG_ARM64_USE_LSE_ATOMICS is not set'):
        need(disabled in config.splitlines(), 'Unsafe config difference')
    need(not any(b'CONFIG_ARM64_LSE_ATOMICS' in line for line in config.splitlines()), 'Hidden LSE symbol reintroduced')
    caps = [line for line in (SOURCE/'arch/arm64/tools/cpucaps').read_text().splitlines()
            if line and not line.startswith('#')]
    lse = caps.index('HAS_LSE_ATOMICS')
    need(lse == 41 and not any(a['capability'] == lse for a in facts['alternatives']),
         'LSE capability alternative remains')
    need(facts['dtb'] == oldfacts['dtb'] == checked(baseline['artifacts']['embedded.dtb']).read_bytes(),
         'Hardware DT changed')
    runtime = json.loads(args.runtime_manifest.read_text())
    cpio = ROOT/runtime['cpio']
    need(sha(cpio.read_bytes()) == runtime['cpio_sha256'] == 'bc37bc6b9e4ea9a470517672fe22a14e5124431b3c3cae1e16ee2fe273eb959a'
         and facts['cpio'] == cpio.read_bytes() == (SOURCE/'usr/lya-usb-rebind-initramfs.cpio').read_bytes(),
         'Embedded CPIO differs from verified physical archive')
    need(series['generated_files']['usr/lya-usb-rebind-initramfs.cpio'] == runtime['cpio_sha256'],
         'Generated CPIO not bound by series')
    oldcpio = ROOT/baseline['runtime']['path']
    need(sha(oldcpio.read_bytes()) == baseline['runtime']['sha256'] and oldfacts['cpio'] == oldcpio.read_bytes(),
         'Historical embedded runtime differs')
    files = read_archive(facts['cpio'])
    verify_entries(files, runtime['entries'])
    need(len(files) == 57 and runtime['physical_device_allowed'] is True
         and runtime['contains_disposable_test_private_keys'] is False
         and runtime['dummy_test_only'] is False, 'Unexpected runtime scope')
    supervisor = files['sbin/lya-usb-init'][1]
    need(sha(supervisor) == runtime['supervisor']['sha256'] == '84dd545f6438b724ee374c3b350ebbe4b06e1a20bd3c09c563916a38a2f9694f',
         'Unexpected supervisor ELF')
    compare_archives(oldfacts['cpio'], facts['cpio'], supervisor)
    disassembly = subprocess.check_output(['llvm-objdump', '-d', '--disassemble-symbols=cpu_do_switch_mm',
                                           str(TARGET/'vmlinux')], text=True)
    instructions = re.findall(r'^[ \t]*[0-9a-f]+:[ \t]+[0-9a-f]{8}[ \t]+(\S+)[ \t]*(.*)$', disassembly, re.M)
    sequence = [operands.split('_EL1')[0] if mnemonic == 'msr' else 'ISB'
                for mnemonic, operands in instructions if mnemonic in ('msr', 'isb')]
    need(sequence == ['TTBR0', 'ISB', 'TTBR1', 'ISB', 'TTBR0', 'ISB'], 'Legacy switch sequence changed')
    need(sum(m == 'bl' and '<lya_mm_iso_switch>' in o for m, o in instructions) == 2,
         'MM observation hooks changed')
    log_path = WORK/'usb2-rebind-build.log'
    need('Build completed successfully' in log_path.read_text(), 'Build did not finish')
    proof_dir = WORK/'usb2-rebind/compiled-tests'
    proof_dir.mkdir(parents=True, exist_ok=True)
    disassembly_path = proof_dir/'cpu_do_switch_mm.txt'
    disassembly_path.write_text(disassembly)
    checks = {name: True for name in (
        'source_manifest_73_unchanged', 'patches_20_unchanged', 'configuration_delta_only_initramfs_source',
        'embedded_config_matches_generated', 'cnp_disabled', 'lse_disabled',
        'all_kernel_lse_capability_alternatives_absent', 'embedded_cpio_exact',
        'exact_57_entry_delta_only_supervisor', 'all_other_cpio_raw_records_unchanged',
        'embedded_dtb_unchanged', 'image_agrees_with_elf_allocated_sections', 'gzip_matches_image',
        'legacy_switch_order_preserved', 'mm_observers_preserved')}
    report = {
        'status': 'passed_rebind_compiled_runtime_only',
        'scope': 'exact_candidate_elf_and_image_runtime_only_change',
        'test_sources': {str(Path(__file__).relative_to(ROOT)): sha(Path(__file__).read_bytes())},
        'baseline': {'manifest': item(BASE/'manifest.json'), 'input_pin_report': item(old_inputs),
                     'series': item(before_series_path), 'Image': item(BASE/'Image'), 'vmlinux': item(old_elf)},
        'compiled': {'Image': item(TARGET/'Image'), 'vmlinux': item(TARGET/'vmlinux'),
                     'config': item(config_path), 'build_log': item(log_path),
                     'disassembly': item(disassembly_path), 'actual_sequence': sequence,
                     'embedded_cpio_address': facts['cpio_address'], 'embedded_cpio_bytes': facts['cpio_size'],
                     'allocated_sections': facts['allocated_sections'],
                     'lse_capability': lse, 'alternative_entries': len(facts['alternatives']),
                     'lse_alternative_entries': 0},
        'runtime': {'manifest': item(args.runtime_manifest), 'cpio': item(cpio)},
        'source_hashes': inputs['expected_files'], 'patches': series['patches'], 'checks': checks,
        'no_device_actions': True,
        'limits': ['Static exact-candidate proof; no execution or real USB reconnect is claimed.',
                   'Historical no-LSE proofs retain their original embedded-runtime scope.',
                   'The separate 22-case board boot matrix and genuine dummy reconnect tests remain required.',
                   'Runtime replacement relocates some compiled references; this does not claim byte-identical kernel executable sections.']}
    args.report = args.report.resolve()
    need(not args.report.exists(), 'Refusing to overwrite an existing proof report')
    args.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'report': item(args.report), 'Image': item(TARGET/'Image'),
                      'vmlinux': item(TARGET/'vmlinux'), 'checks': len(checks)}, indent=2))


if __name__ == '__main__':
    main()
