#!/usr/bin/env python3
"""Recheck pinned modern Huawei binary/source evidence, without device access."""
import hashlib
import json
from pathlib import Path
import re
import struct
import zlib

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    binary_report = ROOT / 'reports/huawei-emui12-142-kernel-reference.json'
    binary = json.loads(binary_report.read_text())
    image = Path(binary['image_path'])
    assert sha(image) == binary['image_sha256']
    data = image.read_bytes()
    assert data[:8] == b'ANDROID!'
    size = struct.unpack_from('<I', data, 8)[0]
    page = struct.unpack_from('<I', data, 36)[0]
    assert page == binary['gzip_offset'] == 2048
    raw = zlib.decompress(data[page:page + size], 31)
    assert hashlib.sha256(raw).hexdigest() == binary['raw_sha256']
    banner = re.search(rb'Linux version [^\0\n]+', raw).group().decode()
    assert banner == binary['linux_banner']
    config_at = raw.index(b'IKCFG_ST') + 8
    config = zlib.decompress(raw[config_at:], 31)
    assert hashlib.sha256(config).hexdigest() == binary['config']['sha256']
    assert b'CONFIG_SCSI_UFS_CANCER=y\n' in config
    for item in binary['binary_disassembly'].values():
        start = int(item['offset'], 16)
        code = raw[start:start + item['bytes']]
        assert hashlib.sha256(code).hexdigest() == item['sha256']
        assert sha(ROOT / item['disassembly_path']) == item['disassembly_sha256']
    for item in binary['specific_review_lead']['newer_binary_argument_evidence']:
        offset = int(item['image_offset'], 16)
        assert struct.unpack_from('<I', raw, offset)[0] == int(item['instruction_word'], 16)

    source_report = ROOT / 'reports/huawei-harmony4-ufs-reference.json'
    source = json.loads(source_report.read_text())
    base = ROOT / 'work/reference/huawei-lya-harmony4'
    assert sha(base / 'source-archive.download') == source['download']['sha256']
    assert source['download']['catalog_record']['fileVersion'] == 'HarmonyOS4.0.0'
    for name, identity in source['selected_files'].items():
        path = base / 'selected' / name
        assert path.stat().st_size == identity['bytes'], name
        assert sha(path) == identity['sha256'], name
    kernel = base / 'selected/Code_Opensource/kernel'
    makefile = (kernel / 'Makefile').read_text()
    version = '.'.join(re.search(r'^' + key + r'\s*=\s*(\d+)', makefile, re.M).group(1)
                       for key in ('VERSION', 'PATCHLEVEL', 'SUBLEVEL'))
    assert version == source['version'] == '4.14.116'
    cancer = (kernel / 'drivers/scsi/ufs/ufs-cancer.c').read_text()
    assert 'PA_ADAPTAFTERLRSTINPA_INIT, 0x0), 0x3' in cancer
    assert 'const int ufs_refclk_val = 0;' in cancer
    usb = json.loads((ROOT / 'reports/huawei-harmony4-usb-reference.json').read_text())
    assert usb['archive_sha256'] == source['download']['sha256']
    for key in ('source', 'ack'):
        assert sha(ROOT / usb[key]['path']) == usb[key]['sha256']
    assert 'usb3_sc_misc_reg_clrbit(12, 0x60c);' in (ROOT / usb['source']['path']).read_text()
    assert 'lya_u2_update(s, LYA_U2_SC, 0x60c, BIT(12), 0)' in (ROOT / usb['ack']['path']).read_text()
    print('HUAWEI_MODERN_REFERENCES_VERIFIED: EMUI12 binary/config, Harmony4 source, '
          'UFS argument evidence and USB power policy; no hardware-fix claim')


if __name__ == '__main__':
    main()
