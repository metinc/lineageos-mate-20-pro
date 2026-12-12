#!/usr/bin/env python3
"""Put the ACK entry renderer in the known-good 4.9 image's unused header page."""
import gzip
import hashlib
import json
import struct
import subprocess
from sync_ack_build import ROOT, WORK


def sha(data):
    return hashlib.sha256(data).hexdigest()


def main():
    work = WORK / 'entry-control'
    work.mkdir(exist_ok=True)
    src = WORK / 'lya-kernel/arch/arm64/kernel'
    tools = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin'
    original = (ROOT / 'artifacts/kernel-bpf-query-20261109/kernel.img').read_bytes()
    assert sha(original) == 'bada79b05371660434529fad61ca825bc063bf6f71b449371d40d6b03bd32e5c'
    size = struct.unpack_from('<I', original, 8)[0]
    raw = gzip.decompress(original[2048:2048 + size])
    insn = struct.unpack_from('<I', raw)[0]
    assert insn == 0x14784000 and raw[64:4096] == bytes(4032)
    resume = (insn & 0x3ffffff) * 4
    wrapper = work / 'wrapper.S'
    wrapper.write_text('#define CONFIG_HUAWEI_LYA_DIAG 1\n#include "lya-entry-text.h"\n'
                       '.text\n.global control_entry\ncontrol_entry:\n'
                       'lya_entry_checkpoint 0, "ACK ENTRY CONTROL - RESUME HUAWEI 4.9"\n'
                       # Only the 4.9 control holds for one timer second; ACK checkpoints do not.
                       'mrs x9, cntfrq_el0\nmrs x10, cntpct_el0\nadd x9, x9, x10\n'
                       '1: mrs x10, cntpct_el0\ncmp x10, x9\nb.lo 1b\nmsr nzcv, x18\n'
                       'b lya_resume\n')
    objects = []
    for source in [wrapper, src / 'lya-entry-text.S']:
        obj = work / (source.stem + '.o')
        subprocess.run([str(tools / 'clang'), '--target=aarch64-linux-gnu', '-I', str(src),
                        '-c', str(source), '-o', str(obj)], check=True)
        objects.append(str(obj))
    script = work / 'layout.lds'
    script.write_text('SECTIONS { . = 0x40; .text : { *(.text) *(.init.text) *(.init.rodata) } }\n')
    linked = work / 'control.elf'
    subprocess.run([str(tools / 'ld.lld'), '-T', str(script), '--defsym=lya_resume=' + str(resume),
                    # Mapped entry is never called in this MMU-off control.
                    '--defsym=__pi_lya_diag_idmap_ready=0',
                    '-e', 'control_entry', '-o', str(linked), *objects], check=True)
    blobpath = work / 'control.bin'
    subprocess.run([str(tools / 'llvm-objcopy'), '-O', 'binary', '-j', '.text', str(linked), str(blobpath)], check=True)
    blob = blobpath.read_bytes()
    assert 0 < len(blob) <= 4096 - 64
    changed = bytearray(raw)
    struct.pack_into('<I', changed, 0, 0x14000010)
    changed[64:64+len(blob)] = blob
    assert changed[4:64] == raw[4:64] and changed[64+len(blob):] == raw[64+len(blob):]
    packed = gzip.compress(changed, compresslevel=9, mtime=0)
    metadata = 0xf27000
    assert original[metadata:metadata+4] == b'AVB0' and len(packed) < metadata-2048
    image = bytearray(original)
    image[2048:metadata] = packed + bytes(metadata-2048-len(packed))
    struct.pack_into('<I', image, 8, len(packed))
    image[576:608] = hashlib.sha1(packed+struct.pack('<I',len(packed))+bytes(12)).digest()+bytes(12)
    assert len(image) == len(original) and image[metadata:] == original[metadata:]
    out = ROOT / 'artifacts' / ('kernel-ack-entry-control-' + sha(image)[:12])
    out.mkdir(exist_ok=True)
    for name, data in [('kernel.img', image), ('entry.bin', blob)]:
        path = out / name
        assert not path.exists() or path.read_bytes() == data
        path.write_bytes(data)
    report = {'status': 'prepared_not_device_tested', 'kernel_image': str((out/'kernel.img').relative_to(ROOT)),
              'kernel_sha256': sha(image), 'rollback_sha256': sha(original),
              'entry_blob_sha256': sha(blob), 'entry_blob_bytes': len(blob),
              'renderer_sha256': sha((src/'lya-entry-text.S').read_bytes()),
              'macro_sha256': sha((src/'lya-entry-text.h').read_bytes()),
              'font_sha256': sha((src/'lya-entry-font.inc').read_bytes()),
              'gzip_bytes': len(packed), 'raw_changed_ranges': [[0,4],[64,64+len(blob)]],
              'resume_offset': resume, 'original_kernel_body_preserved': True,
              'control_delay': 'One CNTFRQ_EL0/CNTPCT_EL0 second after entry text, before original kernel.',
              'limitations': ['Tests display entry gate on Huawei 4.9; does not validate ACK boot.']}
    text = json.dumps(report,indent=2)+'\n'
    (out/'manifest.json').write_text(text)
    (ROOT/'reports/kernel-ack-entry-control.json').write_text(text)
    print('ENTRY_CONTROL_PREPARED',out, len(blob), 'stub bytes')


if __name__ == '__main__':
    main()
