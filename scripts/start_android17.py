#!/usr/bin/env python3
"""Start the persistent Android 17 diagnostic profile from reference Android."""
import argparse
import datetime
import fcntl
import hashlib
import json
import locale
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import time

from lya_local import NATIVE_SERIAL, REFERENCE_SERIAL
from verify_ack_ufs_resources_device import build_id

ROOT = Path(__file__).resolve().parents[1]
REFERENCE = REFERENCE_SERIAL
NATIVE = NATIVE_SERIAL
ANDROID = 'LYA-ACK-ANDROID17'
REFERENCE_SHA = '8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689'
RAMDISK_SHA = '47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25'
HANDOFF_SHA = 'b666d7a2f7f7558132aeaa56e06c3bf1a0b77972bd2c0c38da9ab440ecbfe3db'
MOUNTS_SHA = '0feb7785f22c1d200bc42028c7b774becacc85e5568109cd27675824c157a6e7'
POLICY_PROBE_SHA = 'fd2ff072ec81974634e5e74057267c5858fd1678178c7f330e0d3413e9a91f66'
REFERENCE_BUILD_ID = 'ca2af5b7bcf5abfad4c633551c2e56d20d0793f2'
DUAL_SIM_INPUTS = {
    'cellular_source_probe': 'work/ack-fingerprint/smc-100k/report.json',
    'cellular_handoff': 'work/user-android17-261130140036977784/cellular-handoff/manifest.json',
    'radio_extension': 'work/ack-cellular-startup-inputs/data-switch-retry-extension/manifest.json',
    'radio_vendor': 'work/ack-radio-vendor-v29-v2/manifest.json',
    'radio_startup': 'work/ack-emui9-tee-trigger-v1/stock-services',
}


