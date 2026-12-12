#!/usr/bin/env python3
"""Real ELF version fixtures cross-checked with the actual Bionic predicate."""
from pathlib import Path
import re
import subprocess
import tempfile
from check_ack_elf import ROOT, matches, metadata


def main():
    source = (ROOT / 'work/android/bionic/linker/linker_soinfo.cpp').read_text()
    function = re.search(r'static inline bool check_symbol_version\(.*?\n}', source, re.S).group()
    mapping = (ROOT / 'work/android/bionic/linker/linker.cpp').read_text()
    assert 'ElfW(Versym) result = kVersymGlobal;' in mapping
    with tempfile.TemporaryDirectory(prefix='ack-elf-test-', dir=ROOT / 'work') as temp:
        work = Path(temp)
        c = work / 'provider.c'
        c.write_text('int offered(void) { return 42; }\n')
        version = work / 'map'
        version.write_text('ACTUAL { global: offered; local: *; };\n')
        for name, args in [('global', []), ('versioned', ['-Wl,--version-script=' + str(version)])]:
            subprocess.run(['cc', '-shared', '-fPIC', str(c), *args, '-o', str(work / (name + '.so'))], check=True)
        plain = metadata(work / 'global.so')
        versioned = metadata(work / 'versioned.so')
        assert matches(plain, 'offered', 'REQUESTED')
        assert matches(plain, 'offered', '')
        assert not matches(plain, 'absent', 'REQUESTED')
        assert matches(versioned, 'offered', 'ACTUAL')
        assert matches(versioned, 'offered', '')
        assert not matches(versioned, 'offered', 'WRONG')
        assert not matches(versioned, 'absent', '')
        # Compile the real upstream predicate, then compare all lookup branches.
        harness = work / 'predicate.cpp'
        harness.write_text('#include <cstdint>\n#include <cstdio>\n'
            '#define ElfW(x) uint16_t\nconstexpr uint16_t kVersymNotNeeded=0;\n'
            'constexpr uint16_t kVersymHiddenBit=0x8000;\n' + function + '\n'
            'int main() { for(int table=0;table<2;table++) '
            'for(uint16_t def: {uint16_t(1),uint16_t(2),uint16_t(0x8002)}) '
            'for(uint16_t need=0;need<4;need++) '
            'printf("%d %u %u %d\\n", table, def, need, check_symbol_version(table ? &def : nullptr,0,need)); }\n')
        # The range-for initializer requires initializer_list, independent of Bionic.
        harness.write_text('#include <initializer_list>\n' + harness.read_text())
        subprocess.run(['c++', '-std=c++17', str(harness), '-o', str(work / 'predicate')], check=True)
        result = subprocess.run([str(work / 'predicate')], capture_output=True, text=True, check=True)
        count = 0
        for line in result.stdout.splitlines():
            table, definition, needed, expected = map(int, line.split())
            meta = {'has_table': bool(table), 'definitions': {'requested': needed}, 'symbols': {'symbol': [definition]}}
            assert matches(meta, 'symbol', 'requested' if needed else '') == bool(expected)
            count += 1
        assert count == 24
        print('ACK_ELF_VERSION_TESTS_PASSED: 7 real ELF cases and 24 actual Bionic predicate cases')


if __name__ == '__main__':
    main()
