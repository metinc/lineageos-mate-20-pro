#!/usr/bin/env python3
"""Extract the pinned Huawei PHY word array for the experimental ACK port."""
import hashlib
from pathlib import Path
import re
import struct

from prepare_lya_stock import PREPARED, UFS

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/kernel-screen-log/kernel/source/drivers/scsi/ufs/ufs_mphy_firmware.c'
OUTPUT = ROOT / 'work/kernel-ack-6.18/ufs-port/firmware-le16.bin'
SOURCE_SHA = '0cc8e3d6d7f86b317120b463ff73a51ee166a93ea725e38be3d9830c296dd0d6'
DATA_SHA = 'b9d5dfcde013fc1a63f0cf6594bdffa3347c0cbdef0d7cb4517307baf63d9b9e'


def extract_source():
    data = SOURCE.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA:
        raise ValueError('Huawei firmware source hash differs from reviewed input')
    match = re.search(r'uint16_t\s+phy_value\[\]\s*=\s*\{(.*?)\};', data.decode(), re.S)
    if not match:
        raise ValueError('firmware array missing')
    array = match.group(1)
    if not re.fullmatch(r'(?:\s*0x[0-9a-fA-F]{1,4}\s*,)+\s*', array):
        raise ValueError('unexpected firmware array content')
    words = [int(value, 16) for value in re.findall(r'0x[0-9a-fA-F]+', array)]
    if len(words) != 6144:
        raise ValueError('unexpected firmware length')
    return struct.pack('<6144H', *words)


def main():
    stock = PREPARED / UFS
    encoded = stock.read_bytes() if stock.is_file() else extract_source()
    if hashlib.sha256(encoded).hexdigest() != DATA_SHA:
        raise ValueError('firmware word order or data changed')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT.exists() and OUTPUT.read_bytes() != encoded:
        raise ValueError('refusing to overwrite different extracted firmware')
    OUTPUT.write_bytes(encoded)
    print(f'{len(encoded) // 2} words; little-endian SHA-256 {DATA_SHA}')


if __name__ == '__main__':
    main()
