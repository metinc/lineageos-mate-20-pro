#!/usr/bin/env python3
"""AOSP ELF checks with Bionic's actual symbol-version lookup semantics.

The AOSP prebuilt checker requires exact textual version matches, whereas
linker_soinfo.cpp/check_symbol_version and linker.cpp/find_verdef_version_index
also resolve requested versions to VER_NDX_GLOBAL when the provider does not
define that version. All other upstream ELF checks remain enabled.
"""
import importlib.util
from pathlib import Path
import sys
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]


def metadata(path):
    with Path(path).open('rb') as stream:
        elf = ELFFile(stream)
        table = elf.get_section_by_name('.gnu.version')
        definitions = elf.get_section_by_name('.gnu.version_d')
        versions = {next(aux).name: entry['vd_ndx']
                    for entry, aux in definitions.iter_versions()} if definitions else {}
        symbols = {}
        for index, symbol in enumerate(elf.get_section_by_name('.dynsym').iter_symbols()):
            if symbol['st_shndx'] == 'SHN_UNDEF' or symbol['st_info']['bind'] not in ('STB_GLOBAL', 'STB_WEAK'):
                continue
            if symbol['st_other']['visibility'] not in ('STV_DEFAULT', 'STV_PROTECTED'):
                continue
            version = table.get_symbol(index)['ndx'] if table else 1
            if version == 'VER_NDX_GLOBAL':
                version = 1
            elif version == 'VER_NDX_LOCAL':
                version = 0
            assert isinstance(version, int), (path, version)
            symbols.setdefault(symbol.name, []).append(version)
        return {'has_table': table is not None, 'definitions': versions, 'symbols': symbols}


def matches(meta, name, requested):
    for definition in meta['symbols'].get(name, []):
        if not meta['has_table']:
            return True
        if not requested:
            if not definition & 0x8000:
                return True
        elif meta['definitions'].get(requested, 1) == definition & ~0x8000:
            return True
    return False


def main():
    assert '--allow-undefined-symbols' not in sys.argv
    upstream = ROOT / 'work/android/build/make/tools/check_elf_file.py'
    spec = importlib.util.spec_from_file_location('ack_upstream_elf', upstream)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    original = module.Checker._load_elf_file
    loaded = {}

    def load(checker, path, skip):
        result = original(checker, path, skip)
        loaded[id(result)] = metadata(path)
        return result

    def find(lib, name, version):
        return matches(loaded[id(lib)], name, version)

    module.Checker._load_elf_file = load
    module.Checker._find_symbol = staticmethod(find)
    module.main()


if __name__ == '__main__':
    main()
