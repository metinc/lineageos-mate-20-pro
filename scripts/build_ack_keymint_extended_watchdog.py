#!/usr/bin/env python3
"""Build a bounded return watchdog for the isolated, slow-UFS Android trial."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from prepare_ack_recovery_runtime import elf_info
from test_ack_return_watchdog import PASS_LINE, WATCHDOG_CASES

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
OUT = BASE / 'keymint-watchdog-600'
REPORT = ROOT / 'reports/kernel-ack-keymint-extended-watchdog.json'
SOURCE = ROOT / 'device/huawei/lya/ack/android-init/return-watchdog.c'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compile_watchdog(source, binary, seconds=None):
    compiler = BASE / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    defines = [] if seconds is None else [f'-DLYA_RETURN_WATCHDOG_SECONDS={seconds}']
    cross = [str(compiler), '--target=aarch64-linux-gnu', '-O2', '-Wall', '-Wextra', '-Werror',
             '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-nostdlib', '-static', '-fuse-ld=lld',
             '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
             '-I' + str(BASE / 'android-boot/primitives/uapi/include'), *defines, str(source), '-o', str(binary)]
    subprocess.run(cross, check=True)
    info = elf_info(binary)
    assert not info['interpreter'] and not info['needed']
    return cross, info


def replace_return_watchdog(entries, watchdog):
    watchdog_name = 'sbin/lya-android-return-watchdog'
    init_name = 'sbin/lya-usb-init'
    mode, old_watchdog, major, minor = entries[watchdog_name]
    init_mode, init, init_major, init_minor = entries[init_name]
    old_sha = hashlib.sha256(old_watchdog).hexdigest()
    pin = old_sha.encode() + b'\0'
    if init.count(pin) != 1 or b'armed for 2400 seconds\n' not in old_watchdog:
        raise ValueError('Parent supervisor must pin one 2400-second watchdog')
    new_sha = hashlib.sha256(watchdog).hexdigest()
    # Only the NUL-terminated expected watchdog SHA changes in verified PID1.
    entries[init_name] = init_mode, init.replace(pin, new_sha.encode() + b'\0'), init_major, init_minor
    entries[watchdog_name] = mode, watchdog, major, minor
    return old_sha, new_sha


def prepare_rtc_return_handoff(parent, expected_sha, output):
    """Derive the active handoff without changing any other supervisor bytes."""
    from prepare_ack_usb_initramfs import archive
    from prepare_ack_usb_startup_initramfs import read_archive

    payload = parent.read_bytes()
    if hashlib.sha256(payload).hexdigest() != expected_sha:
        raise ValueError('Return watchdog parent CPIO hash mismatch')
    entries = read_archive(payload)
    if archive([(name, *entry) for name, entry in entries.items()]) != payload:
        raise ValueError('Return watchdog parent CPIO has unexpected metadata')
    output.mkdir(mode=0o700)
    binary = output / 'return-watchdog'
    command, _ = compile_watchdog(SOURCE, binary, seconds=2400)
    old_sha, new_sha = replace_return_watchdog(entries, binary.read_bytes())
    result = archive([(name, *entry) for name, entry in entries.items()])
    if read_archive(result) != entries:
        raise ValueError('Return watchdog handoff readback mismatch')
    handoff = output / 'rtc-return-handoff.cpio'
    handoff.write_bytes(result)
    info = {
        'parent_handoff_path': str(parent.resolve().relative_to(ROOT)),
        'parent_handoff_sha256': expected_sha,
        'handoff_sha256': sha(handoff),
        'previous_watchdog_sha256': old_sha,
        'watchdog_sha256': new_sha,
        'watchdog_seconds': 2400,
        'watchdog_source_sha256': sha(SOURCE),
        'compiler_sha256': sha(Path(command[0])),
        'rtc_clock': 'CLOCK_BOOTTIME_ALARM',
        'no_rtc_fallback': 'CLOCK_BOOTTIME',
    }
    (output / 'manifest.json').write_text(json.dumps(info, indent=2) + '\n')
    return handoff, info


def verify_rtc_return_handoff(handoff):
    """Recover the parent identity for the packager's existing profile checks."""
    from prepare_ack_usb_initramfs import archive
    from prepare_ack_usb_startup_initramfs import read_archive

    info = json.loads(handoff.with_name('manifest.json').read_text())
    parent = (ROOT / info['parent_handoff_path']).resolve()
    if (not parent.is_relative_to(ROOT / 'work') or parent.name == handoff.name
            or sha(parent) != info['parent_handoff_sha256']
            or sha(handoff) != info['handoff_sha256'] or info['watchdog_seconds'] != 2400):
        raise ValueError('Return watchdog handoff does not match its preparation manifest')
    entries = read_archive(parent.read_bytes())
    payload = handoff.read_bytes()
    watchdog = read_archive(payload)['sbin/lya-android-return-watchdog'][1]
    old_sha, new_sha = replace_return_watchdog(entries, watchdog)
    if (old_sha != info['previous_watchdog_sha256'] or new_sha != info['watchdog_sha256']
            or archive([(name, *entry) for name, entry in entries.items()]) != payload):
        raise ValueError('Return watchdog handoff contains unrelated changes')
    return parent, info


