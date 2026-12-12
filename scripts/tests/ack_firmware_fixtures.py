"""Explicit monitor-API fixtures, not a Huawei firmware emulator."""
import struct

BASE = 0x114f1000
SIZE = 0xf000
MAGIC = 0x6851895ba852fb79
CASES = ['valid', 'empty', 'single', 'boundary', 'counter_max', 'wrong_address',
         'wrong_size', 'bad_magic', 'bad_size', 'bad_capacity', 'bad_offset',
         'overlap_header', 'misaligned_offset', 'bad_extent']


def fixture(case):
    kind = case.removeprefix('firmware_')
    address, size = BASE, SIZE
    magic, count, capacity, offset = MAGIC, 5, 3, 512
    header_size = SIZE
    if kind == 'enable_rejected':
        address, size = (1 << 64) - 1, 0
    elif kind == 'wrong_address':
        address += 0x1000
    elif kind == 'wrong_size':
        size += 0x1000
    elif kind == 'bad_magic':
        magic = 0
    elif kind == 'empty':
        count = 0
    elif kind == 'single':
        capacity, count = 1, 1
    elif kind == 'boundary':
        capacity, count, offset = 1, 1, 0xde00
    elif kind == 'counter_max':
        count = (1 << 64) - 1
    elif kind == 'bad_size':
        header_size = 0x10000
    elif kind == 'bad_capacity':
        capacity = (1 << 64) - 1
    elif kind == 'bad_offset':
        offset = (1 << 64) - 512
    elif kind == 'overlap_header':
        offset = 0
    elif kind == 'misaligned_offset':
        offset = 513
    elif kind == 'bad_extent':
        offset, capacity = 0xde00, 2
    else:
        assert kind == 'valid', kind
    data = bytearray(SIZE)
    struct.pack_into('<6Q', data, 0, magic, count, header_size, capacity, offset, 0xe000)
    events = [
        (0x101, 0x478660, 0x99, 0x62300400, b'OLD EVENT\0TRAILING BYTES MUST NOT APPEAR'),
        (0x100, 0x478688, 0x88, 0x62300600,
         b'FIXTURE ONLY: register write report.\x01 Second line carries more text.\xff End.'),
        (0x201, 0x123456, 0x1122334455, 0x9600004f, b'FULL WIDTH DESCRIPTION ' * 12),
    ]
    valid = kind in ['valid', 'empty', 'single', 'boundary', 'counter_max']
    if valid:
        for i in range(capacity):
            typ, pc, va, esr, description = events[i]
            pos = offset + 512 * i
            struct.pack_into('<HHIQQQII', data, pos, typ, i, 0, pc, va, 0, esr, 0)
            data[pos+256:pos+512] = description[:256].ljust(256, b'\0')
    rows = {32: f'FW BUF>SIZE={address:016x}>{size:016x}'}
    if kind in ['enable_rejected', 'wrong_address', 'wrong_size']:
        rows[46] = 'FIRMWARE EVENT BUFFER UNAVAILABLE'
    else:
        rows[33] = f'FW MAGIC={magic:016x}'
        if kind != 'bad_magic':
            rows[43] = f'FW OFF>FOOT={offset:016x}>{0xe000:016x}'
            rows[44] = f'FW SIZE>CAP={header_size:016x}>{capacity:016x}'
        if not valid:
            rows[46] = 'FIRMWARE EVENT HEADER INVALID'
        else:
            rows[34] = f'FW EVENT COUNT={count:016x}'
            rows[46] = ('FIRMWARE EVENT BUFFER EMPTY' if count == 0
                        else 'FIRMWARE SNAPSHOT READ - HALTED')
            for n in range(min(2, count, capacity)):
                typ, pc, va, esr, description = events[(count-1-n) % capacity]
                row = 35 + n * 4
                rows[row] = f'EV TYPE>PC={typ:016x}>{pc:016x}'
                rows[row+1] = f'EV ESR>VA={esr:016x}>{va:016x}'
                text = ''.join(chr(c) if 32 <= c <= 126 else '.'
                               for c in description.split(b'\0')[0][:96])
                rows[row+2], rows[row+3] = text[:48], text[48:96]
    return bytes(data), {'address': address, 'size': size}, rows
