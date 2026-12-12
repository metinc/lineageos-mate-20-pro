#!/usr/bin/env python3
"""Check one pinned EMUI 12 SMMU init instruction sequence without execution."""
import hashlib
import json
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'work/reference/huawei-emui12-142/kernel.raw'
SYMS = ROOT / 'work/reference/huawei-emui12-142/kernel.kallsyms'
REFERENCE = ROOT / 'reports/huawei-emui12-142-kernel-reference.json'
SOURCE = ROOT / 'work/kernel-4.14-review/source/include/linux/hisi/hisi_drmdriver.h'
REPORT = ROOT / 'reports/ack-emui12-dss-smmu-smc-analysis.json'
BASE = 0xffffff8008080000
SITE = 0xffffff80089b7884
TARGET = 0xffffff80093dfef0

def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def main():
    ref = json.loads(REFERENCE.read_text())
    assert sha(RAW) == ref['raw_sha256']
    symbols = SYMS.read_text()
    for line in ('ffffff8008080000 T _text',
                 'ffffff80089b7144 t hisi_dss_smmu_on.cfi',
                 'ffffff80093dfef0 t atfd_hisi_service_access_register_smc.cfi'):
        assert line in symbols
    with RAW.open('rb') as f:
        f.seek(SITE-BASE)
        words = struct.unpack('<8I', f.read(32))
        f.seek(TARGET-BASE)
        target_words = struct.unpack('<2I', f.read(8))
    # Immediate moves reconstruct x0=0xc500aa01, x1=0xabcde0,
    # x2=2, x3=0x55bbcce7; the following BL reaches the SMC stub.
    expected = (0x52954020,0x5299bc01,0x52999ce3,0x72b8a000,
                0x72a01561,0x321f03e2,0x72aab763,0x9428a194)
    assert words == expected
    branch = words[-1] & 0x03ffffff
    if branch & (1 << 25):
        branch -= 1 << 26
    assert SITE + 28 + branch * 4 == TARGET
    assert target_words == (0xd4000003, 0xd65f03c0)  # smc #0; ret
    source = SOURCE.read_text()
    assert 'DSS_SMMU_INIT = 0' in source
    result = {
        'status': 'pinned_binary_instruction_sequence_matches_smmu_init_smc_not_executed',
        'inputs': {str(p.relative_to(ROOT)): sha(p) for p in (RAW, SYMS, REFERENCE, SOURCE, Path(__file__).resolve())},
        'symbol_base': hex(BASE), 'init_symbol': 'hisi_dss_smmu_on.cfi',
        'call_site': hex(SITE+28), 'target_symbol': 'atfd_hisi_service_access_register_smc.cfi',
        'target': hex(TARGET), 'arguments': ['0xc500aa01', '0x00abcde0', '0x2', '0x55bbcce7'],
        'limitations': ['Kallsyms extraction warned about address encoding; instruction and branch alignment were independently checked, but runtime execution is not established.',
                        'The SMC return, firmware behavior, and safe use under ACK remain unknown.',
                        'The analysis does not establish a DMA completion signal.'],
        'hardware_tested': False,
    }
    REPORT.write_text(json.dumps(result, indent=2)+'\n')
    print('EMUI12_DSS_SMMU_SMC_INSTRUCTIONS_MATCHED')

if __name__ == '__main__':
    main()
