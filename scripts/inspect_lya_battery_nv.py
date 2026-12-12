#!/usr/bin/env python3
"""Interpret only the three captured battery NV records using the 4.9 layout.

This is an offline parser. It never accesses the phone or opens an NV device.
The fixed reader's output is kept under ignored work/, not a full NV dump.
"""
import hashlib
import json
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    raw_path = ROOT / 'work/touch-battery-reference/battery-nv-records.bin'
    raw = raw_path.read_bytes()
    report_path = ROOT / 'reports/lya-battery-nv-reference.json'
    # Preserve the actual capture's metadata; parsing does not establish another
    # device read, argument-gate invocation or newer calibration observation.
    capture = json.loads(report_path.read_text())
    assert capture['raw_sha256'] == sha(raw_path) and len(raw) == 384
    assert capture['arg_gate_rejected'] and not capture['nv_writes_requested']
    source = ROOT / 'work/kernel-screen-log/kernel/source/drivers/power/hisi/coul/hisi_coul_core.h'
    text = source.read_text()
    assert re.search(r'#define MAX_TEMPS\s+10\b', text)
    assert re.search(r'#define MAX_RECORDS_CNT\s+5\b', text)
    records = []
    for index, (number, name) in enumerate(((316,'HICOUL'),(317,'BATCALI'),(392,'HWCOUL'))):
        row = raw[index*128:(index+1)*128]
        status, operation, item = struct.unpack_from('<iII', row)
        assert operation == 1 and item == number and row[12:20].rstrip(b'\0').decode() == name
        size = struct.unpack_from('<I', row, 20)[0]
        assert 0 <= size <= 104
        result = {'number': number, 'name': name, 'status': status, 'valid_size': size}
        data = row[24:]
        if status == 0:
            if number == 316:
                assert size >= 96
                result.update(fields=dict(zip(('charge_cycles_hundredths','v_offset_a','v_offset_b',
                                               'c_offset_a','c_offset_b','limit_fcc_uah'),struct.unpack_from('<6i',data))),
                              temperature_points_c=list(struct.unpack_from('<10h',data,24)),
                              learned_fcc_mah=list(struct.unpack_from('<10h',data,44)),
                              qmax_mah=struct.unpack_from('<h',data,90)[0],
                              report_full_fcc_real_uah=struct.unpack_from('<i',data,92)[0])
            elif number == 317:
                assert size >= 20
                result['fields'] = dict(zip(('v_offset_a','v_offset_b','c_offset_a','c_offset_b','c_chip_temp'),
                                            struct.unpack_from('<5i',data)))
            else:
                assert size >= 44
                result.update(charge_cycles_hundredths=struct.unpack_from('<i',data)[0],
                              temperature_points_c=list(struct.unpack_from('<10h',data,4)),
                              learned_fcc_mah=list(struct.unpack_from('<10h',data,24)))
        records.append(result)
    sysfs = ROOT / 'work/touch-battery-reference/coul-calibration.txt'
    mapping = {'v_offset_a':'pl_v_offset_a','v_offset_b':'pl_v_offset_b',
               'c_offset_a':'pl_c_offset_a','c_offset_b':'pl_c_offset_b'}
    for key, attr in mapping.items():
        value = int(re.search('ATTR:' + attr + r'\s+(-?\d+)',sysfs.read_text()).group(1))
        assert records[0]['fields'][key] == records[1]['fields'][key] == value
    capture.update(records=records,calibration_matches_independent_reference_sysfs=True,
                   raw_path=str(raw_path.relative_to(ROOT)),
                   zero_learned_fcc_arrays_are_not_a_valid_learned_curve=True,
                   units_note='limit_fcc and report_full_fcc_real are uAh; real_fcc arrays and qmax are mAh.',
                   interpretation_inputs={str(p.relative_to(ROOT)):sha(p) for p in
                                          (Path(__file__).resolve(),source,sysfs)})
    report_path.write_text(json.dumps(capture,indent=2)+'\n')
    print('BATTERY_NV_CALIBRATION_VERIFIED: four calibration coefficients match independent sysfs; limit_fcc_uAh='+str(records[0]['fields']['limit_fcc_uah']))


if __name__=='__main__':
    main()