def sha(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def run(args, *, input=None, timeout=600, env=None, capture=False):
    return subprocess.run(args, cwd=ROOT, input=input, text=True, check=True,
                          timeout=timeout, env=env, capture_output=capture)


def adb(serial, *args, **kwargs):
    return run(['adb', '-s', serial, *args], **kwargs)


def shell_file(serial, path, *args, root=False):
    command = ['shell', '-T'] + (['su', '-c', 'sh'] if root else ['sh', '-s', '--', *args])
    return adb(serial, *command, input=path.read_text(), timeout=180)


def build_kbase_tools(out):
    compiler = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
    sysroot = ROOT / 'work/out-vanilla/soong/ndk/sysroot'
    device = ROOT / 'device/huawei/lya/ack'
    for source, name in (('gpu/kbase-probe.c', 'lya-kbase-probe'),
                         ('runtime/restart-recovery.S', 'restart-recovery')):
        run([str(compiler), '--target=aarch64-linux-android35', '--sysroot=' + str(sysroot),
             '-fuse-ld=lld', '-nostdlib', '-static', '-ffreestanding', '-fno-builtin',
             '-fno-stack-protector', '-O2', '-Wall', '-Wextra', '-Werror', '-Wl,-e,_start',
             str(device / source), '-o', str(out / name)])


def verify_kbase_reference(out):
    adb(REFERENCE, 'wait-for-device', timeout=180)
    deadline = time.monotonic() + 120
    while adb(REFERENCE, 'shell', 'getprop', 'sys.boot_completed',
              capture=True, timeout=15).stdout.strip() != '1':
        if time.monotonic() >= deadline:
            raise RuntimeError('Reference Android failed to complete its return boot')
        time.sleep(3)
    notes = subprocess.run(['adb', '-s', REFERENCE, 'exec-out', 'su', '-c', 'cat /sys/kernel/notes'],
                           cwd=ROOT, capture_output=True, check=True, timeout=20).stdout
    if build_id(notes) != REFERENCE_BUILD_ID:
        raise RuntimeError('Reference kernel build did not return')
    check = f'''set -eu
[ "$(id -u)" = 0 ]
[ "$(getprop ro.build.version.release)" = 9 ]
[ "$(sha256sum /dev/block/sdd40 | cut -d ' ' -f 1)" = {REFERENCE_SHA} ]
[ "$(sha256sum /dev/block/sdd42 | cut -d ' ' -f 1)" = {RAMDISK_SHA} ]
cat /proc/sys/kernel/random/boot_id
getprop ro.build.display.id
dumpsys battery | grep -E 'USB powered|level:|temperature:'
'''
    returned = adb(REFERENCE, 'shell', '-T', 'su', '-c', 'sh', input=check, capture=True, timeout=45)
    (out / 'reference-return.txt').write_text(returned.stdout)


def probe_kbase_egl(native, bundle, log):
    adb(NATIVE, 'push', str(bundle), '/tmp/lya-kbase-egl.tar.gz', timeout=60)
    command = f'''[ "$(tb sha256sum /tmp/lya-kbase-egl.tar.gz | tb cut -d ' ' -f 1)" = {sha(bundle)} ]
tb mkdir -m 700 /tmp/lya-kbase-egl
trap 'tb rm -rf /tmp/lya-kbase-egl' EXIT
tb mkdir /tmp/lya-kbase-egl/bin /tmp/lya-kbase-egl/lib64
tb gzip -dc /tmp/lya-kbase-egl.tar.gz | tb tar -xf - -C /tmp/lya-kbase-egl
cd /tmp/lya-kbase-egl
LD_LIBRARY_PATH="$PWD/lib64" "$PWD/bin/linker64" "$PWD/bin/egl-probe"
'''
    try:
        result = native(command, capture=True, timeout=30)
        output, status = result.stdout + result.stderr, result.returncode
    except subprocess.CalledProcessError as error:
        output, status = error.stdout + error.stderr, error.returncode
    log.write_text(output + f'\nexit_status={status}\n')
    print(f'EGL probe exit status: {status}', flush=True)


def arm_kbase(out, boot):
    probe = out / 'lya-kbase-probe'
    adb(NATIVE, 'push', str(probe), '/tmp/lya-kbase-probe', timeout=30)
    adb(NATIVE, 'shell', '-T', 'sh', input=f'''set -eu
tb() {{ /system/bin/toybox "$@"; }}
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(tb cat /sys/class/block/sdd/ro)" = 1 ]
[ "$(tb sha256sum /tmp/lya-kbase-probe | tb cut -d ' ' -f 1)" = {sha(probe)} ]
tb chmod 700 /tmp/lya-kbase-probe
''', timeout=30)
    shell_file(NATIVE, ROOT / 'scripts/ack_gpu_diag_arm.sh', boot, 'v2', 'kbase')


def qualify_kbase_runtime_pm(out, boot):
    command = f'''set -eu
tb() {{ /system/bin/toybox "$@"; }}
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
for node in sdd sdd40 sdd42; do
    [ "$(tb cat "/sys/class/block/$node/ro")" = 1 ]
done
status=/sys/bus/platform/devices/e82c0000.gpu/power/runtime_status
supplier=/sys/devices/platform/lya-gpu-power/thermal_state
wait_power_off() {{
    for attempt in $(tb seq 1 30); do
        if [ "$(tb cat "$status")" = suspended ]; then
            state=$(tb cat "$supplier")
            case "$state" in
                *"enabled=0 faulted=0 "*) echo "$state"; return 0 ;;
            esac
        fi
        tb sleep 0.1
    done
    tb cat "$status" "$supplier"
    return 1
}}
wait_power_off
for cycle in 1 2; do
    echo "GPU runtime wake $cycle"
    /tmp/lya-kbase-probe
    wait_power_off
done
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
'''
    log = out / 'kbase-runtime-pm-native.txt'
    try:
        result = adb(NATIVE, 'shell', '-T', 'sh', input=command, capture=True, timeout=40)
    except subprocess.CalledProcessError as error:
        log.write_text(error.stdout + error.stderr)
        raise
    else:
        log.write_text(result.stdout + result.stderr)


def probe_kbase(out, boot, egl_bundles, max_mhz):
    restart = out / 'restart-recovery'
    verify = f'''set -eu
tb() {{ /system/bin/toybox "$@"; }}
[ "$(tb id -u)" = 0 ]
[ "$(tb cat /proc/sys/kernel/random/boot_id)" = {boot} ]
[ "$(tb cat /sys/class/block/sdd/ro)" = 1 ]
[ "$(tb cat /sys/class/block/sdd40/ro)" = 1 ]
[ "$(tb cat /sys/class/block/sdd42/ro)" = 1 ]
'''
    def native(fragment, **kwargs):
        return adb(NATIVE, 'shell', '-T', 'sh', input=verify + fragment, **kwargs)

    adb(NATIVE, 'push', str(restart), '/tmp/restart-recovery', timeout=30)
    try:
        arm_kbase(out, boot)
        if max_mhz:
            requested_hz = max_mhz * 1_000_000
            rates = native(f'''gpu=/sys/class/devfreq/e82c0000.gpu
[ "$(tb cat "$gpu/governor")" = simple_ondemand ]
[ "$(tb cat "$gpu/max_freq")" = {requested_hz} ]
tb cat "$gpu/available_frequencies" "$gpu/cur_freq"
echo {requested_hz} > "$gpu/min_freq"
[ "$(tb cat "$gpu/min_freq")" = {requested_hz} ]
''', capture=True, timeout=15)
            (out / 'kbase-devfreq-before.txt').write_text(rates.stdout)
        probe_log = out / 'kbase-probe.txt'
        try:
            result = native('''[ "$(tb cat /sys/module/lya_gpu_diag_gate/parameters/armed)" = Y ]
tb cat /sys/devices/platform/lya-gpu-power/thermal_state
/tmp/lya-kbase-probe
[ "$(tb cat /proc/sys/kernel/tainted)" = 0 ]
''', capture=True, timeout=30)
            probe_log.write_text(result.stdout)
        except subprocess.CalledProcessError as error:
            probe_log.write_text(error.stdout + error.stderr)
            raise
        for index, bundle in enumerate(egl_bundles, start=1):
            name = 'kbase-egl.txt' if index == 1 else f'kbase-egl-{index}.txt'
            probe_kbase_egl(native, bundle, out / name)
        if max_mhz:
            rates = native('''gpu=/sys/class/devfreq/e82c0000.gpu
tb cat "$gpu/cur_freq" "$gpu/trans_stat"
tb cat /sys/devices/platform/lya-gpu-power/thermal_state
echo 0 > "$gpu/min_freq"
''', capture=True, timeout=15)
            (out / 'kbase-devfreq-after.txt').write_text(rates.stdout)
    finally:
        try:
            dmesg = adb(NATIVE, 'shell', '/system/bin/toybox', 'dmesg', capture=True, timeout=15)
            (out / 'kbase-dmesg.txt').write_text(dmesg.stdout)
        finally:
            try:
                native(f'''[ "$(tb sha256sum /dev/sdd40 | tb cut -d ' ' -f 1)" = {REFERENCE_SHA} ]
[ "$(tb sha256sum /dev/sdd42 | tb cut -d ' ' -f 1)" = {RAMDISK_SHA} ]
[ "$(tb sha256sum /tmp/restart-recovery | tb cut -d ' ' -f 1)" = {sha(restart)} ]
tb chmod 700 /tmp/restart-recovery
exec /tmp/restart-recovery
''', capture=True, timeout=30)
            except subprocess.CalledProcessError as error:
                if 'request recovery via RESTART2' not in error.stdout:
                    raise
            finally:
                verify_kbase_reference(out)


def check_prepared_inputs(profile, label):
    changed = [name for name, digest in profile['inputs'].items()
               if not (ROOT / name).is_file() or sha(ROOT / name) != digest]
    if not changed:
        return
    builder = 'scripts/prepare_ack_usb_initramfs.py'
    if changed != [builder] or not (ROOT / builder).is_file():
        raise RuntimeError(f'{label} preparation inputs changed ({", ".join(changed)}). '
                           'Prepare a matching profile before launching Android 17.')

    handoff = ROOT / profile['handoff_path']
    archive = handoff.read_bytes()
    if hashlib.sha256(archive).hexdigest() != profile['handoff_sha256']:
        raise RuntimeError(f'{label} handoff archive failed its SHA-256 check.')
    from prepare_ack_usb_initramfs import compile_runtime
    from prepare_ack_usb_startup_initramfs import read_archive

    supervisor = read_archive(archive).get('sbin/lya-usb-init')
    if supervisor is None:
        raise RuntimeError(f'{label} handoff archive is missing its USB supervisor.')
    # Keep the accepted handoff and its provenance. Reuse it only if the current
    # builder reproduces the exact binary from the original, hash-checked inputs.
    with tempfile.TemporaryDirectory(prefix='.usb-supervisor-check-', dir=ROOT / 'work') as temporary:
        binary, _, _, _ = compile_runtime(source_dir=handoff.parent / 'runtime',
                                          output_dir=Path(temporary))
        if binary.read_bytes() != supervisor[1]:
            raise RuntimeError(f'{label} USB supervisor changed. '
                               'Prepare a matching profile before launching Android 17.')
    print(f'The rebuilt USB supervisor matches the prepared {label} handoff.', flush=True)


def check_prepared_thermal_profile(revision):
    path = ROOT / 'work' / f'ack-thermal-hal-integration-v{revision}' / 'manifest.json'
    profile = json.loads(path.read_text())
    suffix = '' if revision == 1 else f'-v{revision}'
    staged = json.loads((ROOT / 'reports' / f'ack-thermal-hal-staged{suffix}.json').read_text())
    if staged['manifest_sha256'] != sha(path):
        raise RuntimeError('Thermal HAL staging record does not match the prepared manifest.')
    check_prepared_inputs(profile, 'Thermal HAL')
    if (profile['vendor_name'] != f'vendor-thermal-v{revision}.img'
            or staged['vendor_sha256'] != profile['vendor_sha256']):
        raise RuntimeError('Thermal HAL staging record does not match the expected vendor image.')
    if sha(ROOT / profile['vendor_path']) != profile['vendor_sha256']:
        raise RuntimeError('Thermal HAL vendor image failed its SHA-256 check.')
    return profile


def check_prepared_cellular_handoff(path, radio_manifests):
    path = path.resolve()
    if path.name != 'manifest.json' or not path.is_relative_to(ROOT / 'work'):
        raise ValueError('Use the prepared cellular handoff manifest under work/')
    profile = json.loads(path.read_text())
    if (profile['status'] != 'private_modem_storage_matched_handoff_host_prepared' or
            ROOT / profile['handoff_path'] != path.with_name('modem-nv-handoff.cpio')):
        raise ValueError('Invalid prepared cellular handoff manifest')
    for name, manifest in radio_manifests.items():
        key = f'radio_{name}_manifest_sha256'
        if profile.get(key) != (sha(manifest) if manifest else None):
            raise ValueError(f'Prepared cellular handoff has a different radio {name}')
    check_prepared_inputs(profile, 'cellular')
    return profile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--automatic-system-pm', action=argparse.BooleanOptionalAction, default=True,
                        help='Enable matched USB/UFS/WLAN suspend after Android profile readiness')
    parser.add_argument('--retained-wifi-standby', action='store_true',
                        help='Keep one associated Wi-Fi station across guarded automatic suspend')
    parser.add_argument('--quiet-runtime', action='store_true',
                        help='Stop optional Android tracing and verbose driver logging for benchmarks')
    kbase = parser.add_mutually_exclusive_group()
    kbase.add_argument('--kbase-probe', type=Path, metavar='R52_SOURCE_TAR_GZ',
                       help='Probe the guarded Mali Job Manager on read-only native ACK and return to EMUI')
    kbase.add_argument('--kbase-android', type=Path, metavar='R52_SOURCE_TAR_GZ',
                       help='Hand off to Android with the guarded Mali Job Manager and Huawei EGL')
    parser.add_argument('--kbase-runtime-pm', action='store_true',
                        help='Release the KBase GPU supply at idle and qualify native power cycles')
    parser.add_argument('--kbase-egl-bundle', type=Path, metavar='TAR_GZ', action='append', default=[],
                        help='Run a prepared native EGL probe. Repeat to compare bundles on the same boot')
    parser.add_argument('--thermal-hal', action=argparse.BooleanOptionalAction, default=True,
                        help='Use the accepted, hash-matched thermal HAL vendor/handoff set; disable for the previous vendor')
    parser.add_argument('--thermal-hal-revision',type=int,choices=[1,2,3,4],default=4)
    parser.add_argument('--dual-sim', action=argparse.BooleanOptionalAction, default=None,
                        help='Use the prepared dual-SIM profile (automatic when available)')
    parser.add_argument('--cellular-source-probe', type=Path,
                        help='Build the native modem using this full modem source probe report')
    parser.add_argument('--cellular-handoff', type=Path,
                        help='Reuse a prepared cellular handoff manifest and its staged vendor')
    radio = parser.add_mutually_exclusive_group()
    radio.add_argument('--radio-system', type=Path,
                       help='Use the separately staged VNDK 29 system manifest')
    radio.add_argument('--radio-extension', type=Path,
                       help='Mount the staged compact radio extension during first-stage init')
    parser.add_argument('--radio-vendor', type=Path,
                        help='Use the staged Huawei radio vendor with the compact extension')
    parser.add_argument('--radio-startup', type=Path,
                        help='Initialize the Huawei radio using this verified EMUI service bundle')
    parser.add_argument('--trustedcore-only', type=int, metavar='SECONDS',
                        help='Hold the isolated TrustedCore agents for a diagnostic trial')
    biometric = parser.add_mutually_exclusive_group()
    biometric.add_argument('--fingerprint-link-check', type=Path,
                           help='Check the linked stock fingerprint runtime inside the TrustedCore guest')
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
    parser.add_argument('--mtp-system', type=Path,
                        help='Use the staged MTP, GNSS, Bluetooth or NFC profile')
    parser.add_argument('--framework-speaker', action=argparse.BooleanOptionalAction, default=True,
                        help='Include the Android speaker and built-in microphone paths')
    parser.add_argument('--flashlight', action='store_true',
                        help='Include the MP3331 torch and Android camera torch provider')
    parser.add_argument('--camera', action='store_true',
                        help='Include the calibrated IMX600 capture provider and MP3331 torch')
    parser.add_argument('--motion', action='store_true',
                        help='Enable calibrated LSM6DSM accelerometer and gyroscope')
    parser.add_argument('--media', action='store_true',
                        help='Use the YV12 allocator, Mesa metadata module and framework encoder surface')
    parser.add_argument('--mesa-candidate', type=Path,
                        help='Use staged ARM and ARM64 Mesa libraries with --media')
    parser.add_argument('--art-boot', type=Path,
                        help='Use ART boot artifacts rebuilt for the active system and radio extension')
    parser.add_argument('--codec-build-apex', type=Path,
                        help='Use the software codec utilities from this build when preparing --art-boot')
    parser.add_argument('--download-provider-apk', type=Path,
                        help='Use a matching signed DownloadProvider build in the ART system image')
    parser.add_argument('--reuse-art-system', type=Path,
                        help='Reuse the verified ART system image with a different vendor handoff')
    parser.add_argument('--core-idle', action='store_true',
                        help='Qualify the stock per-core idle state in native ACK before Android handoff')
    parser.add_argument('--cluster-idle', action='store_true',
                        help='Also qualify stock coupled idle on both big cores before Android handoff')
    parser.add_argument('--foreground-sched', action='store_true',
                        help='Use the ACK foreground scheduling profiles and kernel wake preference')
    args = parser.parse_args()
    args.core_idle |= args.cluster_idle
    if args.core_idle and not args.kbase_android:
        parser.error('--core-idle requires the guarded --kbase-android handoff')
    if args.foreground_sched and not args.kbase_android:
        parser.error('--foreground-sched requires --kbase-android')
    if args.kbase_runtime_pm and not args.kbase_android:
        parser.error('--kbase-runtime-pm requires --kbase-android')
    if args.quiet_runtime and args.kbase_probe:
        parser.error('--quiet-runtime requires an Android handoff')
    if args.retained_wifi_standby and not args.automatic_system_pm:
        parser.error('--retained-wifi-standby requires automatic system PM')
    custom_radio = args.radio_system or any(getattr(args, name) for name in DUAL_SIM_INPUTS)
    preset_compatible = (args.thermal_hal and args.thermal_hal_revision == 4
                         and not args.mtp_system and not custom_radio)
    if args.dual_sim and not preset_compatible:
        parser.error('--dual-sim requires thermal v4 and cannot be combined with custom radio or MTP images')
    if preset_compatible and args.dual_sim is not False:
        preset = {name: ROOT / path for name, path in DUAL_SIM_INPUTS.items()}
        missing = [str(path.relative_to(ROOT)) for path in preset.values() if not path.exists()]
        if missing and (args.dual_sim or preset['cellular_source_probe'].exists()):
            parser.error('Missing prepared dual-SIM inputs: ' + ', '.join(missing))
        if not missing:
            for name, path in preset.items():
                setattr(args, name, path)
            print('Selected the prepared Dual-SIM profile.', flush=True)
    args.flashlight |= args.camera
    if args.cellular_source_probe and (not args.thermal_hal or args.thermal_hal_revision != 4):
        parser.error('The cellular handoff uses the thermal v4 image set')
    if args.cellular_handoff and not args.cellular_source_probe:
        parser.error('--cellular-handoff requires --cellular-source-probe')
    if (args.radio_system or args.radio_extension) and not args.cellular_source_probe:
        parser.error('The radio image options require --cellular-source-probe')
    if args.radio_vendor and not args.radio_extension:
        parser.error('--radio-vendor requires --radio-extension')
    if args.radio_startup and not args.radio_vendor:
        parser.error('--radio-startup requires --radio-vendor')
    if args.trustedcore_only is not None:
        if not 1 <= args.trustedcore_only <= 120:
            parser.error('--trustedcore-only requires a duration from 1 to 120 seconds')
        if not args.radio_startup:
            parser.error('--trustedcore-only requires the prepared stock services')
    fingerprint_bundle = args.fingerprint_hal_check or args.fingerprint_link_check
    if fingerprint_bundle and not args.trustedcore_only:
        parser.error('Fingerprint checks require --trustedcore-only')
    if args.fingerprint_until_return and not (args.fingerprint_framework and args.automatic_system_pm):
        parser.error('--fingerprint-until-return requires --fingerprint-framework and automatic system PM')
    if args.fingerprint_quiet and not args.fingerprint_framework:
        parser.error('--fingerprint-quiet requires --fingerprint-framework')
    if fingerprint_bundle:
        from start_ack_android_radio import fingerprint_framework_inputs, fingerprint_inputs

        try:
            fingerprint_inputs(fingerprint_bundle, run_hal=bool(args.fingerprint_hal_check))
        except (OSError, ValueError) as error:
            parser.error(str(error))
    if args.fingerprint_framework:
        if not args.fingerprint_hal_check or not 1 <= args.fingerprint_seconds <= 1800:
            parser.error('--fingerprint-framework requires --fingerprint-hal-check and a hold of 1–1800 seconds')
        try:
            fingerprint_framework_inputs(args.fingerprint_framework)
        except (OSError, ValueError) as error:
            parser.error(str(error))
    if args.mtp_system and (not args.thermal_hal or args.thermal_hal_revision != 4
                            or args.cellular_source_probe):
        parser.error('The prepared MTP system uses the thermal v4 handoff')
    if args.art_boot and not args.radio_extension:
        parser.error('--art-boot requires its matched radio extension')
    if args.codec_build_apex and not args.art_boot:
        parser.error('--codec-build-apex selects files for the --art-boot system image')
    if args.download_provider_apk and not args.art_boot:
        parser.error('--download-provider-apk requires --art-boot')
    if args.reuse_art_system and not args.art_boot:
        parser.error('--reuse-art-system requires --art-boot')
    if args.mesa_candidate and not args.media:
        parser.error('--mesa-candidate requires --media')
    if args.framework_speaker and os.environ.get('LYA_SPEAKER') == '0':
        parser.error('Disabling the native speaker requires --no-framework-speaker')
    kbase_source = args.kbase_probe or args.kbase_android
    if kbase_source:
        from ack_kbase_probe import ARCHIVE

        if sha(kbase_source) != ARCHIVE:
            parser.error('Expected the pinned Google Mali R52 source archive')
    if args.kbase_android and not args.media:
        parser.error('--kbase-android requires the minigbm allocator from --media')
    if args.kbase_android and args.mesa_candidate:
        parser.error('Choose one EGL profile using --kbase-android or --mesa-candidate')
    egl_bundles = [path.resolve() for path in args.kbase_egl_bundle]
    for bundle in egl_bundles:
        if not args.kbase_probe:
            parser.error('--kbase-egl-bundle requires --kbase-probe')
        if not bundle.is_relative_to(ROOT / 'work'):
            parser.error('Place the prepared EGL bundle in work/')
        with tarfile.open(bundle, 'r:gz') as archive:
            names = set()
            for entry in archive:
                if not entry.isfile() or not re.fullmatch(r'(?:bin/(?:linker64|egl-probe)|lib64/[\w.+@-]+\.so)', entry.name):
                    parser.error('Unexpected EGL bundle member')
                if entry.name in names:
                    parser.error('Duplicated EGL bundle member')
                names.add(entry.name)
        if not {'bin/linker64', 'bin/egl-probe', 'lib64/libGLES_mali.so'} <= names:
            parser.error('Incomplete EGL bundle')
    os.umask(0o077)
    work = ROOT / 'work'
    work.mkdir(exist_ok=True)
    with (work / '.user-android17-start.lock').open('w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        token = datetime.datetime.now(datetime.timezone.utc).strftime('%y%m%d%H%M%S%f')
        label = 'user-' + token
        out = work / ('user-android17-' + token)
        out.mkdir(mode=0o700)
        if kbase_source:
            build_kbase_tools(out)
        print('1/6 Checking the reference system and battery calibration', flush=True)
        adb(REFERENCE, 'get-state', timeout=15)
        handoff = work / 'ack-charging-system-v1/charging-handoff.cpio'
        mounts = work / 'ack-display-integration-v1/prepare-mounts-display.sh'
        handoff_sha, mounts_sha = HANDOFF_SHA, MOUNTS_SHA
        vendor_name = 'vendor-display-v1.img'
        vendor_sha = '32dc99b3229002bbb46be236651644592c032faeb74a9a1bb55681f01c2df1e3'
        vendor = work / 'ack-display-integration-v1' / vendor_name
        thermal_profile = None
        if args.thermal_hal:
            thermal_profile = check_prepared_thermal_profile(args.thermal_hal_revision)
            vendor_name, vendor_sha = thermal_profile['vendor_name'], thermal_profile['vendor_sha256']
            vendor = ROOT / thermal_profile['vendor_path']
            handoff, handoff_sha = ROOT / thermal_profile['handoff_path'], thermal_profile['handoff_sha256']
            mounts, mounts_sha = ROOT / thermal_profile['mounts_path'], thermal_profile['mounts_sha256']
        if args.cellular_source_probe:
            radio_manifests = {'system': args.radio_system, 'extension': args.radio_extension,
                               'vendor': args.radio_vendor}
            if args.cellular_handoff:
                modem = args.cellular_handoff.resolve().parent
                modem_profile = check_prepared_cellular_handoff(args.cellular_handoff, radio_manifests)
            else:
                modem = out / 'cellular-handoff'
                command = ['python3', 'scripts/prepare_ack_modem_nv_handoff.py', str(modem)]
                for name, manifest in radio_manifests.items():
                    if manifest:
                        command.extend([f'--radio-{name}', str(manifest.resolve())])
                run(command, timeout=600)
                modem_profile = json.loads((modem / 'manifest.json').read_text())
            if args.radio_vendor:
                if modem_profile['base_vendor_sha256'] != thermal_profile['vendor_sha256']:
                    raise RuntimeError('Radio vendor was built from a different thermal vendor')
                vendor_name, vendor_sha = modem_profile['vendor_name'], modem_profile['vendor_sha256']
                vendor = ROOT / modem_profile['vendor_path']
            else:
                for key in ('vendor_name', 'vendor_sha256'):
                    if modem_profile[key] != thermal_profile[key]:
                        raise RuntimeError('Cellular handoff image set differs at ' + key)
            if args.radio_system:
                if modem_profile['base_system_sha256'] != thermal_profile['system_sha256']:
                    raise RuntimeError('Radio system was built from a different thermal system')
                mounts = ROOT / modem_profile['mounts_path']
                mounts_sha = modem_profile['mounts_sha256']
            elif args.radio_extension:
                if modem_profile['system_sha256'] != thermal_profile['system_sha256']:
                    raise RuntimeError('Radio extension was built for a different base system')
                mounts = ROOT / modem_profile['mounts_path']
                mounts_sha = modem_profile['mounts_sha256']
            else:
                for key in ('system_sha256', 'mounts_sha256'):
                    if modem_profile[key] != thermal_profile[key]:
                        raise RuntimeError('Cellular handoff image set differs at ' + key)
            if modem_profile['base_handoff_sha256'] != handoff_sha:
                raise RuntimeError('Cellular handoff was built from a different thermal handoff')
            handoff, handoff_sha = modem / 'modem-nv-handoff.cpio', modem_profile['handoff_sha256']
        bfgx_uart = False
        nfc = False
        if args.mtp_system:
            from prepare_ack_mtp_system import VENDOR_NAME as MTP_VENDOR
            from prepare_ack_nfc_profile import VENDOR_NAME as NFC_VENDOR
            from stage_ack_mtp_system import profile_image_names

            mtp_dir = args.mtp_system.resolve().parent
            mtp = json.loads(args.mtp_system.read_text())
            expected = {'base_vendor_sha256': vendor_sha, 'base_system_sha256': thermal_profile['system_sha256'],
                        'base_handoff_sha256': handoff_sha, 'base_mounts_sha256': mounts_sha}
            if any(mtp[key] != value for key, value in expected.items()):
                raise RuntimeError('MTP system was prepared from a different thermal v4 image set')
            system_name, vendor_name = profile_image_names(mtp)
            if sha(mtp_dir / system_name) != mtp['system_sha256']:
                raise RuntimeError('MTP system identity mismatch')
            vendor, vendor_sha = mtp_dir / vendor_name, mtp['vendor_sha256']
            bfgx_uart = vendor_name != MTP_VENDOR
            nfc = vendor_name == NFC_VENDOR
            if sha(vendor) != vendor_sha:
                raise RuntimeError('MTP vendor identity mismatch')
            handoff, handoff_sha = mtp_dir / 'mtp-handoff.cpio', mtp['handoff_sha256']
            mounts, mounts_sha = mtp_dir / 'prepare-mounts-mtp.sh', mtp['mounts_sha256']
        policy_probe = work / 'ack-persistent-data-v1/fscrypt-policy-probe'
        if sha(mounts) != mounts_sha or sha(policy_probe) != POLICY_PROBE_SHA:
            raise RuntimeError('Display mount template or fscrypt probe identity mismatch.')
        if sha(handoff) != handoff_sha:
            raise RuntimeError('The handoff archive failed its SHA-256 check.')
        speaker = None
        torch = None
        if args.framework_speaker:
            from prepare_ack_speaker_boot import CACHE_VERSION, prepare
            from stage_ack_mtp_system import stage_reference_images

            if sha(vendor) != vendor_sha:
                raise RuntimeError('Speaker base vendor image mismatch')
            (vendor, handoff, mounts), speaker = prepare(
                vendor, handoff, mounts, work / ('ack-speaker-boot-' + CACHE_VERSION))
            vendor_name, vendor_sha = vendor.name, speaker['files'][vendor.name]
            handoff_sha = speaker['files'][handoff.name]
            mounts_sha = speaker['files'][mounts.name]
            speaker['stage'] = stage_reference_images({vendor: vendor_sha}, policy_probe)
        if args.flashlight:
            from stage_ack_mtp_system import stage_reference_images

            if args.camera:
                from prepare_ack_camera_boot import prepare
            else:
                from prepare_ack_torch_boot import prepare
            cache = 'ack-camera-boot' if args.camera else 'ack-torch-boot'
            (vendor, handoff, mounts), torch = prepare(vendor, handoff, mounts, work / cache)
            vendor_name, vendor_sha = vendor.name, torch['files'][vendor.name]
            handoff_sha = torch['files'][handoff.name]
            mounts_sha = torch['files'][mounts.name]
            torch['stage'] = stage_reference_images({vendor: vendor_sha}, policy_probe)
        motion = None
        if args.motion:
            from capture_lya_motion_calibration import capture
            from prepare_ack_motion_boot import prepare
            from stage_ack_mtp_system import stage_reference_images

            motion_calibration = capture(out / 'motion-calibration')
            (vendor, handoff, mounts), motion = prepare(vendor, handoff, mounts, work / 'ack-motion-boot')
            vendor_name, vendor_sha = vendor.name, motion['files'][vendor.name]
            handoff_sha = motion['files'][handoff.name]
            mounts_sha = motion['files'][mounts.name]
            motion['stage'] = stage_reference_images({vendor: vendor_sha}, policy_probe)
        media = None
        if args.media:
            from prepare_ack_media_boot import prepare
            from stage_ack_mtp_system import stage_reference_images

            (vendor, handoff, mounts), media = prepare(
                vendor, handoff, mounts, work / 'ack-media-boot', mesa_candidate=args.mesa_candidate)
            vendor_name, vendor_sha = vendor.name, media['files'][vendor.name]
            handoff_sha = media['files'][handoff.name]
            mounts_sha = media['files'][mounts.name]
            media['stage'] = stage_reference_images({vendor: vendor_sha}, policy_probe)
        kbase_android = None
        if args.kbase_android:
            from prepare_ack_kbase_android import prepare
            from stage_ack_mtp_system import stage_reference_images

            (vendor, handoff, mounts), kbase_android = prepare(
                vendor, handoff, mounts, work / 'ack-kbase-android',
                foreground_sched=args.foreground_sched)
            vendor_name, vendor_sha = vendor.name, kbase_android['files'][vendor.name]
            handoff_sha = kbase_android['files'][handoff.name]
            mounts_sha = kbase_android['files'][mounts.name]
            kbase_android['stage'] = stage_reference_images({vendor: vendor_sha}, policy_probe)
        art = None
        if args.art_boot:
            from prepare_ack_art_system import prepare
            from stage_ack_mtp_system import stage_reference_images

            (art_system, handoff, mounts), art = prepare(
                vendor, handoff, mounts, args.radio_extension, args.art_boot, work / 'ack-art-boot',
                built_codec_apex=args.codec_build_apex, reuse_system=args.reuse_art_system,
                download_provider=args.download_provider_apk)
            handoff_sha = art['files'][handoff.name]
            mounts_sha = art['files'][mounts.name]
            art['stage'] = stage_reference_images({art_system: art['files'][art_system.name]}, policy_probe)
        watchdog_profile = None
        if args.automatic_system_pm:
            from build_ack_keymint_extended_watchdog import prepare_rtc_return_handoff

            handoff, watchdog_profile = prepare_rtc_return_handoff(handoff, handoff_sha, out / 'rtc-return')
            handoff_sha = watchdog_profile['handoff_sha256']
        reference = ROOT / 'artifacts' / ('kernel-reference-capture-' + REFERENCE_SHA) / 'kernel.img'
        if sha(reference) != REFERENCE_SHA:
            raise RuntimeError('The reference kernel does not match the rollback image.')
        first = out / 'battery-build'
        run(['python3', 'scripts/capture_lya_battery_power_state.py', '--output', str(first)], timeout=90)
        print('2/6 Building the unified kernel with 24 jobs', flush=True)
        env = os.environ.copy()
        env.update(BUILD_JOBS='24', LYA_WIFI_HANDOFF_CPIO=str(handoff))
        env['LYA_CORE_IDLE_TRIAL'] = str(int(args.core_idle) + int(args.cluster_idle))
        if args.foreground_sched:
            env['LYA_FOREGROUND_SCHED'] = '1'
        env.pop('LYA_KBASE_SOURCE', None)
        if kbase_source:
            env['LYA_KBASE_SOURCE'] = str(kbase_source.resolve())
        if args.kbase_runtime_pm:
            env['LYA_KBASE_RUNTIME_PM'] = '1'
            env.setdefault('LYA_GPU_MAX_MHZ', '720')
        if args.motion:
            env['LYA_MOTION_CALIBRATION'] = str(motion_calibration)
        if fingerprint_bundle:
            env['LYA_FINGERPRINT'] = '1'
        if args.flashlight:
            env['LYA_TORCH'] = '1'
        if args.camera:
            env.update(LYA_IMX600_SENSOR_TRIAL='1', LYA_IMX600_CLOCK_TRIAL='1',
                       LYA_IMX600_POWER='1', LYA_HISP200_MEMORY='1', LYA_HISP200_CLOCK_TRIAL='1',
                       LYA_HISP200_BOOT_TRIAL='1', LYA_HISP200_VIDEO='1')
        if bfgx_uart:
            env['LYA_BFGX_UART'] = '1'
        if nfc:
            env['LYA_NFC'] = '1'
        env.pop('LYA_CELLULAR_SOURCE_PROBE', None)
        if args.cellular_source_probe:
            env['LYA_CELLULAR_SOURCE_PROBE'] = str(args.cellular_source_probe.resolve())
        # The matched 500 mA USB system supplies the normal conservative
        # charging path. Thermal emulation remains separately opt-in.
        for name in ('LYA_CHARGE_CONTROL', 'LYA_THERMAL_CONTROL', 'LYA_GPU_THERMAL_CONTROL'):
            env.setdefault(name, '1')
        if args.automatic_system_pm:
            for name in ('LYA_PM_DIAGNOSTIC', 'LYA_USB_SYSTEM_PM', 'LYA_UFS_SYSTEM_PM'):
                if env.get(name) not in (None, '1'):
                    raise ValueError('Automatic system PM conflicts with ' + name)
                env[name] = '1'
            env.setdefault('LYA_PSTORE_DIAGNOSTIC', '1')
        if args.retained_wifi_standby:
            env['LYA_WLAN_WOWLAN'] = '1'
        run(['bash', 'scripts/build_ack_unified_kernel.sh', str(first / 'capture.json'), label], env=env, timeout=3600)
        build = work / 'lya-wifi-private-build'
        image = build / f'kernel-wifi-full-{label}.img'
        manifest = json.loads((build / f'{label}-manifest.json').read_text())
        kbase_runtime_pm = bool(args.kbase_android) and (
            'runtime_pm_patch_sha256' in manifest['unified_inputs']['kbase'])
        if args.kbase_runtime_pm and not kbase_runtime_pm:
            raise RuntimeError('Built kernel does not include requested KBase runtime PM')
        image_sha = sha(image)
        if image_sha != manifest['image_sha256'] or handoff_sha != manifest['handoff_cpio_sha256']:
            raise RuntimeError('The kernel image or handoff archive does not match the build manifest.')
        notes = run(['readelf', '-n', str(build / 'vmlinux')], capture=True).stdout
        match = re.search(r'Build ID:\s*([0-9a-f]+)', notes)
        if not match:
            raise RuntimeError('The built kernel is missing its build ID.')
        kernel_id = match.group(1)
        adb(REFERENCE, 'push', str(image), '/data/local/tmp/lya-user-start.img', timeout=120)
        last = out / 'battery-preflash'
        run(['python3', 'scripts/capture_lya_battery_power_state.py', '--output', str(last)], timeout=90)
        if (first / 'battery-nv-records.bin').read_bytes() != (last / 'battery-nv-records.bin').read_bytes():
            raise RuntimeError('Battery calibration changed after the build. Rerun the command before flashing.')
        boot = json.loads((last / 'capture.json').read_text())['boot_id']
        if not re.fullmatch(r'[0-9a-f-]{36}', boot):
            raise RuntimeError('The reference system returned an invalid boot ID.')
        flash = (ROOT / 'scripts/templates/ack-user-start-flash.sh.in').read_text()
        flash = flash.replace('vendor-display-v1.img', vendor_name).replace(
            '32dc99b3229002bbb46be236651644592c032faeb74a9a1bb55681f01c2df1e3', vendor_sha)
        if args.radio_system:
            flash = flash.replace('system.img', modem_profile['system_name']).replace(
                modem_profile['base_system_sha256'], modem_profile['system_sha256'])
        if args.mtp_system:
            flash = flash.replace('system.img', mtp['system_name']).replace(
                mtp['base_system_sha256'], mtp['system_sha256'])
        if art:
            flash = flash.replace('system.img', art_system.name).replace(
                thermal_profile['system_sha256'], art['files'][art_system.name])
        if args.radio_extension:
            name = modem_profile['extension_name']
            digest = modem_profile['extension_sha256']
            line = 'dd if=/data/local/tmp/lya-user-start.img of=/dev/block/sdd40 bs=1048576\n'
            if flash.count(line) != 1:
                raise RuntimeError('Radio extension preflight requires the verified flash template')
            check = (f'[ "$(sha256sum /data/unencrypted/lya-ack/{name} | cut -d\' \' -f1)" = {digest} ]\n'
                     f'/data/local/tmp/lya-user-fscrypt-probe /data/unencrypted/lya-ack/{name}\n')
            flash = flash.replace(line, check + line)
        flash = flash.replace('@BOOT@', boot).replace('@IMAGE_SHA@', image_sha)
        restore = (ROOT / 'scripts/templates/ack-user-start-restore.sh.in').read_text().replace('@IMAGE_SHA@', image_sha)
        flash_path, restore_path = out / 'flash.sh', out / 'restore.sh'
        flash_path.write_text(flash)
        restore_path.write_text(restore)
        adb(REFERENCE, 'push', str(policy_probe), '/data/local/tmp/lya-user-fscrypt-probe', timeout=30)
        print('3/6 Installing the diagnostic kernel', flush=True)
        shell_file(REFERENCE, flash_path, root=True)
        print('4/6 Booting the diagnostic kernel and restoring the reference kernel', flush=True)
        adb(REFERENCE, 'reboot', timeout=30)
        adb(NATIVE, 'wait-for-device', timeout=180)
        native_boot = adb(NATIVE, 'shell', 'cat', '/proc/sys/kernel/random/boot_id', capture=True, timeout=20).stdout.strip()
        identity = adb(NATIVE, 'shell', 'id', '-u', capture=True, timeout=20).stdout.strip()
        taint = adb(NATIVE, 'shell', 'cat', '/proc/sys/kernel/tainted', capture=True, timeout=20).stdout.strip()
        if not re.fullmatch(r'[0-9a-f-]{36}', native_boot) or identity != '0' or taint != '0':
            raise RuntimeError('The native diagnostic system failed the boot ID, root UID or kernel taint check.')
        device_notes = subprocess.run(['adb', '-s', NATIVE, 'exec-out', 'cat', '/sys/kernel/notes'],
                                      cwd=ROOT, capture_output=True, check=True, timeout=20).stdout
        if build_id(device_notes) != kernel_id:
            raise RuntimeError('The running diagnostic kernel build ID does not match the built image.')
        adb(NATIVE, 'push', str(reference), '/data/local/tmp/lya-reference-kernel.img', timeout=120)
        shell_file(NATIVE, restore_path, native_boot)
        if args.kbase_probe:
            (out / 'kbase-boot.json').write_text(json.dumps({
                'boot_id': native_boot, 'kernel_build_id': kernel_id, 'kernel_sha256': image_sha,
                'inputs': manifest['unified_inputs']['kbase'],
                'job_probe_sha256': sha(out / 'lya-kbase-probe'),
                'egl_bundle_sha256': sha(egl_bundles[0]) if egl_bundles else None,
                'egl_bundle_order_sha256': [sha(bundle) for bundle in egl_bundles],
            }, indent=2) + '\n')
            print('5/6 Probing the Mali Job Manager on read-only native ACK', flush=True)
            probe_kbase(out, native_boot, egl_bundles,
                        manifest['unified_inputs']['kbase']['gpu_max_mhz'])
            print('6/6 Verified EMUI. Probe results saved to', out.relative_to(ROOT), flush=True)
            return
        print('5/6 Enabling safeguards and starting Android', flush=True)
        if args.kbase_android:
            arm_kbase(out, native_boot)
            if kbase_runtime_pm:
                qualify_kbase_runtime_pm(out, native_boot)
        else:
            for name in ('ack_gpu_diag_stage.sh', 'ack_gpu_diag_arm.sh'):
                shell_file(NATIVE, ROOT / 'scripts' / name, native_boot)
        if args.core_idle:
            script = ROOT / 'scripts/ack_native_core_idle_probe.sh'
            log = out / 'core-idle-native.txt'
            core_idle_qualified = False
            try:
                result = adb(NATIVE, 'shell', '-T', 'sh', '-s', '--', native_boot,
                             'cluster' if args.cluster_idle else 'core',
                             input=script.read_text(), capture=True, timeout=30)
            except subprocess.CalledProcessError as error:
                log.write_text(error.stdout + error.stderr)
                if (error.returncode != 3 or
                        'LYA_NATIVE_CORE_IDLE_UNQUALIFIED_AND_DISABLED' not in error.stdout):
                    raise
            except subprocess.TimeoutExpired as error:
                # TimeoutExpired carries bytes even with subprocess text mode.
                log.write_bytes((error.stdout or b'') + (error.stderr or b''))
                raise
            else:
                log.write_text(result.stdout + result.stderr)
                core_idle_qualified = True
            print(log.read_text().strip(), flush=True)
        for script in (str(mounts.relative_to(ROOT)),
                       'scripts/ack_display_backlight_prepare.sh',
                       'scripts/ack_usb_system_pm_test_prepare.sh'):
            extra = ('automatic',) if args.automatic_system_pm and script.endswith('ack_usb_system_pm_test_prepare.sh') else ()
            shell_file(NATIVE, ROOT / script, native_boot, *extra)
        if nfc:
            shell_file(NATIVE, ROOT / 'scripts/ack_nfc_refresh_package_cache.sh', native_boot)
        backend = 'kbase' if args.kbase_android else 'panfrost'
        shell_file(NATIVE, ROOT / 'scripts/ack_gpu_android_handoff_request.sh', native_boot, 'persistent', backend)
        report = ROOT / 'reports' / f'user-android17-{token}.json'
        handoff_report = {'boot_id': native_boot, 'kernel_build_id': kernel_id,
                          'kernel_sha256': image_sha, 'status': 'handoff_requested'}
        if kbase_android:
            handoff_report['kbase_android_profile'] = kbase_android
        if kbase_runtime_pm:
            handoff_report['kbase_runtime_pm_native'] = str(
                (out / 'kbase-runtime-pm-native.txt').relative_to(ROOT))
        if args.core_idle:
            handoff_report['core_idle_native'] = str((out / 'core-idle-native.txt').relative_to(ROOT))
            handoff_report['core_idle_qualified'] = core_idle_qualified
            handoff_report['cluster_idle_trial'] = args.cluster_idle
        report.write_text(json.dumps(handoff_report, indent=2) + '\n')
        print('6/6 Applying the Android diagnostic profile', flush=True)
        profile = ['python3', 'scripts/apply_ack_android_bringup_profile.py', '--device-report', str(report),
                   '--work-dir', str(out), '--clear-perfetto-vm-relay']
        if args.kbase_android:
            profile.append('--huawei-egl')
        if manifest['unified_inputs']['display']['usb_system_pm']:
            profile.append('--usb-rebind-after-suspend')
        if args.automatic_system_pm:
            profile.append('--automatic-system-suspend')
        if args.retained_wifi_standby:
            profile.append('--retained-wifi-standby')
        if args.quiet_runtime:
            profile.append('--quiet-runtime')
        run(profile, timeout=300)
        if nfc:
            nfc_start = ROOT / 'scripts/ack_nfc_start_framework.sh'
            adb(ANDROID, 'shell', '-T', '/system/bin/nsenter', '-t', '1', '-m', '--',
                '/system/bin/sh', '-s', '--', native_boot, input=nfc_start.read_text(), timeout=90)
        result = json.loads(report.read_text())
        result['status'] = 'handoff_and_diagnostic_profile_verified'
        if watchdog_profile:
            result['return_watchdog'] = watchdog_profile
        if args.mtp_system:
            result['mtp_system_profile'] = {key: mtp[key] for key in (
                'system_name', 'system_sha256', 'vendor_name', 'vendor_sha256',
                'handoff_sha256', 'mounts_sha256', 'configfs_rc_sha256')}
        if thermal_profile:
            result['thermal_hal_image_profile'] = {key: thermal_profile[key] for key in
                ('vendor_name', 'vendor_sha256', 'handoff_sha256', 'mounts_sha256')}
        if args.cellular_source_probe:
            result['cellular_handoff_sha256'] = handoff_sha
        if args.radio_system:
            result['radio_system_profile'] = {key: modem_profile[key] for key in (
                'system_name', 'system_sha256', 'mounts_sha256', 'radio_system_manifest_sha256')}
        if args.radio_extension:
            result['radio_extension_profile'] = {key: modem_profile[key] for key in (
                'extension_name', 'extension_sha256', 'mounts_sha256', 'radio_extension_manifest_sha256')}
        if args.radio_vendor:
            result['radio_vendor_profile'] = {key: modem_profile[key] for key in (
                'vendor_name', 'vendor_sha256', 'base_vendor_sha256', 'radio_vendor_manifest_sha256')}

        if speaker:
            result['framework_speaker_profile'] = speaker
        if motion:
            result['motion_profile'] = motion
        if media:
            result['media_profile'] = media
        if art:
            result['art_boot_profile'] = art
        if torch:
            result['camera_profile' if args.camera else 'flashlight_profile'] = torch
        report.write_text(json.dumps(result, indent=2) + '\n')
        if args.radio_startup:
            startup = ['python3', 'scripts/start_ack_android_radio.py', '--device-report', str(report),
                       '--stock-services', str(args.radio_startup.resolve())]
            if args.trustedcore_only:
                startup += ['--trustedcore-only', str(args.trustedcore_only)]
            if args.fingerprint_link_check:
                startup += ['--fingerprint-link-check', str(args.fingerprint_link_check)]
            if args.fingerprint_hal_check:
                startup += ['--fingerprint-hal-check', str(args.fingerprint_hal_check)]
            ui_hold = 0
            if args.fingerprint_framework:
                ui_hold = args.fingerprint_seconds
                startup += ['--fingerprint-framework', str(args.fingerprint_framework.resolve()),
                            '--fingerprint-seconds', str(ui_hold)]
            if args.fingerprint_until_return:
                startup += ['--fingerprint-until-return']
            if args.fingerprint_quiet:
                startup += ['--fingerprint-quiet']
            run(startup, timeout=400 + ui_hold + (150 if ui_hold else 0))
        print('Android 17 has started. The watchdog is active. It returns to the reference system '
              '40 minutes after the GPU gate was armed.', flush=True)
        print('Report saved to', report.relative_to(ROOT), flush=True)


if __name__ == '__main__':
    os.environ['LC_ALL'] = 'C'
    locale.setlocale(locale.LC_MESSAGES, 'C')
    try:
        main()
    except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as exc:
        print(f'Startup aborted: {exc}', file=sys.stderr)
        sys.exit(1)
