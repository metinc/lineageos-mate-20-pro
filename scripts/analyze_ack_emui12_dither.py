#!/usr/bin/env python3
"""Verify pinned EMUI12 instructions for four newer dither controls, read-only."""
import hashlib,json,struct
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
RAW=ROOT/'work/reference/huawei-emui12-142/kernel.raw'
SYMS=ROOT/'work/reference/huawei-emui12-142/kernel.kallsyms'
BASE=0xffffff8008080000
# Independently disassembled AArch64 sequences: MOVZ/MOVK form the DPP
# address, then BFXIL or AND/ORR updates precisely the named low-bit field.
# MMIO load/store and barriers are included, not just matching constants.
SITES=[
    (0xffffff8008a2dfa8, 0x70200, 0x3f, 0x5, (1384136712, 1923088616, 1384120489, 2332558004, 3107979923, 3573759391, 705889256, 3489758582, 3389522184, 3036676104, 855643443, 3573759647, 3103785619)),
    (0xffffff8008a2e034, 0x70204, 0x1f, 0xb, (1384136840, 1923088616, 2332558004, 3107979923, 3573759391, 705889256, 1384120681, 3389522184, 3036676104, 855642419, 3573759647, 3103785619)),
    (0xffffff8008a2e618, 0x70230, 0x1, 0x1, (1384138248, 1923088616, 2332558003, 3107979880, 3573759391, 705168361, 838861076, 3389587752, 3036676104, 3573759647, 3103785588)),
    (0xffffff8008a2f398, 0x702a0, 0xf, 0x1, (1384141832, 1923088616, 2332558003, 3107979880, 3573759391, 705168361, 303852808, 3389587753, 3036676105, 838861076, 3573759647, 3103785588)),
]
def main():
    raw=RAW.read_bytes();syms=SYMS.read_text()
    assert hashlib.sha256(raw).hexdigest()=='5882bf506cddf951a45e38bff513dcd71bc23971923948525c4995e028b3de2c'
    assert 'ffffff8008080000 T _text' in syms
    assert 'ffffff8008a2ded0 t init_dither.cfi' in syms
    assert 'ffffff8008a2f73c t dpe_store_ct_csc_value.cfi' in syms
    fields=[]
    for site,off,mask,value,expected in SITES:
        words=struct.unpack('<'+'I'*len(expected),raw[site-BASE:site-BASE+4*len(expected)])
        assert words==expected
        assert 0xffffff8008a2ded0<=site<site+4*len(words)<=0xffffff8008a2f73c
        fields.append({'site':hex(site),'DSS_offset':hex(off),'mask':hex(mask),'value':hex(value),'instructions_sha256':hashlib.sha256(struct.pack('<'+'I'*len(words),*words)).hexdigest()})
    inputs={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (RAW,SYMS,Path(__file__))}
    report={'status':'four_EMUI12_dither_controls_match_HarmonyOS4_instructions_not_hardware_tested','inputs':inputs,'fields':fields,'limitations':['Extracted kallsyms warned about address encoding; exact MMIO addressing/mask/value instruction sequences independently corroborate these sites.','Binary/source correspondence beyond these four settings is not established. Hardware behavior requires the ACK device trial.']}
    (ROOT/'reports/ack-emui12-dither-analysis.json').write_text(json.dumps(report,indent=2)+'\n')
    print('EMUI12_DITHER_FOUR_NEWER_CONTROLS_INSTRUCTIONS_MATCHED')
if __name__=='__main__':main()
