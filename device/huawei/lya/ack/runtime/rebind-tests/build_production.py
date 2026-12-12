#!/usr/bin/env python3
"""Rebuild the production supervisor with the pinned recovery link environment."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import sys

from elftools.elf.elffile import ELFFile

HERE = Path(__file__).resolve().parent
ROOT = next(p for p in HERE.parents if (p/'scripts/prepare_ack_usb_initramfs.py').is_file())
sys.path.insert(0, str(ROOT/'scripts'))
import prepare_ack_usb_initramfs as original
from prepare_ack_recovery_runtime import elf_info

WORK = ROOT/'work/kernel-ack-6.18/usb-rebind-reproducible'
FROZEN = ROOT/'work/kernel-ack-6.18/usb-rebind-prototype'
FROZEN_SHA = '84dd545f6438b724ee374c3b350ebbe4b06e1a20bd3c09c563916a38a2f9694f'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def allocated_sections(path):
    elf = ELFFile(io.BytesIO(path.read_bytes()))
    return {s.name: (s['sh_type'], s['sh_flags'], s['sh_addr'], s['sh_size'], s.data())
            for s in elf.iter_sections() if s['sh_flags'] & 2}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--frozen-source-paths', action='store_true',
                        help='Read verified identical sources at original prototype paths to reproduce debug paths')
    args = parser.parse_args()
    runtime = HERE.parent
    if args.frozen_source_paths:
        runtime = FROZEN/'runtime'
        for name in ['init.cpp', 'rebind.h', 'properties.cpp', 'socket_filter.h']:
            frozen = (runtime/name).read_text()
            serial = original.NATIVE_SERIAL
            frozen = frozen.replace(f'"{serial}"', 'LYA_DIAGNOSTIC_SERIAL')
            frozen = frozen.replace(f'serial {serial}"', 'serial " LYA_DIAGNOSTIC_SERIAL')
            if frozen != (HERE.parent/name).read_text():
                raise ValueError('Frozen-path source differs from production: '+name)
    profile = 'frozen-source-paths' if args.frozen_source_paths else 'production-source-paths'
    directory = WORK/'build/production'/profile
    directory.mkdir(parents=True, exist_ok=True)
    original.RUNTIME = runtime
    original.WORKDIR = directory
    binary, _, commands, sources = original.compile_runtime(False)
    for source in [runtime/'rebind.h', Path(__file__), HERE.parent/'init.cpp', HERE.parent/'rebind.h']:
        sources[str(source.relative_to(ROOT))] = sha(source)
    frozen_binary = FROZEN/'build/production/init'
    if sha(frozen_binary) != FROZEN_SHA:
        raise ValueError('Frozen production ELF changed')
    same_allocated = allocated_sections(binary) == allocated_sections(frozen_binary)
    if not same_allocated:
        raise ValueError('Rebuilt loaded ELF sections differ from frozen production supervisor')
    if args.frozen_source_paths and sha(binary) != FROZEN_SHA:
        raise ValueError('Frozen debug paths did not reproduce exact production ELF')
    report = {'status': 'production_supervisor_rebuilt_loaded_sections_identical',
              'profile': profile, 'binary': str(binary.relative_to(ROOT)),
              'binary_sha256': sha(binary), 'elf_info': elf_info(binary),
              'source_hashes': sources, 'compile_commands': commands,
              'frozen_binary': str(frozen_binary.relative_to(ROOT)),
              'frozen_binary_sha256': FROZEN_SHA,
              'entire_elf_byte_identical': sha(binary) == FROZEN_SHA,
              'all_allocated_sections_byte_identical': same_allocated,
              'dummy_test_enabled': False, 'archive_created': False,
              'physical_device_used': False, 'private_keys_read': False,
              'limits': ['Absolute source paths in debug information may change the complete ELF hash.',
                         'Frozen-path mode reads existing verified identical inputs; writes stay in the new work directory.',
                         'The old physical builder expects the frozen ELF identity; a different full hash needs a new explicit manifest.']}
    output = directory/'report.json'
    output.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps({'status': report['status'], 'binary': report['binary'],
                      'sha256': report['binary_sha256'],
                      'entire_elf_byte_identical': report['entire_elf_byte_identical'],
                      'original_builder_input_unchanged': str(frozen_binary.relative_to(ROOT)),
                      'report': str(output.relative_to(ROOT))}, indent=2))


if __name__ == '__main__':
    main()
