#!/usr/bin/env python3
"""Stage the pinned Huawei RNIC sources and compile against the unified ACK output.

Object-only check: no shared build output, boot image, kernel config or phone is
modified. Remaining modem components and hardware operation are not tested.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import gzip
import hashlib
import json
import re
from pathlib import Path
import shlex
import subprocess
import tarfile

ROOT = Path(__file__).resolve().parents[1]
MODEM = Path("drivers/hisi/modem")
DRIVER = MODEM / "tafnew/acore/rnic/driver"
FILES = ("rnic_dev_main.c", "rnic_dev_handle.c", "rnic_dev_config.c", "rnic_ondemand.c")
ARCHIVE_SHA = "3101918165557079aff31d3839b32f398cca5e1a7d481cc41cca4c7d741d9286"
CONFIG_SHA = "9c315e9752ed7452a03ba1ec2cff6007b8b5962126e03e0d981cc9d70ab07fba"
TEEK_AUTH_FLAG = "-DCONFIG_AUTH_ENHANCE"
MOUNT_HEADER = ROOT / "device/huawei/lya/ack/android-init/lya-modem-mount-paths.h"


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="fresh directory under work/")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--appvcom", action="store_true", help="also port and compile the RIL character transport")
    parser.add_argument("--all-modem", action="store_true", help="probe the complete selected AP modem object list; failures are expected during porting")
    parser.add_argument("--packing-baseline", action="store_true", help="stop before the packing patch for a source-only layout comparison")
    parser.add_argument("--packing-only", action="store_true", help="stop after packing patches, before later runtime ports, for layout comparison")
    args = parser.parse_args()
    if args.all_modem and not args.appvcom:
        parser.error("--all-modem requires --appvcom")
    if args.packing_baseline and not args.all_modem:
        parser.error("--packing-baseline requires --all-modem")
    if args.packing_only and (not args.all_modem or args.packing_baseline):
        parser.error("--packing-only requires --all-modem and excludes --packing-baseline")
    out = args.output.resolve()
    if not out.is_relative_to(ROOT / "work"):
        parser.error("build files must remain under work/")
    archive = ROOT / "work/reference/huawei-lya-harmony4/source-archive.download"
    config = ROOT / "evidence/device-20261107T144108Z/kernel-config.gz"
    if sha(archive) != ARCHIVE_SHA or sha(config) != CONFIG_SHA:
        raise SystemExit("Pinned reference input hash mismatch")
    unified = ROOT / "work/lya-wifi-private-build"
    command_file = unified / "kernel/.kthread.o.cmd"
    saved = command_file.read_text().splitlines()[0].split(" := ", 1)[1]
    compiler = shlex.split(saved)
    compiler = compiler[:compiler.index("-c")]
    compiler = [value for value in compiler if not value.startswith(
        ("-Wp,-MMD,", "-DKBUILD_", "-D__KBUILD_"))]
    out.mkdir(parents=True, exist_ok=False)
    source = out / "source"
    source_hashes = {}
    prefix = "Code_Opensource/kernel/"
    with tarfile.open(archive) as tar:
        for member in tar:
            selected = member.name.startswith(prefix + str(MODEM) + "/")
            if args.all_modem:
                selected |= member.name.startswith(prefix + "lib/libc_sec/securec_v2/")
                selected |= member.name.startswith(prefix + "drivers/hisi/tzdriver/")
                selected |= member.name.startswith(prefix + "include/linux/hisi/")
            if not member.isfile() or not selected:
                continue
            relative = Path(member.name[len(prefix):])
            if relative.is_absolute() or ".." in relative.parts:
                raise SystemExit("Invalid archive member")
            target = source / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            raw = tar.extractfile(member).read()
            source_hashes[str(relative)] = hashlib.sha256(raw).hexdigest()
            # Patches use LF; preserve every other byte, including vendor comments.
            target.write_bytes(raw.replace(b"\r\n", b"\n"))
    patches = [ROOT / "patches/ack-modem/0001-port-rnic-netdevice-apis.patch"]
    mount_paths_sha = None
    if args.appvcom:
        patches.append(ROOT / "patches/ack-modem/0002-port-appvcom-startup.patch")
    if args.all_modem:
        patches.append(ROOT / "patches/ack-modem/0003-use-current-kernel-common-headers.patch")
        patches.append(ROOT / "patches/ack-modem/0004-port-icc-ipc-control-apis.patch")
        patches.append(ROOT / "patches/ack-modem/0005-restore-secure-phy-loading.patch")
        patches.append(ROOT / "patches/ack-modem/0006-port-network-manager-control.patch")
        patches.append(ROOT / "patches/ack-modem/0007-port-vos-declarations-and-task-entry-types.patch")
        if not args.packing_baseline:
            patches.append(ROOT / "patches/ack-modem/0008-balance-protocol-header-packing.patch")
            patches.append(ROOT / "patches/ack-modem/0009-balance-remaining-protocol-scopes.patch")
            if not args.packing_only:
                patches.append(ROOT / "patches/ack-modem/0010-port-rnic-manager-startup.patch")
                patches.append(ROOT / "patches/ack-modem/0011-port-ads-startup-and-callbacks.patch")
                patches.append(ROOT / "patches/ack-modem/0012-gate-ads-downlink-and-preserve-nv-defaults.patch")
                patches.append(ROOT / "patches/ack-modem/0013-check-ads-streaming-dma-lifetime.patch")
                patches.append(ROOT / "patches/ack-modem/0014-track-ads-downlink-buffer-ownership.patch")
                patches.append(ROOT / "patches/ack-modem/0015-port-ipf-and-psam-providers.patch")
                patches.append(ROOT / "patches/ack-modem/0016-port-modem-memory-prerequisites.patch")
                patches.append(ROOT / "patches/ack-modem/0017-gate-modem-startup-on-ipc-probe.patch")
                patches.append(ROOT / "patches/ack-modem/0018-bound-secure-firmware-staging.patch")
                patches.append(ROOT / "patches/ack-modem/0019-route-raw-nv-operations-to-private-files.patch")
                patches.append(ROOT / "patches/ack-modem/0020-bind-private-nv-at-persistent-handoff.patch")
                patches.append(ROOT / "patches/ack-modem/0021-gate-phone-modem-start-on-authenticated-load.patch")
                patches.append(ROOT / "patches/ack-modem/0022-use-verified-read-only-firmware-mount.patch")
                patches.append(ROOT / "patches/ack-modem/0023-use-direct-vfs-for-secure-image-files.patch")
                patches.append(ROOT / "patches/ack-modem/0024-port-authenticated-teek-client-objects.patch")
                patches.append(ROOT / "patches/ack-modem/0025-port-trustedcore-authentication-providers.patch")
                patches.append(ROOT / "patches/ack-modem/0026-port-trustedcore-client-lifecycle.patch")
                patches.append(ROOT / "patches/ack-modem/0027-use-ack-timekeeping-for-trustedcore-monitor.patch")
                patches.append(ROOT / "patches/ack-modem/0028-port-trustedcore-notification-lifecycle.patch")
                patches.append(ROOT / "patches/ack-modem/0029-keep-trustedcore-operation-bookkeeping-private.patch")
                patches.append(ROOT / "patches/ack-modem/0030-clean-modem-image-chunks-before-secure-copy.patch")
                patches.append(ROOT / "patches/ack-modem/0031-encode-installed-trustedcore-command-records.patch")
                patches.append(ROOT / "patches/ack-modem/0032-retain-mailbox-on-uncertain-firmware-ownership.patch")
                patches.append(ROOT / "patches/ack-modem/0033-bind-session-keys-to-installed-trustedcore-bootstrap.patch")
                patches.append(ROOT / "patches/ack-modem/0034-use-installed-trustedcore-encrypted-command-layout.patch")
                patches.append(ROOT / "patches/ack-modem/0035-bind-installed-trustedcore-command-authentication.patch")
                patches.append(ROOT / "patches/ack-modem/0036-validate-installed-trustedcore-mailbox-payloads.patch")
                patches.append(ROOT / "patches/ack-modem/0037-bind-trustedcore-notifications-to-installed-cpu0-irq.patch")
                patches.append(ROOT / "patches/ack-modem/0038-port-trustedcore-agent-mailbox-and-mappings.patch")
                patches.append(ROOT / "patches/ack-modem/0039-route-pending-trustedcore-agent-requests.patch")
                patches.append(ROOT / "patches/ack-modem/0040-start-installed-trustedcore-before-client-registration.patch")
                patches.append(ROOT / "patches/ack-modem/0041-serve-installed-trustedcore-requests.patch")
                patches.append(ROOT / "patches/ack-modem/0042-record-trustedcore-open-session-markers.patch")
                patches.append(ROOT / "patches/ack-modem/0043-complete-trustedcore-session-cfc-events.patch")
                patches.append(ROOT / "patches/ack-modem/0044-port-trustedcore-monitor-backend.patch")
                patches.append(ROOT / "patches/ack-modem/0045-build-loader-bsp-providers-on-ack.patch")
                patches.append(ROOT / "patches/ack-modem/0046-persist-cold-patch-record-in-private-userdata.patch")
                patches.append(ROOT / "patches/ack-modem/0047-port-native-nv-providers-to-ack.patch")
                patches.append(ROOT / "patches/ack-modem/0048-open-nv-files-on-pinned-userdata.patch")
                patches.append(ROOT / "patches/ack-modem/0049-confine-nv-validation-and-replacement.patch")
                patches.append(ROOT / "patches/ack-modem/0050-bind-nv-status-and-diagnostics-to-private-userdata.patch")
                patches.append(ROOT / "patches/ack-modem/0051-gate-modem-nv-on-shared-ddr-and-icc.patch")
                patches.append(ROOT / "patches/ack-modem/0052-port-validated-modem-reset-startup.patch")
                patches.append(ROOT / "patches/ack-modem/0053-port-reset-sync-and-secure-call.patch")
                patches.append(ROOT / "patches/ack-modem/0054-port-lya-modem-fiq.patch")
                patches.append(ROOT / "patches/ack-modem/0055-port-shared-ddr-memory-pool.patch")
                patches.append(ROOT / "patches/ack-modem/0056-bind-lya-reset-mailboxes.patch")
                patches.append(ROOT / "patches/ack-modem/0057-validate-rfile-icc-requests.patch")
                patches.append(ROOT / "patches/ack-modem/0058-port-rfile-vfs-and-reset.patch")
                patches.append(ROOT / "patches/ack-modem/0059-bind-modem-version-and-hds-providers.patch")
                patches.append(ROOT / "patches/ack-modem/0060-port-native-diagnostic-report-transport.patch")
                patches.append(ROOT / "patches/ack-modem/0061-bind-socp-platform-startup-on-ack.patch")
                patches.append(ROOT / "patches/ack-modem/0062-use-dma-owned-socp-log-buffer.patch")
                patches.append(ROOT / "patches/ack-modem/0063-port-physical-diagnostic-port-startup.patch")
                patches.append(ROOT / "patches/ack-modem/0064-port-udi-device-and-handle-ownership.patch")
                patches.append(ROOT / "patches/ack-modem/0065-allow-missing-diagnostic-acm-provider.patch")
                patches.append(ROOT / "patches/ack-modem/0066-port-lya-dump-field-map.patch")
                patches.append(ROOT / "patches/ack-modem/0067-port-modem-dump-hook-registry.patch")
                patches.append(ROOT / "patches/ack-modem/0068-bind-modem-loader-to-boot-mode.patch")
                patches.append(ROOT / "patches/ack-modem/0069-bind-modem-boot-control.patch")
                patches.append(ROOT / "patches/ack-modem/0070-bind-lya-hard-timer-resources.patch")
                patches.append(ROOT / "patches/ack-modem/0071-initialize-lya-software-timers.patch")
                patches.append(ROOT / "patches/ack-modem/0072-bind-lya-slice-counters-before-modem-start.patch")
                patches.append(ROOT / "patches/ack-modem/0073-port-hwadp-interrupt-dispatch.patch")
                patches.append(ROOT / "patches/ack-modem/0074-port-modem-power-log-to-ack.patch")
                patches.append(ROOT / "patches/ack-modem/0075-port-dms-control-and-status-to-ack.patch")
                patches.append(ROOT / "patches/ack-modem/0076-declare-packet-skb-and-reset-adapter-helpers.patch")
                patches.append(ROOT / "patches/ack-modem/0077-bind-radio-nv-and-icc-adapters.patch")
                patches.append(ROOT / "patches/ack-modem/0078-port-lyas-at-pid-entry-points.patch")
                patches.append(ROOT / "patches/ack-modem/0079-port-at-packet-sim-and-command-stream.patch")
                patches.append(ROOT / "patches/ack-modem/0080-port-at-packet-flow-and-sim-providers.patch")
                patches.append(ROOT / "patches/ack-modem/0081-port-ppp-diagnostics-and-remaining-modem-helpers.patch")
                patches.append(ROOT / "patches/ack-modem/0082-port-lya-at-settings-and-lte-common.patch")
                patches.append(ROOT / "patches/ack-modem/0083-bind-bastet-and-power-log-providers.patch")
                patches.append(ROOT / "patches/ack-modem/0084-port-baseband-diagnostics-and-sampling-gates.patch")
                patches.append(ROOT / "patches/ack-modem/0085-bind-lya-sim-hotplug-to-ack-pmic.patch")
                patches.append(ROOT / "patches/ack-modem/0086-route-legacy-block-api-to-private-nv.patch")
                patches.append(ROOT / "patches/ack-modem/0087-port-act-character-devices-and-icc-queues.patch")
                patches.append(ROOT / "patches/ack-modem/0088-bind-modem-overcurrent-to-the-lya-pmic.patch")
                patches.append(ROOT / "patches/ack-modem/0089-load-private-dcxo-calibration-at-handoff.patch")
                patches.append(ROOT / "patches/ack-modem/0090-serve-read-only-stock-efuse-ids-to-the-modem.patch")
                patches.append(ROOT / "patches/ack-modem/0091-allow-cellular-startup-without-a-voice-mailbox.patch")
                patches.append(ROOT / "patches/ack-modem/0092-respect-ack-init-section-lifetimes.patch")
                patches.append(ROOT / "patches/ack-modem/0093-use-android-vendor-mounts-for-private-modem-storage.patch")
                patches.append(ROOT / "patches/ack-modem/0094-start-trustedcore-after-recovery-handoff.patch")
                patches.append(ROOT / "patches/ack-modem/0095-report-trustedcore-mailbox-rejection.patch")
                patches.append(ROOT / "patches/ack-modem/0096-allow-lya-trustedcore-notify-with-secondary-cpus-online.patch")
                patches.append(ROOT / "patches/ack-modem/0097-capture-installed-trustedcore-firmware-log.patch")
                patches.append(ROOT / "patches/ack-modem/0098-reserve-trustedcore-mailbox-before-android.patch")
                patches.append(ROOT / "patches/ack-modem/0099-support-emui-teecd-agent-registration.patch")
                patches.append(ROOT / "patches/ack-modem/0100-match-installed-trustedcore-native-policy-abi.patch")
                patches.append(ROOT / "patches/ack-modem/0101-run-guarded-modem-start-in-a-kernel-thread.patch")
                patches.append(ROOT / "patches/ack-modem/0102-match-installed-sim-event-width.patch")
                patches.append(ROOT / "patches/ack-modem/0103-report-unhandled-modem-control-frames.patch")
                patches.append(ROOT / "patches/ack-modem/0104-report-disabled-slot2-to-installed-modem.patch")
                patches.append(ROOT / "patches/ack-modem/0105-trace-modem-file-service-metadata.patch")
                patches.append(ROOT / "patches/ack-modem/0106-trace-unclaimed-icc-receives.patch")
                patches.append(ROOT / "patches/ack-modem/0107-check-dcxo-after-modem-nv-load.patch")
                patches.append(ROOT / "patches/ack-modem/0108-initialize-builtin-modem-after-deferred-probes.patch")
                patches.append(ROOT / "patches/ack-modem/0109-initialize-socp-channels-without-a-physical-port.patch")
                patches.append(ROOT / "patches/ack-modem/0110-serve-lya-slot2-in-sim-only-mode.patch")
                patches.append(ROOT / "patches/ack-modem/0111-decode-the-emui-fingerprint-app-load-request.patch")
                patches.append(ROOT / "patches/ack-modem/0112-decode-the-emui-trustedcore-session-context.patch")
                patches.append(ROOT / "patches/ack-modem/0113-send-the-installed-trustedcore-executable-digest.patch")
                patches.append(ROOT / "patches/ack-modem/0114-decode-the-emui-baikal-app-load-request.patch")
                patches.append(ROOT / "patches/ack-modem/0115-look-up-the-installed-emui-gatekeeper-app.patch")
                patches.append(ROOT / "patches/ack-modem/0116-extend-the-installed-trustedcore-entry-budget.patch")
                patches.append(ROOT / "patches/ack-modem/0117-look-up-the-installed-emui-keymaster-app.patch")
                mount_header = source / "include/linux" / MOUNT_HEADER.name
                mount_header.write_bytes(MOUNT_HEADER.read_bytes())
                mount_paths_sha = sha(mount_header)
                board_api = out / "board-include/linux/soc/hisilicon/lya-usb-voltage.h"
                board_header = ROOT / "device/huawei/lya/ack/usb" / board_api.name
                board_api.parent.mkdir(parents=True, exist_ok=True)
                board_api.write_bytes(board_header.read_bytes())
                pmic_api = out / "board-include/linux/lya-pmic-vbus.h"
                pmic_header = ROOT / "device/huawei/lya/ack/input" / pmic_api.name
                pmic_api.write_bytes(pmic_header.read_bytes())
                compiler.insert(1, "-I" + str(out / "board-include"))
    for patch in patches:
        subprocess.run(["patch", "--batch", "--fuzz=0", "-p1", "-i", str(patch)],
                       cwd=source, check=True, stdout=subprocess.PIPE)
    audit = out / "flags.mk"
    audit.write_text(
        f"srctree := {source}\nOBB_PRODUCT_NAME := kirin980\n"
        "CFG_PLATFORM := kirin980\nTARGET_ARM_TYPE := arm64\nchoose_variant_modem := user\n"
        + gzip.decompress(config.read_bytes()).decode()
        + "\ninclude $(srctree)/drivers/hisi/modem/Makefile\n"
        "$(info FLAGS=$(subdir-ccflags-y) $(ccflags-y) $(EXTRA_CFLAGS) $(KBUILD_CFLAGS))\n"
        "$(info OBJECTS=$(balong_modem-y))\n"
        ".PHONY: audit\naudit:\n")
    make = subprocess.run(["make", "-rR", "--no-print-directory", "-f", str(audit), "audit"],
                          capture_output=True, text=True, check=True)
    (out / "make.stdout").write_text(make.stdout)
    (out / "make.stderr").write_text(make.stderr)
    flags = shlex.split(next(line[6:] for line in make.stdout.splitlines() if line.startswith("FLAGS=")))
    # Huawei's source-relative include paths must not resolve in the reused
    # ACK output directory used as the compiler's working directory.
    flags = ["-I" + str(source / value[2:])
             if value.startswith("-I") and value[2:] and not Path(value[2:]).is_absolute()
             else value for value in flags]
    # This is a kernel-config identity for the external modem source, not a
    # redefinition of generated ACK autoconf or an alternate Linux header tree.
    flags += ["-DCONFIG_HISI_BALONG_MODEM"]
    modem_config = {}
    if args.all_modem:
        local_symbols = set()
        for kconfig in (source / MODEM).rglob("*Kconfig*"):
            if kconfig.is_file():
                local_symbols.update(re.findall(r"^\s*(?:menu)?config\s+(\w+)",
                                                kconfig.read_text(errors="replace"), re.M))
        captured_config = gzip.decompress(config.read_bytes()).decode()
        if not args.packing_baseline and not args.packing_only:
            # Bastet's AP-facing ABI selector is declared outside the modem Kconfig.
            local_symbols.add("HUAWEI_BASTET_COMM_NEW")
        modem_config = {name: value for name, value in re.findall(
            r"^CONFIG_(\w+)=(y|m)$", captured_config, re.M) if name in local_symbols}
        for name, value in modem_config.items():
            flags.append(f"-DCONFIG_{name}{'_MODULE' if value == 'm' else ''}=1")
        flags += ["-I" + str(source / "lib/libc_sec/securec_v2/include"),
                  "-DSECUREC_HAVE_STDARG_H=0", "-I" + str(source / "include"),
                  "-I" + str(source / "drivers/hisi/tzdriver"),
                  "-DCONFIG_TZDRIVER", "-DCONFIG_KERNEL_CLIENT", "-DCONFIG_HISI_SECBOOT_IMG",
                  "-ferror-limit=4"]
        if not args.packing_baseline and not args.packing_only:
            # The TEEK provider uses this flag to add token storage to both client ABI types.
            flags.append(TEEK_AUTH_FLAG)

    def compile_one(name):
        c = source / name
        obj = out / "objects" / name.with_suffix(".o")
        obj.parent.mkdir(parents=True, exist_ok=True)
        cmd = compiler + flags + ['-DKBUILD_MODNAME="balong_modem"',
            f'-DKBUILD_BASENAME="{c.stem}"', '-D__KBUILD_MODNAME=kmod_balong_modem',
            '-DKBUILD_MODFILE="drivers/hisi/modem/balong_modem"',
            "-c", "-o", str(obj), str(c)]
        result = subprocess.run(cmd, cwd=unified, capture_output=True, text=True, timeout=60)
        log = obj.with_suffix(".log")
        log.write_text(result.stdout + result.stderr)
        return {"source": str(name), "original_sha256": source_hashes.get(str(name)),
                "patched_sha256": sha(c), "argv": cmd, "exit_code": result.returncode,
                "log": str(log.relative_to(ROOT)), "log_sha256": sha(log),
                "first_error": next((line.split("error:", 1)[1].strip()
                                     for line in result.stderr.splitlines() if "error:" in line), None),
                "object_sha256": sha(obj) if obj.exists() else None}

    files = [DRIVER / name for name in FILES]
    if args.appvcom:
        files.append(MODEM / "tafnew/acore/appvcom/src/AppVcomDev.c")
        layout = source / "appvcom-layout.c"
        layout.write_text('''#include "PsTypeDef.h"
#include "vos.h"
#include "PsCommonDef.h"
#include "AppVcomDev.h"
#include "TafTypeDef.h"
#include "AtTypeDef.h"
#include "AtMntn.h"
#pragma pack()
#define CHECK_MEMBER(member, type) \\
_Static_assert(offsetof(APP_VCOM_DEV_ENTITY_STRU, member) % __alignof__(type) == 0, #member)
CHECK_MEMBER(pstAppVcomDev, struct cdev *);
CHECK_MEMBER(Read_Wait, wait_queue_head_t);
CHECK_MEMBER(Write_Wait, wait_queue_head_t);
CHECK_MEMBER(stMsgSendSem, struct semaphore);
CHECK_MEMBER(stWrtSem, struct semaphore);
CHECK_MEMBER(stRdWakeLock, struct wakeup_source *);
CHECK_MEMBER(stMutex, struct mutex);
_Static_assert(__alignof__(APP_VCOM_DEV_ENTITY_STRU) >= __alignof__(struct mutex), "entity alignment");
_Static_assert(__alignof__(APP_VCOM_DEV_CTX_STRU) >= __alignof__(void *), "context alignment");
_Static_assert(sizeof(APP_VCOM_DEV_INDEX_UINT8) == 1, "port index ABI");
''')
        files.append(Path("appvcom-layout.c"))
    if args.all_modem:
        objects = next(line[8:].split() for line in make.stdout.splitlines() if line.startswith("OBJECTS="))
        files = list(dict.fromkeys(MODEM / (name[:-2] + ".c") for name in objects))
        files.append(Path("appvcom-layout.c"))
        (source / "nmctrl-layout.c").write_text('''#pragma pack(push, 4)
#include "NetMgrCtrlVcom.h"
#pragma pack(pop)
_Static_assert(__alignof__(NM_CTRL_CTX_STRU) >= __alignof__(struct mutex), "context alignment");
_Static_assert(offsetof(NM_CTRL_CTX_STRU, stReadInq) % __alignof__(wait_queue_head_t) == 0, "waitqueue");
_Static_assert(offsetof(NM_CTRL_CTX_STRU, stListLock) % __alignof__(struct mutex) == 0, "mutex");
_Static_assert(offsetof(NM_CTRL_CTX_STRU, stListHead) % __alignof__(struct list_head) == 0, "list");
_Static_assert(__alignof__(NM_CTRL_CDEV_DATA_STRU) >= __alignof__(struct list_head), "message list");
''')
        files.append(Path("nmctrl-layout.c"))
        if not args.packing_baseline and not args.packing_only:
            (source / "rnic-manager-layout.c").write_text('''#pragma pack(push, 4)
#include "RnicCtx.h"
#pragma pack(pop)
_Static_assert(__alignof__(RNIC_PS_IFACE_INFO_STRU) >= __alignof__(IMM_ZC_HEAD_STRU), "packet queue alignment");
_Static_assert(offsetof(RNIC_PS_IFACE_INFO_STRU, stImsQue) % __alignof__(IMM_ZC_HEAD_STRU) == 0, "packet queue offset");
_Static_assert(__alignof__(RNIC_IFACE_CTX_STRU) >= __alignof__(IMM_ZC_HEAD_STRU), "interface array alignment");
_Static_assert(sizeof(RNIC_IFACE_CTX_STRU) % __alignof__(IMM_ZC_HEAD_STRU) == 0, "interface array stride");
_Static_assert(offsetof(RNIC_IFACE_CTX_STRU, stPsIfaceInfo) % __alignof__(IMM_ZC_HEAD_STRU) == 0, "nested interface offset");
_Static_assert(__alignof__(RNIC_CTX_STRU) >= __alignof__(void *), "manager alignment");
_Static_assert(offsetof(RNIC_CTX_STRU, stOnDemandDisconnWakeLock) % __alignof__(void *) == 0, "wakeup pointer offset");
''')
            files.append(Path("rnic-manager-layout.c"))
            (source / "ads-layout.c").write_text('''#pragma pack(push, 4)
#include "AdsCtx.h"
#include "AdsFilter.h"
#pragma pack(pop)
#define MEMBER_ALIGNED(record, member, type) \\
_Static_assert(offsetof(record, member) % __alignof__(type) == 0, #record "." #member)
_Static_assert(__alignof__(ADS_UL_QUEUE_STRU) >= __alignof__(SPINLOCK_STRU), "UL lock alignment");
_Static_assert(__alignof__(ADS_UL_QUEUE_STRU) >= __alignof__(void *), "UL queue alignment");
MEMBER_ALIGNED(ADS_UL_QUEUE_STRU, stSpinLock, SPINLOCK_STRU);
MEMBER_ALIGNED(ADS_UL_CTX_STRU, astAdsUlQueue, ADS_UL_QUEUE_STRU);
_Static_assert(__alignof__(ADS_UL_CTX_STRU) >= __alignof__(ADS_UL_QUEUE_STRU), "UL array alignment");
_Static_assert(sizeof(ADS_UL_QUEUE_STRU) % __alignof__(ADS_UL_QUEUE_STRU) == 0, "UL array stride");
MEMBER_ALIGNED(ADS_SPEC_CTX_STRU, stAdsUlCtx, ADS_UL_CTX_STRU);
_Static_assert(__alignof__(ADS_SPEC_CTX_STRU) >= __alignof__(ADS_UL_CTX_STRU), "instance alignment");
MEMBER_ALIGNED(ADS_IPF_MEM_POOL_STRU, stQue, IMM_ZC_HEAD_STRU);
_Static_assert(__alignof__(ADS_IPF_MEM_POOL_STRU) >= __alignof__(IMM_ZC_HEAD_STRU), "pool queue alignment");
MEMBER_ALIGNED(ADS_IPF_CTX_STRU, stUlSrcMemFreeQue, IMM_ZC_HEAD_STRU);
MEMBER_ALIGNED(ADS_IPF_CTX_STRU, stIpfFilterQue, IMM_ZC_HEAD_STRU);
MEMBER_ALIGNED(ADS_IPF_CTX_STRU, stAdqSpinLock, SPINLOCK_STRU);
MEMBER_ALIGNED(ADS_IPF_CTX_STRU, stUlBdWakeLock, struct wakeup_source *);
MEMBER_ALIGNED(ADS_IPF_CTX_STRU, stDlRdWakeLock, struct wakeup_source *);
MEMBER_ALIGNED(ADS_IPF_CTX_STRU, stRxWakeLock, struct wakeup_source *);
MEMBER_ALIGNED(ADS_IPF_CTX_STRU, stTxWakeLock, struct wakeup_source *);
_Static_assert(__alignof__(ADS_IPF_CTX_STRU) >= __alignof__(IMM_ZC_HEAD_STRU), "IPF queue alignment");
MEMBER_ALIGNED(ADS_CTX_STRU, astAdsSpecCtx, ADS_SPEC_CTX_STRU);
MEMBER_ALIGNED(ADS_CTX_STRU, stAdsIpfCtx, ADS_IPF_CTX_STRU);
_Static_assert(__alignof__(ADS_CTX_STRU) >= __alignof__(ADS_IPF_CTX_STRU), "context alignment");
_Static_assert(sizeof(ADS_IMM_MEM_CB_STRU) <= sizeof(((IMM_ZC_STRU *)0)->cb), "skb control buffer capacity");
MEMBER_ALIGNED(ADS_FILTER_NODE_STRU, stList, HI_LIST_S);
_Static_assert(__alignof__(ADS_FILTER_NODE_STRU) >= __alignof__(HI_LIST_S), "filter node alignment");
MEMBER_ALIGNED(ADS_FILTER_CTX_STRU, astLists, HI_LIST_S);
_Static_assert(__alignof__(ADS_FILTER_CTX_STRU) >= __alignof__(HI_LIST_S), "filter list alignment");
#if FEATURE_ON == FEATURE_PC5_DATA_CHANNEL
MEMBER_ALIGNED(ADS_PC5_CTX_STRU, stUlQueue, IMM_ZC_HEAD_STRU);
_Static_assert(__alignof__(ADS_PC5_CTX_STRU) >= __alignof__(IMM_ZC_HEAD_STRU), "PC5 queue alignment");
#endif
''')
            files.append(Path("ads-layout.c"))
    with ThreadPoolExecutor(max_workers=24) as pool:
        results = list(pool.map(compile_one, files))
    (out / "commands.json").write_text(json.dumps(results, indent=2) + "\n")
    report = {
        "status": ("selected_modem_objects_compile_passed" if args.all_modem else
                   "rnic_appvcom_objects_compile_passed" if args.appvcom else "rnic_objects_compile_passed")
                  if all(r["exit_code"] == 0 for r in results) else "compile_failed",
        "archive_sha256": ARCHIVE_SHA, "reference_config_sha256": CONFIG_SHA,
        "unified_config_sha256": sha(unified / ".config"),
        "compiler_command_input_sha256": sha(command_file),
        "patches": {str(patch.relative_to(ROOT)): sha(patch) for patch in patches},
        "selected_modem_kconfig": modem_config,
        "vendor_cflags": flags,
        "mount_paths_sha256": mount_paths_sha,
        "commands": str((out / "commands.json").relative_to(ROOT)),
        "commands_sha256": sha(out / "commands.json"),
        "objects": [{key: value for key, value in row.items() if key != "argv"} for row in results],
        "first_error_counts": dict(Counter(row["first_error"] for row in results if row["first_error"])),
        "limitations": ["Object-only, no complete modem link, image build or device boot.",
                        "RNIC manager, IPF and firmware transport integration remain incomplete.",
                        "No cellular interfaces or traffic established on ACK.",
                        "Current unified ACK configuration; optional offload configurations are not tested."],
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(report["status"])
    if report["status"] == "compile_failed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
