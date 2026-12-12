#!/usr/bin/env python3
"""Capture only the fixed three battery NV records from verified reference Android."""
from lya_local import REFERENCE_SERIAL
import argparse
import base64
import datetime
import hashlib
import json
from pathlib import Path
import struct
import subprocess

ROOT=Path(__file__).resolve().parents[1]
SERIAL=REFERENCE_SERIAL
HELPER_SHA='f8cb4b6d6a6db2e475308d92bd3552194312e021ca7b9408677fcd2520488387'
KERNEL_SHA='8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK_SHA='47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
RECORDS = ((316, b'HICOUL'), (317, b'BATCALI'), (392, b'HWCOUL'))


def decode_records(raw):
    if len(raw) != 128 * len(RECORDS):
        raise ValueError('Invalid battery NV capture length')
    records = []
    for i, (number, name) in enumerate(RECORDS):
        row = raw[i * 128:(i + 1) * 128]
        status, op, found, label, size = struct.unpack_from('<iII8sI', row)
        if (status, op, found, label.rstrip(b'\0'), size) != (0, 1, number, name, 104):
            raise ValueError(f'Invalid battery NV record {number}')
        records.append(dict(number=number, status=status, valid_size=size))
    fields = dict(zip(('cycles_hundredths', 'v_gain', 'v_offset', 'c_gain', 'c_offset', 'limit_fcc_uah'),
                      struct.unpack_from('<6i', raw, 24)))
    if struct.unpack_from('<4i', raw, 152) != tuple(fields[k] for k in ('v_gain', 'v_offset', 'c_gain', 'c_offset')):
        raise ValueError('The two battery calibration records disagree')
    return {'records': records, 'fields': fields,
            'learned_temperatures_c': list(struct.unpack_from('<10h', raw, 48)),
            'learned_fcc_mah': list(struct.unpack_from('<10h', raw, 68))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--adb-serial',default=SERIAL,
                        help='Transport for the verified stock handset, including a Wi-Fi ADB endpoint')
    args=parser.parse_args();out=args.output.resolve()
    assert out.is_relative_to(ROOT/'work') and not out.exists(),'Use a new immutable capture directory'
    helper=ROOT/'work/touch-battery-port/nv-reader/coul-nv-read'
    assert hashlib.sha256(helper.read_bytes()).hexdigest()==HELPER_SHA
    script=f'''set -e
[ "$(id -u)" = 0 ]
[ "$(getprop ro.serialno)" = {SERIAL} ]
[ "$(getprop ro.build.version.sdk)" = 28 ]
[ "$(getprop sys.boot_completed)" = 1 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {KERNEL_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {RAMDISK_SHA} ]
[ "$(sha256sum /data/local/tmp/lya-coul-nv-read | cut -d ' ' -f 1)" = {HELPER_SHA} ]
cat /proc/sys/kernel/random/boot_id
/data/local/tmp/lya-coul-nv-read | base64
'''
    p=subprocess.run(['adb','-s',args.adb_serial,'shell','-T','su','-c','sh'],input=script,
                     capture_output=True,text=True,timeout=60)
    assert p.returncode==0,p.stdout+p.stderr
    lines=p.stdout.splitlines();boot=lines[0];assert len(boot)==36 and boot.count('-')==4
    raw=base64.b64decode(''.join(lines[1:]),validate=True)
    decoded=decode_records(raw)
    out.mkdir(parents=True)
    (out/'battery-nv-records.bin').write_bytes(raw);(out/'capture.sh').write_text(script)
    metadata={'status':'fixed_three_battery_records_from_hash_verified_reference_android',
              'boot_id':boot,'serial':SERIAL,'adb_serial':args.adb_serial,
              'captured_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'reference_kernel_sha256':KERNEL_SHA,'reference_ramdisk_sha256':RAMDISK_SHA,
              'helper_sha256':HELPER_SHA,'raw_path':str((out/'battery-nv-records.bin').relative_to(ROOT)),
              'raw_sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),**decoded,
              'nv_writes_requested':False,'stderr':p.stderr,
              'producer_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    (out/'capture.json').write_text(json.dumps(metadata,indent=2)+'\n')
    print('BATTERY_STATE_CAPTURED',str((out/'capture.json').relative_to(ROOT)),decoded['fields'])


if __name__=='__main__':
    main()
