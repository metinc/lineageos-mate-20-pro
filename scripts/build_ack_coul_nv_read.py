#!/usr/bin/env python3
"""Build the fixed, read-only reference-kernel battery NV reader."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    work = ROOT / 'work/touch-battery-port/nv-reader'; work.mkdir(parents=True, exist_ok=True)
    source = ROOT / 'device/huawei/lya/ack/battery/lya-coul-nv-read.S'
    compiler = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
    binary = work / 'coul-nv-read'
    command = [str(compiler), '--target=aarch64-linux-android', '-nostdlib', '-static',
               '-fuse-ld=lld', '-Wl,-e,_start,--build-id=none', str(source), '-o', str(binary)]
    proc = subprocess.run(command, capture_output=True, text=True)
    (work / 'build.log').write_text(proc.stdout + proc.stderr)
    assert proc.returncode == 0, proc.stderr
    with binary.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_machine'] == 'EM_AARCH64' and elf.elfclass == 64
        assert not any(s['p_type'] == 'PT_INTERP' for s in elf.iter_segments())
        records = elf.get_section_by_name('.data').data()
        assert len(records) == 384
        for index, (number, name) in enumerate(((316,b'HICOUL'),(317,b'BATCALI'),(392,b'HWCOUL'))):
            record = records[index*128:(index+1)*128]
            status, operation, item = struct.unpack_from('<3I', record)
            assert status == 0 and operation == 1 and item == number
            assert record[12:20].rstrip(b'\0') == name
            assert struct.unpack_from('<I',record,20)[0] == 104
            assert record[24:] == bytes(104)
    interface = ROOT / 'work/kernel-screen-log/kernel/source/include/linux/mtd/hisi_nve_interface.h'
    text = interface.read_text()
    assert '#define NV_READ 1' in text and "_IOWR('M', 25, struct hisi_nve_info_user)" in text
    report = {'status':'fixed_battery_nv_readonly_helper_built_not_device_tested',
              'binary':{'path':str(binary.relative_to(ROOT)),'sha256':sha(binary)},
              'ioctl':'0xc07c4d19', 'operation':1, 'open_flags':'O_RDONLY|O_CLOEXEC',
              'items':[316,317,392], 'output_bytes':384, 'arbitrary_item_or_write_interface':False,
              'command':command, 'inputs':{str(p.relative_to(ROOT)):sha(p) for p in
                                         (Path(__file__).resolve(), source, compiler, interface)}}
    (ROOT/'reports/kernel-ack-coul-nv-reader-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print('COUL_NV_READ_HELPER_BUILT',report['binary'])


if __name__=='__main__':
    main()
