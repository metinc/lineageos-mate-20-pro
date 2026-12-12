#!/usr/bin/env python3
"""Read bounded ANR snapshots from the matching authenticated Android17 test boot."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

ROOT=Path(__file__).resolve().parents[1]
SERIAL='LYA-ACK-ANDROID17'

def capture(expected_boot_id,out):
    out=Path(out).resolve();assert out.is_relative_to(ROOT/'work')
    out.mkdir(parents=True,exist_ok=True)
    def adb(args):
        try:
            p=subprocess.run(['adb','-s',SERIAL,*args],capture_output=True,timeout=15)
            return p.stdout if p.returncode==0 else None
        except subprocess.TimeoutExpired:return None
    identity=adb(['shell','-T','id -u; cat /proc/sys/kernel/random/boot_id; getprop ro.build.version.sdk'])
    if identity is None or identity.decode().splitlines()!=['0',expected_boot_id,'37']:
        return {'status':'matching_root_android17_not_available'}
    prefix=['/system/bin/nsenter','-t','1','-m','--','/system/bin/toybox']
    listing=adb(['exec-out',*prefix,'ls','-1','/data/anr'])
    if listing is None:return {'status':'anr_directory_not_available'}
    entries=[]
    names=sorted(x for x in listing.decode().splitlines() if re.fullmatch(r'anr_[A-Za-z0-9_.-]+',x))[-6:]
    for name in names:
        remote='/data/anr/'+name
        before=adb(['exec-out',*prefix,'stat','-c','%s',remote])
        if before is None or not before.strip().isdigit():continue
        size=int(before)
        if not 0<size<=8*1024*1024:continue
        data=adb(['exec-out',*prefix,'cat',remote])
        after=adb(['exec-out',*prefix,'stat','-c','%s',remote])
        if data is None or len(data)>8*1024*1024:continue
        path=out/(name+'.txt');tmp=path.with_suffix('.tmp')
        if not path.exists() or hashlib.sha256(path.read_bytes()).digest()!=hashlib.sha256(data).digest():
            with tmp.open('wb') as stream:
                stream.write(data);stream.flush();os.fsync(stream.fileno())
            tmp.replace(path)
        entries.append({'path':str(path.relative_to(ROOT)),'bytes':len(data),
            'sha256':hashlib.sha256(data).hexdigest(),
            'source_size_stable':after is not None and after.strip()==before.strip() and len(data)==size,
            'end_marker_observed':bool(re.search(rb'----- end \d+ -----\s*\Z',data)),
            'font_frames':[line.decode(errors='replace') for line in data.splitlines()
                           if b'FontManagerService' in line][:30]})
    result={'status':'anr_snapshots_captured' if entries else 'no_anr_files',
        'boot_id':expected_boot_id,'captured_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'files':entries}
    p=out/'capture.json';tmp=p.with_suffix('.tmp')
    with tmp.open('w') as stream:
        stream.write(json.dumps(result,indent=2)+'\n');stream.flush();os.fsync(stream.fileno())
    tmp.replace(p)
    descriptor=os.open(out,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(descriptor)
    finally:os.close(descriptor)
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report',type=Path,required=True)
    parser.add_argument('--work-dir',type=Path,required=True)
    a=parser.parse_args();report=a.device_report.resolve();assert report.is_relative_to(ROOT/'reports')
    print(json.dumps(capture(json.loads(report.read_text())['boot_id'],a.work_dir),indent=2))