def main():
    global OUT, REPORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seconds', type=int, choices=(600, 1200, 2400), default=600)
    args = parser.parse_args()
    seconds = args.seconds
    OUT = BASE / f'keymint-watchdog-{seconds}'
    if seconds != 600:
        REPORT = ROOT / f'reports/kernel-ack-keymint-extended-watchdog-{seconds}.json'
    OUT.mkdir(exist_ok=True)
    source = SOURCE
    fixture = ROOT / 'scripts/tests/ack-return-watchdog.c'
    baseline = json.loads((ROOT / 'reports/kernel-ack-android-return-watchdog-tests.json').read_text())
    assert baseline['cases'] == WATCHDOG_CASES and baseline['source_sha256'] == sha(source)
    assert baseline['fixture_sha256'] == sha(fixture)
    original = source.read_text()
    # Preserve the established gates and reboot path byte for byte. Only the
    # fixed duration and its two diagnostic descriptions differ in this copy.
    assert original.count('#define LYA_RETURN_WATCHDOG_SECONDS 180') == 1
    transformed = original.replace('180', str(seconds))
    assert transformed.replace(str(seconds), '180') == original
    generated = OUT / 'watchdog-under-test.c'
    generated.write_text(transformed)
    host = ['cc', '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
            '-fsanitize=address,undefined', '-fno-pie', '-no-pie', '-I' + str(OUT),
            '-I' + str(BASE / 'android-boot/primitives/uapi/include'),
            str(fixture), '-o', str(OUT / 'test')]
    subprocess.run(host, check=True)
    result = subprocess.run([str(OUT / 'test')], text=True, capture_output=True, check=True)
    assert result.stdout == PASS_LINE
    assert not result.stderr
    binary = OUT / 'return-watchdog'
    cross, info = compile_watchdog(generated, binary)
    assert f'armed for {seconds} seconds'.encode() in binary.read_bytes()
    inputs = [Path(__file__), source, fixture, generated, Path(cross[0]),
              ROOT / 'reports/kernel-ack-android-return-watchdog-tests.json']
    data = dict(status=f'fixed_{seconds}_second_watchdog_built_and_actual_main_tested', seconds=seconds,
                cases=WATCHDOG_CASES, stdout=result.stdout, stderr=result.stderr,
                original_source_sha256=sha(source), original_fixture_sha256=sha(fixture),
                only_duration_and_diagnostic_text_changed=True,
                uid_parent_argc_readiness_recovery_gates_preserved=True,
                source={'path': str(generated.relative_to(ROOT)), 'sha256': sha(generated)},
                binary={'path': str(binary.relative_to(ROOT)), 'sha256': sha(binary), 'elf': info},
                inputs={str(p.relative_to(ROOT)): sha(p) for p in inputs},
                host_compile_command=host, cross_compile_command=cross,
                hardware_tested=False, scope='Mock syscall tests cover the actual transformed main, '
                f'armed {seconds}-second deadline, RTC fallback, EINTR, readiness rejection and fixed recovery reboot. '
                'No host reboot syscall is executed; no phone/kernel write occurs.')
    REPORT.write_text(json.dumps(data, indent=2) + '\n')
    print(result.stdout, end='')
    print(f'FIXED_{seconds}_SECOND_RETURN_WATCHDOG_BUILT', data['binary'])


if __name__ == '__main__':
    main()
