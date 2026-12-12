#!/usr/bin/env python3
"""Prepare a private arm64 EMUI 9 renderer with a 16 MiB executable heap for R52."""
import argparse
import hashlib
from pathlib import Path
import struct


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock', type=Path)
    parser.add_argument('output', type=Path, help='New renderer file')
    args = parser.parse_args()
    renderer = bytearray(args.stock.read_bytes())
    if hashlib.sha256(renderer).hexdigest() != 'b345fc1c9d3bd36f9a784198e483315214e813ba5abc994c9ab9def853599fae':
        parser.error('Expected the arm64 GPU renderer from LYA-L29 9.1.0.358')

    # Keep the single-allocation check and the initial heap reservation in sync.
    # The allocator records the resulting extent for subsequent suballocations.
    edits = (
        (0x452F8C, 0x72A04009, 0x72A02009),  # Maximum request + 1 in w9
        (0x452FD4, 0x320703F8, 0x320803F8),  # Reservation in w24
    )
    for offset, original, replacement in edits:
        if struct.unpack_from('<I', renderer, offset)[0] != original:
            parser.error(f'Unexpected allocator instruction at {offset:#x}')
        struct.pack_into('<I', renderer, offset, replacement)
    with args.output.open('xb') as output:
        output.write(renderer)


if __name__ == '__main__':
    main()
