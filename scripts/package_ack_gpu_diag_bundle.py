#!/usr/bin/env python3
"""Create a deterministic staging archive from the verified GPU test bundle."""
from pathlib import Path
import argparse
import gzip
import hashlib
import json
import tarfile

ROOT=Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--joint',action='store_true',help='Package the two-frame GPU/KMS diagnostic')
    group.add_argument('--recycle',action='store_true',help='Package the two-buffer recycle diagnostic')
    args=parser.parse_args();version='v3' if args.recycle else ('v2' if args.joint else 'v1')
    report_path=ROOT/'reports'/('ack-gpu-diag-bundle-'+version+'.json')
    report=json.loads(report_path.read_text())
    bundle=ROOT/report['path'];manifest=bundle/'manifest.json'
    assert sha(manifest)==report['manifest_sha256']
    files=json.loads(manifest.read_text())['files']
    assert len(files)==report['files']
    archive=bundle.parent/('gpu-diag-bundle-'+version+'.tar.gz')
    assert not archive.exists(),f'inspect existing archive before replacing {archive}'
    expected=set(files)|{'manifest.json'}
    actual={str(p.relative_to(bundle)) for p in bundle.rglob('*') if p.is_file() or p.is_symlink()}
    assert actual==expected
    with archive.open('xb') as output:
        with gzip.GzipFile(fileobj=output,mode='wb',compresslevel=4,mtime=0,filename='') as compressed:
            with tarfile.open(fileobj=compressed,mode='w',format=tarfile.USTAR_FORMAT) as tar:
                for name in sorted(expected):
                    path=bundle/name
                    assert not path.is_symlink() and path.is_file()
                    assert not name.startswith('/') and '..' not in Path(name).parts
                    if name in files:
                        assert path.stat().st_size==files[name]['bytes'] and sha(path)==files[name]['sha256'],name
                    info=tarfile.TarInfo(name);info.size=path.stat().st_size
                    info.mode=0o755 if name.startswith('bin/') else 0o644
                    info.uid=info.gid=0;info.mtime=0
                    with path.open('rb') as source:tar.addfile(info,source)
    report['archive']={'path':str(archive.relative_to(ROOT)),'sha256':sha(archive),'bytes':archive.stat().st_size}
    report_path.write_text(json.dumps(report,indent=2)+'\n')
    print('Packaged verified diagnostic archive:',report['archive'])


if __name__=='__main__':
    main()
