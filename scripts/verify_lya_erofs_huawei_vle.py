#!/usr/bin/env python3
"""Read stock Huawei vendor inodes and verify against the known policy file."""
import hashlib
import json
from pathlib import Path

from huawei_vendor_erofs import BLOCK, HuaweiVendor

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'work/kernel-ack-6.18/erofs-policy'
IMAGE_SHA = 'f2d16c790f2e2d300847300b6f02893e1acdf7559efc5aeeda427d81cc976a43'
FILE_SHA = '21a551a71c85bb0cb4f58bf72685af5f555479433f24a4f33a2c45aff59cc142'
NID, SIZE = 5188224, 649171


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    image = WORK/'vendor-reference.img'
    assert sha(image) == IMAGE_SHA
    capture = json.loads((WORK/'capture.json').read_text())
    assert capture['sha256'] == IMAGE_SHA and capture['device_sha256_verified']
    assert FILE_SHA in (WORK/'reference-policy-files.txt').read_text()
    with image.open('rb') as stream:
        vendor = HuaweiVendor(stream)
        result, (index_offset, count, heads, samples) = vendor.read_inode(NID)
        pos = vendor.meta * BLOCK + NID * 32
    lib = vendor.lib
    assert len(result) == SIZE and hashlib.sha256(result).hexdigest() == FILE_SHA
    output = WORK/'plat_pub_versioned.cil'
    if output.exists():
        assert sha(output) == FILE_SHA
    output.write_bytes(result)
    sources = [ROOT/'work/kernel-reference-capture/kernel/source/fs/erofs'/name
               for name in ('erofs_fs.h','unzip_vle.c')]
    mapped_libraries = sorted({line.split()[-1] for line in Path('/proc/self/maps').read_text().splitlines()
                               if 'liblz4' in line and line.split()[-1].startswith('/')})
    report = {'status':'decoded_captured_huawei_vle_policy_matches_reference',
              'image':str(image.relative_to(ROOT)), 'image_sha256':IMAGE_SHA,
              'nid':NID, 'size':SIZE, 'inode_offset':pos, 'index_offset':index_offset,
              'type3_records':count, 'compressed_extents':len(heads), 'index_samples':samples,
              'output':str(output.relative_to(ROOT)), 'output_sha256':FILE_SHA,
              'matches_stock_kernel_file_sha256':True, 'builder_sha256':sha(Path(__file__)),
              'capture_evidence_hashes':{str(p.relative_to(ROOT)):sha(p) for p in
                  [WORK/'capture.json', WORK/'reference-policy-files.txt', WORK/'capture-stderr.txt', WORK/'fsck-reference.log']},
              'standard_host_reader':{'path':'work/out-gapps/host/linux-x86/bin/fsck.erofs',
                  'sha256':sha(ROOT/'work/out-gapps/host/linux-x86/bin/fsck.erofs'),
                  'result':'unknown type 3; raw captured image fails standard decoding'},
              'source_hashes':{str(p.relative_to(ROOT)):sha(p) for p in sources},
              'lz4_version':lib.LZ4_versionNumber(),
              'lz4_binaries':{p:sha(Path(p)) for p in mapped_libraries},
              'limits':['Only this captured compact inode with full 4KiB type-3 indexes is decoded.',
                        'No ACK kernel modification or device read-path fix is proved by this offline decoder.']}
    (ROOT/'reports/kernel-ack-erofs-huawei-vle-offline.json').write_text(json.dumps(report,indent=2)+'\n')
    print('HUAWEI_VLE_POLICY_DECODE_VERIFIED',FILE_SHA,'records',count,'extents',len(heads))


if __name__ == '__main__':
    main()
