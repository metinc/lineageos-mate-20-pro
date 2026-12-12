#!/usr/bin/env python3
"""Package single-program cgroup queries and jointly built modules; no device writes."""
from lya_local import ARCHIVE_ROOT
import datetime
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess

from elftools.elf.elffile import ELFFile
from prepare_kernel_boot_test import ramdisk_entries

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / 'work/kernel-screen-log/out'
SOURCE = ROOT / 'work/kernel-screen-log/kernel/source'
OUT = ROOT / 'artifacts/kernel-bpf-query-20261109'
WORK = ROOT / 'work/kernel-bpf-query/ramdisk-build'
STOCK = (ARCHIVE_ROOT / 'Mate20Pro-Backup-2026-11-06-USB-Repaired/run-20261106-203234/kernel.img')
OLD_RAMDISK = ROOT / 'artifacts/kernel-bpf-atomic-align-20261109/recovery_ramdisk.img'
MAGISKBOOT = ROOT / 'work/kernel-boot-test/tools/libmagiskboot.so'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_report(name):
    return json.loads((ROOT / 'reports' / name).read_text())


def main():
    build = read_report('kernel-bpf-query-build.json')
    tests = read_report('kernel-ufs-abi-after-tests.json')
    console = read_report('kernel-screen-console-host-tests.json')
    clock = read_report('kernel-bpf-boottime-host-tests.json')
    jit_tests = read_report('kernel-bpf-query-jit-regression.json')
    assert jit_tests['status'] == 'host_jit_checks_passed'
    for name, expected in jit_tests['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    hhee_tests = read_report('kernel-bpf-xadd-hhee-regression.json')
    assert hhee_tests['status'] == 'host_hhee_jit_checks_passed'
    for name, expected in hhee_tests['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    tailcall = read_report('kernel-bpf-xadd-tailcall-regression.json')
    assert tailcall['status'] == 'tailcall_execution_passed'
    for name, expected in tailcall['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    state = json.loads((ROOT / 'work/kernel-bpf-query/source-state.json').read_text())
    assert state['patch_roundtrip_verified']
    assert sha((ROOT / state['patch']).read_bytes()) == state['patch_sha256']
    assert sha((ROOT / state['parent_source_state']).read_bytes()) == state['parent_source_state_sha256']
    for name, expected in state['changed_source_hashes'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    xadd = read_report('kernel-bpf-xadd-host-tests.json')
    assert xadd['status'] == 'host_xadd_checks_passed'
    for name, expected in xadd['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    alignment = read_report('kernel-bpf-atomic-align-host-tests.json')
    assert alignment['status'] == 'atomic_alignment_host_checks_passed'
    for name, expected in alignment['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    assert xadd['executions'] > 0 and xadd['forced_retry_executions'] > 0
    for name, expected in state['preserved_feature_sources'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    host = read_report('kernel-bpf-query-adjust-room-regression.json')
    assert host['status'] == 'host_adjust_room_checks_passed'
    for name, expected in host['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    test_run = read_report('kernel-bpf-query-test-run-regression.json')
    assert test_run['status'] == 'host_test_run_checks_passed'
    for name, expected in test_run['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    head = read_report('kernel-bpf-query-change-head-regression.json')
    assert head['status'] == 'host_change_head_checks_passed'
    for name, expected in head['source_sha256'].items():
        assert sha((SOURCE / name).read_bytes()) == expected, name
    for report_name, expected_status in [('kernel-bpf-query-relative-regression.json','passed'),('kernel-bpf-query-boottime-regression.json','host_helper_and_dispatch_checks_passed')]:
        extra = read_report(report_name)
        assert extra['status'] == expected_status, (report_name,extra['status'])
        for name, expected in extra.get('source_sha256', {'net/core/filter.c':extra.get('filter_sha256'), 'include/uapi/linux/bpf.h':extra.get('header_sha256')}).items():
            assert sha((SOURCE / name).read_bytes()) == expected, name
    old_state = json.loads((ROOT / 'work/kernel-bpf-atomic-align/source-state.json').read_text())
    def inherited(v):
        if isinstance(v, str):
            v = json.loads((ROOT / v).read_text())
        result = inherited(v['parent_source_state']) if 'parent_source_state' in v else {}
        result.update(v.get('preserved_feature_sources', {}))
        result.update(v.get('changed_source_hashes', {}))
        if 'bpf_uapi_unchanged_sha256' in v:
            result['include/uapi/linux/bpf.h'] = v['bpf_uapi_unchanged_sha256']
        return result
    previous_sources = inherited(old_state)
    for name, expected in previous_sources.items():
        if name in state['changed_source_hashes']:
            assert state['before_source_hashes'][name] == expected, name
            assert sha((ROOT / 'work/kernel-bpf-query/before' / name).read_bytes()) == expected, name
        else:
            assert sha((SOURCE / name).read_bytes()) == expected, name
    for filename, status in [('kernel-bpf-query-host-tests.json', 'cgroup_query_host_checks_passed'),
                             ('kernel-bpf-query-object-regression.json', 'host_object_checks_passed')]:
        checked = read_report(filename)
        assert checked['status'] == status
        for name, digest in checked['source_sha256'].items():
            assert sha((SOURCE/name).read_bytes()) == digest, name
    assert state['configuration_delta'] == {}
    assert clock['status'] == 'host_helper_and_dispatch_checks_passed' and clock['patch_roundtrip_verified']
    parent = read_report('kernel-modem-phy-build.json')
    modules = read_report('kernel-bpf-query-modules.json')
    assert build['exit_code'] == build['module_staging']['exit_code'] == 0
    assert tests['status'] == 'callback_dispatch_passed' and tests['qemu_returncode'] == 0
    assert console['status'] == 'host_tests_passed'
    assert modules['status'] == 'signed_symbol_checks_passed' and not modules['errors']
    assert modules['certificate_in_kernel_image']
    for report in [read_report('kernel-ufs-native-build.json'), parent, build]:
        for name, expected in report['changed_source_hashes'].items():
            assert sha((SOURCE / name).read_bytes()) == expected, name
    for name, key in [('lya_screen_console.c', 'source_sha256'),
                      ('lya_screen_text.h', 'text_model_sha256'), ('lya_screen_font.h', 'font_sha256')]:
        assert sha((SOURCE / 'arch/arm64/kernel' / name).read_bytes()) == console[key]
    config = (BUILD / '.config').read_bytes()
    assert config == (ROOT / 'artifacts/kernel-bpf-atomic-align-20261109/.config').read_bytes()
    assert sha(config) == state['config_sha256']
    release = (BUILD / 'include/config/kernel.release').read_text().strip()
    assert release == '4.9.148-lya-diag-20261108+'
    # Confirm the actual linked table, not DWARF (which predates RANDSTRUCT).
    symbols = {line.split()[2]: int(line.split()[0], 16)
               for line in (BUILD / 'System.map').read_text().splitlines()}
    object_symbols = {name: symbols[name] for name in ['map_idr', 'prog_idr', 'htab_lru_map_alloc', 'bpf_lru_pop_free', 'bpf_jit_compile', 'bpf_int_jit_compile', 'bpf_prog_kallsyms_add', 'bpf_prog_kallsyms_del', 'bpf_jit_current', 'bpf_jit_limit', 'bpf_jit_kallsyms', 'hhee_lkm_text_update', 'bpf_prog_test_run_skb', 'bpf_skb_change_head', 'bpf_skb_adjust_room']}
    jit_disassembly = subprocess.check_output([
        str(ROOT / 'work/kernel-experimental/toolchain-review/bin/aarch64-linux-gnu-objdump'),
        '-dr', str(BUILD / 'arch/arm64/net/bpf_jit_comp.o')], text=True)
    hhee_calls = [line.strip() for line in jit_disassembly.splitlines()
                  if 'R_AARCH64_CALL26' in line and 'hhee_lkm_text_update' in line]
    assert len(hhee_calls) == 1, hhee_calls
    table = symbols['scsi_mq_ops']
    expected = {0: 'scsi_queue_rq', 8: 'scsi_timeout', 24: 'scsi_softirq_done',
                48: 'scsi_init_request', 56: 'scsi_exit_request'}
    with (BUILD / 'vmlinux').open('rb') as stream:
        elf = ELFFile(stream)
        relocations = {addr-table: addend & ((1 << 64)-1)
                       for addr, kind, addend in struct.iter_unpack('<QQq', elf.get_section_by_name('.rela').data())
                       if table <= addr < table+80}
    assert relocations == {offset: symbols[name] for offset, name in expected.items()}, relocations
    raw = (BUILD / 'arch/arm64/boot/Image').read_bytes()
    gz = (BUILD / 'arch/arm64/boot/Image.gz').read_bytes()
    assert gzip.decompress(gz) == raw and sha(raw) == modules['image_sha256']
    assert raw[56:60] == b'ARM\x64'
    original = STOCK.read_bytes()
    assert len(original) == 25165824 and sha(original) == '464ec8778cc6ea0736dafd82a38f1fc1096e56c544328b85b2ced91e61576bd6'
    metadata = 0xf27000
    assert original[:8] == b'ANDROID!' and original[metadata:metadata+4] == b'AVB0'
    assert 2048 + len(gz) < metadata
    kernel = bytearray(original)
    kernel[2048:metadata] = gz + bytes(metadata-2048-len(gz))
    struct.pack_into('<I', kernel, 8, len(gz))
    kernel[576:608] = hashlib.sha1(gz + struct.pack('<I', len(gz)) + bytes(12)).digest() + bytes(12)
    header = bytearray(kernel[:2048])
    header[8:12], header[576:608] = original[8:12], original[576:608]
    assert header == original[:2048] and kernel[metadata:] == original[metadata:]
    for name, expected in clock['source_sha256'].items():
        if name in ['include/uapi/linux/bpf.h', 'include/linux/bpf.h']:
            continue  # Pinned by this build; old helper enum separately checked.
        path = ROOT / 'work/kernel-bpf-test-run/before' / name if name == 'net/core/filter.c' else SOURCE / name
        assert sha(path.read_bytes()) == expected, name
    previous = OLD_RAMDISK.read_bytes()
    assert sha(previous) == '8ebb7b94c47344460619f3b9167540f277f1f3b16aa9e0f8a6f859973d55a7d6'
    assert sha(MAGISKBOOT.read_bytes()) == 'b5e3c57d26735efb4e37a058cf21e6b8c1db2cb1c832a7b1da0989cceb22cabe'
    assert not OUT.exists() and not WORK.exists(), 'Preserve existing artifact revisions'
    OUT.mkdir(); (OUT / 'modules').mkdir(); WORK.mkdir()
    (OUT / 'kernel.img').write_bytes(kernel)
    (OUT / 'Image.gz').write_bytes(gz)
    for name in ['vmlinux', 'System.map', 'Module.symvers', '.config']:
        shutil.copy2(BUILD / name, OUT / name)
    shutil.copy2(ROOT / 'artifacts/kernel-diag-20261108/module-signing.crt', OUT / 'module-signing.crt')
    subprocess.run([str(MAGISKBOOT), 'unpack', str(OLD_RAMDISK)], cwd=WORK, check=True)
    commands = []
    changed = {}
    previous_entries = ramdisk_entries(previous)
    for name, entry in modules['modules'].items():
        data = Path(entry['path']).read_bytes()
        assert sha(data) == entry['sha256'] and entry['vermagic'].startswith(release+' ')
        path = OUT / 'modules' / name
        path.write_bytes(data)
        member = 'overlay.d/sbin/lya-candidate-' + name
        if previous_entries[member][1] != data:
            changed[member] = sha(data)
        commands.append(f'add 0644 {member} {path}')
    subprocess.run([str(MAGISKBOOT), 'cpio', str(WORK/'ramdisk.cpio'), *commands], cwd=WORK, check=True)
    subprocess.run([str(MAGISKBOOT), 'repack', str(OLD_RAMDISK), str(OUT/'recovery_ramdisk.img')], cwd=WORK, check=True)
    recovery = (OUT/'recovery_ramdisk.img').read_bytes()
    assert len(recovery) == len(previous) == 33554432 and recovery[-64:-60] == b'AVBf'
    header = bytearray(recovery[:2048])
    header[16:20], header[576:608] = previous[16:20], previous[576:608]
    assert header == previous[:2048]
    before, after = ramdisk_entries(previous), ramdisk_entries(recovery)
    assert before.keys() == after.keys()
    assert set(changed) <= {'overlay.d/sbin/lya-candidate-' + n for n in modules['modules']}
    assert {name for name in before if before[name] != after[name]} == set(changed)
    for name, expected_hash in changed.items():
        assert before[name][0] == after[name][0] and sha(after[name][1]) == expected_hash
    report = {
        'status': 'joint_kernel_modules_and_ramdisk_host_verified_not_device_tested',
        'created_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'kernel_release': release,
        'build_report': 'reports/kernel-bpf-query-build.json',
        'callback_test_report': 'reports/kernel-ufs-abi-after-tests.json',
        'console_test_report': 'reports/kernel-screen-console-host-tests.json',
        'jit_test_report': 'reports/kernel-bpf-query-jit-regression.json',
        'hhee_test_report': 'reports/kernel-bpf-xadd-hhee-regression.json',
        'tailcall_test_report': 'reports/kernel-bpf-xadd-tailcall-regression.json',
        'source_state': state,
        'atomic_alignment_host_report': 'reports/kernel-bpf-atomic-align-host-tests.json',
        'query_host_report': 'reports/kernel-bpf-query-host-tests.json',
        'object_host_report': 'reports/kernel-bpf-query-object-regression.json',
        'xadd_host_report': 'reports/kernel-bpf-xadd-host-tests.json',
        'helper_host_report': 'reports/kernel-bpf-query-adjust-room-regression.json',
        'change_head_host_report': 'reports/kernel-bpf-query-change-head-regression.json',
        'test_run_host_report': 'reports/kernel-bpf-query-test-run-regression.json',
        'prior_source_preservation': previous_sources,
        'module_report': 'reports/kernel-bpf-query-modules.json',
        'linked_scsi_mq_ops': expected,
        'linked_object_symbols': object_symbols,
        'jit_hhee_call_relocation': hhee_calls,
        'raw_image_sha256': sha(raw),
        'patches': {str(p.relative_to(ROOT)): sha(p.read_bytes())
                    for number in [21,22,24,25] for p in (ROOT/'patches/kernel').glob(f'{number:04d}-*.patch')},
        'required_ramdisk_sha256': sha(recovery),
        'previous_ramdisk_sha256': sha(previous),
        'required_modem_driver_sha256': '40590bb074bdb28f9152bb5712854c2dba17f55106ba5a412d0e334d27848d7d',
        'ramdisk_changed_members': changed,
        'ramdisk_other_entries_preserved': len(before)-len(changed),
        'module_imports_verified': sum(v['import_count'] for v in modules['modules'].values()),
        'diagnostic_only_behavior': 'Early text console; native display and late power cleanup enabled.',
        'feature_patch': {'path':state['patch'], 'sha256':sha((ROOT/state['patch']).read_bytes())},
        'limitations': ['Only existing single-program cgroup ingress/egress query; no multi-attach or new hooks. Hardware validation pending; full Android17 loader and networking remain open.'],
        'files': {str(p.relative_to(OUT)): {'bytes':p.stat().st_size, 'sha256':sha(p.read_bytes())}
                  for p in OUT.rglob('*') if p.is_file()},
    }
    data = json.dumps(report, indent=2)+'\n'
    (OUT/'manifest.json').write_text(data)
    (ROOT/'reports/kernel-bpf-query-preparation.json').write_text(data)
    print('BPF_QUERY_PAIR_PREPARED', report['files']['kernel.img']['sha256'], sha(recovery))


if __name__ == '__main__':
    main()
