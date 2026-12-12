#!/usr/bin/env python3
"""Decode the pinned stock Image's kallsyms without changing device settings.

This Huawei build aligns kallsyms labels to 256 bytes. Relative offsets remain
usable offline even though the base pointer is populated by a boot relocation.
"""
import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def analyze():
    raw = (ROOT / 'work/kernel-visual-diag/stock-Image').read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert digest == '98594e2ef631baee3d84968ab6a6ad31f539439901f103100175a67eb228b5d2'
    count_at = 0x17ba400
    count = struct.unpack_from('<Q', raw, count_at)[0]
    assert count == 167583
    offsets_at = ((count_at - 256) - count * 4) & ~255
    offsets = struct.unpack_from('<' + str(count) + 'I', raw, offsets_at)
    assert offsets[:4] == (0, 0, 4096, 4096)
    assert all(a <= b for a, b in zip(offsets, offsets[1:]))
    names_at = count_at + 256
    pos = names_at
    compressed, markers = [], []
    for i in range(count):
        if not i % 256:
            markers.append(pos - names_at)
        length = raw[pos]
        assert length
        compressed.append(raw[pos + 1:pos + 1 + length])
        pos += length + 1
    markers_at = (pos + 255) & ~255
    assert struct.unpack_from('<' + str(len(markers)) + 'Q', raw, markers_at) == tuple(markers)
    tokens_at = (markers_at + len(markers) * 8 + 255) & ~255
    pos = tokens_at
    tokens, indices = [], []
    for _ in range(256):
        indices.append(pos - tokens_at)
        end = raw.index(0, pos)
        tokens.append(raw[pos:end])
        pos = end + 1
    indices_at = (pos + 255) & ~255
    assert struct.unpack_from('<256H', raw, indices_at) == tuple(indices)
    names = [b''.join(tokens[token] for token in item).decode('ascii') for item in compressed]
    proc = ROOT / 'work/kernel-visual-diag/stock-kallsyms-72419e90.txt'
    visible = [line.split()[1] + line.split()[2]
               for line in proc.read_text().splitlines() if '[' not in line]
    assert [name for name in names if name[1:] not in
            ('commit_creds', 'prepare_kernel_cred')] == visible
    symbols = {name[1:]: offset for name, offset in zip(names, offsets)}
    assert symbols['stext'] == 0x1ea0000
    assert symbols['__primary_switch'] == 0x146f2c4
    selected = ('_text', 'stext', '__primary_switched', '__primary_switch',
                'start_kernel', 'setup_arch', 'early_fixmap_init',
                'early_ioremap_init', 'early_ioremap', 'early_iounmap',
                '__early_ioremap', 'early_ioremap_setup')
    report = {
        'status': 'decoded_and_matched_live_symbol_names', 'stock_raw_sha256': digest,
        'symbols': count, 'visible_symbols_matched': len(visible),
        'known_hidden_names_excluded_from_live_comparison': ['commit_creds', 'prepare_kernel_cred'],
        'layout_offsets': {'offsets': hex(offsets_at), 'count': hex(count_at),
                           'names': hex(names_at), 'markers': hex(markers_at),
                           'tokens': hex(tokens_at), 'token_indices': hex(indices_at)},
        'selected_image_offsets': {name: hex(symbols[name]) for name in selected},
        'limitations': 'Image-relative offsets only; no runtime address disclosure or device configuration changes.',
    }
    (ROOT / 'reports/kernel-stock-boot-symbols.json').write_text(json.dumps(report, indent=2) + '\n')
    (ROOT / 'work/kernel-visual-diag/stock-offset-symbols.txt').write_text(
        ''.join(f'{offset:08x} {name[0]} {name[1:]}\n' for offset, name in zip(offsets, names)))
    return report


if __name__ == '__main__':
    print(json.dumps(analyze(), indent=2))
