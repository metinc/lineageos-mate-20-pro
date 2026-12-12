#!/usr/bin/env python3
"""Start the Huawei radio on one verified Android 17 diagnostic boot."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from zipfile import BadZipFile, ZipFile

from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
ADB = ['adb', '-s', 'LYA-ACK-ANDROID17']
TEMPLATE = ROOT / 'scripts/templates/ack-android-radio-start.sh'
FINGERPRINT_CHECK = ROOT / 'scripts/templates/ack-fingerprint-link-check.sh'
FINGERPRINT_HAL_CHECK = ROOT / 'scripts/templates/ack-fingerprint-hal-check.sh'
FINGERPRINT_FRAMEWORK_SESSION = ROOT / 'scripts/templates/ack-fingerprint-framework-session.sh'
FINGERPRINT_FRAMEWORK_INPUTS = {'services.jar', 'gatekeeperd', 'LyaFingerprintOverlay.apk'}
FINGERPRINT_HAL_MANIFEST_SHA = 'f8a99fa18a021aff0e681f66cfb44fb8c2620249b59eeb2ccdb093a82493ae8a'
FINGERPRINT_MANIFEST_SHAS = {
    '2b4a4dee52fcf10c8f8b512a7ec3d9eedc2cdbe3a5531e6afff026ffbfa3c62a',
    FINGERPRINT_HAL_MANIFEST_SHA,
}
STOCK_MANIFEST_SHA = '678efd167eaa51cbc2fa16a7f4ef48fa153d41815b0d773490f4b2ba63fbcabe'


def run(args, *, check=True, **kwargs):
    return subprocess.run([*ADB, *args], cwd=ROOT, check=check, **kwargs)


def fingerprint_inputs(bundle, *, run_hal=False):
    bundle = bundle.resolve()
    if not bundle.is_relative_to(ROOT / 'work'):
        raise ValueError('Store the stock fingerprint runtime under work/')
    manifest = (bundle / 'manifest.json').read_bytes()
    allowed = {FINGERPRINT_HAL_MANIFEST_SHA} if run_hal else FINGERPRINT_MANIFEST_SHAS
    if hashlib.sha256(manifest).hexdigest() not in allowed:
        raise ValueError('Expected the verified archive fingerprint manifest')
    files = {name: record['sha256'] for name, record in json.loads(manifest)['files'].items()
             if run_hal or not name.endswith('.sec')}
    for name, expected in files.items():
        if hashlib.sha256((bundle / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Unexpected stock fingerprint file contents for {name}')
    return bundle, files


def check_fingerprint_optical_framework(services):
    missing = {
        b'/sys/class/backlight/lya-panel/fingerprint_hbm_ready',
        b'vendor.huawei.hardware.biometrics.fingerprint@2.1::IExtBiometricsFingerprint',
        b'LYA fingerprint illumination dot',
        b'Fingerprint illumination dot presented after ',
    }
    try:
        with ZipFile(services) as jar:
            for name in jar.namelist():
                if re.fullmatch(r'classes\d*\.dex', name):
                    dex = jar.read(name)
                    missing = {marker for marker in missing if marker not in dex}
                    if not missing:
                        return
    except BadZipFile as error:
        raise ValueError('Invalid fingerprint framework services.jar') from error
    raise ValueError('The fingerprint bundle lacks synchronized optical illumination. '
                     'Use --fingerprint-framework work/ack-fingerprint/framework-session-v7')


def fingerprint_framework_inputs(bundle):
    bundle = bundle.resolve()
    if not bundle.is_relative_to(ROOT / 'work'):
        raise ValueError('Store the fingerprint framework bundle under work/')
    manifest = json.loads((bundle / 'manifest.json').read_text())
    names = set(manifest.get('files', {}))
    if (manifest.get('status') != 'ack_fingerprint_framework_prepared' or
            names not in (FINGERPRINT_FRAMEWORK_INPUTS, FINGERPRINT_FRAMEWORK_INPUTS | {'libhwui.so'})):
        raise ValueError('Expected the prepared fingerprint framework bundle')
    files = manifest['files']
    for name, expected in files.items():
        if hashlib.sha256((bundle / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f'Unexpected fingerprint framework contents for {name}')
    check_fingerprint_optical_framework(bundle / 'services.jar')
    return bundle, files


def build_fingerprint_launcher(output):
    android = ROOT / 'work/android'
    clang = android / 'prebuilts/clang/host/linux-x86/clang-r596125/bin/clang'
    bionic = android / 'out/gapps/soong/.intermediates/bionic/libc'
    includes = ['include', 'kernel/uapi/asm-arm64', 'kernel/uapi',
                'kernel/android/scsi', 'kernel/android/uapi']
    source = ROOT / 'device/huawei/lya/ack/fingerprint/launch-stock-fingerprint.c'
    crt = 'android_vendor_arm64_armv8-a_apex10000'
    subprocess.run([
        clang, '-target', 'aarch64-linux-android37', '-fuse-ld=lld', '-pie',
        '-fPIE', '-O2', '-Wall', '-Wextra', '-Werror', '-nostdlibinc', '-nostdlib',
        *[arg for sub in includes for arg in ('-isystem', android / 'bionic/libc' / sub)],
        '-Wl,-dynamic-linker,/system/bin/linker64',
        bionic / 'crtbegin_dynamic' / crt / 'crtbegin_dynamic.o', source,
        bionic / 'libc/android_vendor_arm64_armv8-a_shared/libc.so',
        bionic / 'crtend_android' / crt / 'crtend_android.o', '-o', output,
    ], check=True)


FRAMEWORK_SHELL = ['shell', '-T', '/system/bin/nsenter', '-t', '1', '-m', '--',
                   '/system/bin/sh', '-s', '--']


def start_detached_framework(stage, boot, tee_hold, ui_hold):
    script = b'''set -eu
stage=$1
boot=$2
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$boot" ]
[ "$(sha256sum "$stage/session-start.sh" | cut -d ' ' -f 1)" = "$5" ]
nohup /system/bin/sh -c '
    rc=0
    /system/bin/sh "$1/session-start.sh" "$2" "$1" "$3" "$4" || rc=$?
    printf "%s\\n" "$rc" > "$1/session-result.tmp"
    mv "$1/session-result.tmp" "$1/session-result"
    exit "$rc"
' fingerprint "$@" </dev/null >"$stage/session.log" 2>&1 &
printf '%s\\n' "$!" > "$stage/session-pid"
'''
    digest = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
    run(FRAMEWORK_SHELL + [stage, boot, str(tee_hold), str(ui_hold), digest],
        input=script, timeout=20)


def follow_detached_framework(stage, boot, timeout, *, until_ready=False):
    script = b'''set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$2" ] || exit 73
if [ ! -f "$1/session-result" ]; then
    pid=$(cat "$1/session-pid") || exit 74
    case "$pid" in ''|*[!0-9]*) exit 74 ;; esac
    if ! tr '\\000' '\\n' < "/proc/$pid/cmdline" 2>/dev/null | grep -Fxq "$1"; then
        [ -f "$1/session-result" ] || exit 74
    fi
fi
if [ -f "$1/session-result" ]; then
    cat "$1/session-result"
else
    echo running
fi
tail -c "+$3" "$1/session.log"
'''
    deadline = time.monotonic() + timeout
    offset = 1
    ready = b'ACK_FRAMEWORK_FINGERPRINT_SESSION_READY\n'
    tail = b''
    while time.monotonic() < deadline:
        try:
            result = run(FRAMEWORK_SHELL + [stage, boot, str(offset)], input=script,
                         capture_output=True, check=False, timeout=8)
        except subprocess.TimeoutExpired:
            result = None
        if result and result.returncode == 73:
            raise RuntimeError('Android rebooted while the fingerprint session was active')
        if result and result.returncode == 74:
            raise RuntimeError('Fingerprint session stopped without recording cleanup')
        if result and result.returncode == 0:
            state, _, log = result.stdout.partition(b'\n')
            sys.stdout.buffer.write(log)
            sys.stdout.buffer.flush()
            offset += len(log)
            if state != b'running':
                return int(state)
            if until_ready:
                output = tail + log
                if ready in output:
                    return None
                tail = output[-len(ready):]
        time.sleep(3)
    raise RuntimeError('Fingerprint session result is unavailable over ADB')


def verified_return_window(report):
    watchdog = report.get('return_watchdog', {})
    digest = watchdog.get('watchdog_sha256', '')
    seconds = watchdog.get('watchdog_seconds')
    if (watchdog.get('rtc_clock') != 'CLOCK_BOOTTIME_ALARM'
            or not re.fullmatch(r'[0-9a-f]{64}', digest)
            or seconds != 2400):
        raise RuntimeError('Fingerprint through return requires the matched 40-minute RTC watchdog')
    script = b'''set -eu
[ "$(id -u)" = 0 ]
[ "$(cat /proc/sys/kernel/random/boot_id)" = "$1" ]
[ "$(cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
for pid in $(pidof lya-android-return-watchdog); do
    grep -q '^PPid:[[:space:]]*1$' "/proc/$pid/status" || continue
    [ "$(sha256sum "/proc/$pid/exe" | cut -d ' ' -f 1)" = "$2" ] || continue
    for fd in "/proc/$pid"/fdinfo/*; do
        if awk -v bound="$3" '
            /^clockid:/ { rtc = ($2 == 9) }
            /^it_value:/ { gsub(/[(),]/, " "); live = ($2 <= bound && ($2 > 0 || $3 > 0)) }
            END { exit !(rtc && live) }
        ' "$fd"; then
            exit 0
        fi
    done
done
exit 1
'''
    run(FRAMEWORK_SHELL + [report['boot_id'], digest, str(seconds)], input=script, timeout=25)
    return seconds


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device-report', required=True, type=Path)
    parser.add_argument('--stock-services', required=True, type=Path)
    parser.add_argument('--trustedcore-only', type=int, metavar='SECONDS',
                        help='Hold the isolated TrustedCore agents for a fingerprint trial, then clean up')
    biometric = parser.add_mutually_exclusive_group()
    biometric.add_argument('--fingerprint-link-check', type=Path,
                           help='Link the archive HAL binaries inside the isolated guest')
    biometric.add_argument('--fingerprint-hal-check', type=Path,
                           help='Open the stock sensor HAL and verify both HIDL services')
    parser.add_argument('--fingerprint-framework', type=Path,
                        help='Enable Settings enrollment using the prepared fingerprint framework')
    parser.add_argument('--fingerprint-seconds', type=int, default=1200,
                        help='Set the fingerprint test window before the optional Settings grace period')
    parser.add_argument('--fingerprint-until-return', action='store_true',
                        help='Keep the matched Gatekeeper and fingerprint session through guarded return')
    parser.add_argument('--fingerprint-quiet', action='store_true',
                        help='Keep fingerprint and Gatekeeper with hardware diagnostics and IRQ rerouting disabled')
    args = parser.parse_args()
    if args.trustedcore_only is not None and not 1 <= args.trustedcore_only <= 120:
        parser.error('--trustedcore-only requires a duration from 1 to 120 seconds')
    bundle_arg = args.fingerprint_hal_check or args.fingerprint_link_check
    if bundle_arg and not args.trustedcore_only:
        parser.error('Fingerprint checks require --trustedcore-only')
    if args.fingerprint_until_return and not args.fingerprint_framework:
        parser.error('--fingerprint-until-return requires --fingerprint-framework')
    if args.fingerprint_quiet and not args.fingerprint_framework:
        parser.error('--fingerprint-quiet requires --fingerprint-framework')
    run_hal = bool(args.fingerprint_hal_check)
    fingerprint = fingerprint_inputs(bundle_arg, run_hal=run_hal) if bundle_arg else None
    ui_hold = 0
    if args.fingerprint_framework:
        if not run_hal or not 1 <= args.fingerprint_seconds <= 1800:
            parser.error('--fingerprint-framework requires --fingerprint-hal-check and a hold of 1–1800 seconds')
        framework, framework_files = fingerprint_framework_inputs(args.fingerprint_framework)
        ui_hold = args.fingerprint_seconds
    stock = args.stock_services.resolve()
    if not stock.is_relative_to(ROOT / 'work'):
        parser.error('Store the private EMUI service bundle under work/')
    manifest = stock / 'sha256sums'
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != STOCK_MANIFEST_SHA:
        raise SystemExit('The EMUI service bundle differs from the verified reference')
    subprocess.run(['sha256sum', '-c', '--quiet', manifest.name], cwd=stock, check=True)

    report = json.loads(args.device_report.read_text())
    boot = report['boot_id']
    if (report['status'] != 'handoff_and_diagnostic_profile_verified' or
            'radio_vendor_profile' not in report or 'radio_extension_profile' not in report or
            not re.fullmatch(r'[0-9a-f-]{36}', boot)):
        raise SystemExit('A verified boot with the matched radio vendor and extension is required')
    notes = run(['exec-out', '/system/bin/cat', '/sys/kernel/notes'],
                capture_output=True, timeout=20).stdout
    if build_id(notes) != report['kernel_build_id']:
        raise SystemExit('Running kernel build ID differs from the launcher report')
    if args.fingerprint_until_return:
        ui_hold = verified_return_window(report)
    purpose = 'tee' if args.trustedcore_only else 'radio'
    # The temporary enrollment bundle can exceed available Android data space.
    stage_root = '/dev' if ui_hold else '/data/local/tmp'
    stage = f'{stage_root}/lya-{purpose}-{boot}'
    run(['shell', '-T', f'test "$(id -u)" = 0 && '
         f'test "$(cat /proc/sys/kernel/random/boot_id)" = {boot} && mkdir -m 700 {stage}'],
        timeout=20)
    cleanup = ['shell', '-T', f'test "$(id -u)" = 0 && '
               f'test "$(cat /proc/sys/kernel/random/boot_id)" = {boot} && rm -rf {stage}']
    detached = False
    try:
        run(['push', str(stock) + '/.', stage + '/'], timeout=120)
        if fingerprint:
            bundle, files = fingerprint
            with tempfile.TemporaryDirectory() as temp:
                private = Path(temp) / 'fingerprint'
                for name in files:
                    dest = private / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(bundle / name, dest)
                if run_hal:
                    launcher = private / 'launch-stock-fingerprint'
                    build_fingerprint_launcher(launcher)
                    files[launcher.name] = hashlib.sha256(launcher.read_bytes()).hexdigest()
                    (private / 'run-hal').touch()
                if ui_hold:
                    for name in framework_files:
                        shutil.copyfile(framework / name, private / name)
                    files.update(framework_files)
                    for name, path in {
                        'session.sh': FINGERPRINT_FRAMEWORK_SESSION,
                        'lya-fingerprint.xml': ROOT / 'device/huawei/lya_ack/permissions/lya-fingerprint.xml',
                    }.items():
                        shutil.copyfile(path, private / name)
                        files[name] = hashlib.sha256((private / name).read_bytes()).hexdigest()
                    if args.fingerprint_quiet:
                        quiet = private / 'quiet-session'
                        quiet.touch()
                        files[quiet.name] = hashlib.sha256(quiet.read_bytes()).hexdigest()
                (private / 'sha256sums').write_text(''.join(f'{sha}  {name}\n' for name, sha in files.items()))
                shutil.copyfile(FINGERPRINT_HAL_CHECK if run_hal else FINGERPRINT_CHECK,
                                private / 'check.sh')
                run(['push', str(private), stage + '/'], timeout=30)
        command = FRAMEWORK_SHELL + [boot, stage]
        if ui_hold:
            run(['push', str(TEMPLATE), stage + '/session-start.sh'], timeout=30)
            # A USB drop at launch can hide the result of a successful fork.
            # Preserve the stage until the detached worker finishes cleanup.
            detached = True
            start_detached_framework(stage, boot, args.trustedcore_only, ui_hold)
            status = follow_detached_framework(
                stage, boot, 240 if args.fingerprint_until_return else 240 + ui_hold + 150,
                until_ready=args.fingerprint_until_return)
            if status is None:
                return
            detached = False
            if status:
                raise subprocess.CalledProcessError(status, command)
            if args.fingerprint_until_return:
                run(cleanup, timeout=20)
                raise RuntimeError('Fingerprint session ended before guarded startup finished')
        else:
            if args.trustedcore_only:
                command += [str(args.trustedcore_only)]
            run(command, input=TEMPLATE.read_bytes(), timeout=240)
    except subprocess.SubprocessError:
        if fingerprint and not detached:
            run(cleanup, timeout=20, check=False)
        raise
    run(cleanup, timeout=20)


if __name__ == '__main__':
    main()
