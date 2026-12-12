#!/usr/bin/env python3
"""Create the reviewed opt-in Huawei VLE EROFS overlay from pristine ACK files."""
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'work/kernel-ack-6.18'
PATCH = ROOT/'patches/kernel-ack/erofs/0001-huawei-vle-opt-in.patch'
HEADER = ROOT/'device/huawei/lya/ack/erofs/huawei-vle.h'
FILES = ('fs/erofs/internal.h', 'fs/erofs/super.c', 'fs/erofs/zmap.c')


def prepare():
    work = BASE/'erofs-port'
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        tmp = Path(tmp)
        for name in FILES:
            dst = tmp/name
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(BASE/'common'/name, dst)
        subprocess.run(['git','apply','--check',str(PATCH)],cwd=tmp,check=True)
        subprocess.run(['git','apply',str(PATCH)],cwd=tmp,check=True)
        result = {name:(tmp/name).read_bytes() for name in FILES}
    result['fs/erofs/huawei-vle.h'] = HEADER.read_bytes()
    return result, [Path(__file__), PATCH, HEADER]


if __name__ == '__main__':
    overlay, _ = prepare()
    print('EROFS_HUAWEI_VLE_OVERLAY_VALID',len(overlay),'files')
