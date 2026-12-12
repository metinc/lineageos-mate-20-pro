#!/usr/bin/env python3
"""Prepare a separate ACK CFC integration checkout; never change prior kernels."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
SOURCE = BASE / 'tee-kernel'
FILES = ROOT / 'device/huawei/lya/ack/tee'
MANIFEST = BASE / 'tee-port/kernel-inputs.json'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def cfc_linker_script(text):
    marker = '\t. = ALIGN(SEGMENT_ALIGN);\n\t_etext = .;'
    rodata = '\tRO_DATA(PAGE_SIZE)\n'
    sections = 'SECTIONS\n{'
    if any(text.count(anchor) != 1 for anchor in (marker, rodata, sections)):
        raise ValueError('Unexpected ARM64 CFC linker script anchors')
    text = text.replace(sections, '#include "lya-trustedcore-cfc.lds.h"\n\n' + sections)
    text = text.replace(marker, '\tLYA_TC_CFC_TEXT\n\n' + marker)
    return text.replace(rodata, rodata + '\tLYA_TC_CFC_DATA\n')


def main():
    baseline_path = BASE / 'display-port/kernel-inputs.json'
    baseline = json.loads(baseline_path.read_text())
    pin = json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
    assert baseline['ack_commit'] == pin
    for name,digest in baseline['prepared_files'].items():
        assert sha(BASE / 'display-kernel' / name) == digest, name
    for name,digest in baseline['parent_inputs'].items():
        assert sha(ROOT / name) == digest, name
    if MANIFEST.exists():
        previous = json.loads(MANIFEST.read_text())
        for name,digest in previous['prepared_files'].items():
            assert sha(SOURCE / name) == digest, 'Unrecorded CFC source edit: ' + name
    if not SOURCE.exists():
        subprocess.run(['git', 'clone', '--shared', '--no-checkout', str(BASE / 'common'), str(SOURCE)], check=True)
        subprocess.run(['git', '-C', str(SOURCE), 'checkout', '--detach', pin], check=True)
    assert subprocess.check_output(['git','-C',str(SOURCE),'rev-parse','HEAD'],text=True).strip() == pin
    overlays = {name:(BASE / 'display-kernel' / name).read_bytes() for name in baseline['prepared_files']}
    components = ('lya-trustedcore-cfc.c','lya-trustedcore-cfc.h','lya-trustedcore-cfc-core.h',
                  'lya-trustedcore-abi.h','lya-trustedcore-bootstrap.c','lya-trustedcore-bootstrap.h',
                  'lya-trustedcore-cfc-sequence.c','lya-trustedcore-cfc-sequence.h',
                  'lya-trustedcore-ring.c','lya-trustedcore-ring.h',
                  'lya-trustedcore-smc.c','lya-trustedcore-smc.h',
                  'lya-trustedcore-secs.c','lya-trustedcore-secs.h',
                  'lya-trustedcore-startup.c','lya-trustedcore-startup.h','lya-trustedcore-startup-native.c',
                  'lya-trustedcore-crypto.c','lya-trustedcore-crypto.h','lya-trustedcore-crypto-native.c',
                  'lya-trustedcore-session.c','lya-trustedcore-session.h',
                  'lya-trustedcore-mailbox.c','lya-trustedcore-mailbox.h','lya-trustedcore-mailbox-native.c',
                  'lya-trustedcore-dispatch.c','lya-trustedcore-dispatch.h',
                  'lya-trustedcore-exchange.c','lya-trustedcore-exchange.h',
                  'lya-trustedcore-exchange-native.c',
                  'lya-trustedcore-notify.c','lya-trustedcore-notify.h',
                  'lya-trustedcore-wait.c','lya-trustedcore-wait.h',
                  'lya-trustedcore-notify-worker.c','lya-trustedcore-notify-worker.h','lya-trustedcore-notify-irq.c',
                  'lya-trustedcore-shadow.c','lya-trustedcore-shadow.h','lya-trustedcore-shadow-native.c',
                  'lya-trustedcore-agent.c','lya-trustedcore-agent.h',
                  'lya-trustedcore-auth.c','lya-trustedcore-auth.h','lya-trustedcore-command-auth.h',
                  'lya-trustedcore-token.c','lya-trustedcore-token.h')
    for name in components:
        overlays['drivers/soc/hisilicon/'+name] = (FILES / name).read_bytes()
    overlays['include/linux/soc/hisilicon/lya-trustedcore-cfc.h'] = (FILES / 'lya-trustedcore-cfc.h').read_bytes()
    overlays['arch/arm64/kernel/lya-trustedcore-cfc.lds.h'] = (FILES / 'lya-trustedcore-cfc.lds.h').read_bytes()
    linker = 'arch/arm64/kernel/vmlinux.lds.S'
    text = overlays.get(linker, (BASE / 'common' / linker).read_bytes()).decode()
    overlays[linker] = cfc_linker_script(text).encode()
    cfc_dt = ('kirin980-lya-cfc.dts', 'kirin980-lya-cfc.dtsi')
    for name in cfc_dt:
        overlays['arch/arm64/boot/dts/hisilicon/' + name] = (FILES / name).read_bytes()
    overlays['arch/arm64/boot/dts/hisilicon/Makefile'] += b'\ndtb-$(CONFIG_HUAWEI_LYA_TC_CFC) += kirin980-lya-cfc.dtb\n'
    arm64 = 'arch/arm64/Kconfig'
    marker = 'config BUILTIN_DTB_NAME\n\tstring\n'
    assert overlays[arm64].count(marker.encode()) == 1
    overlays[arm64] = overlays[arm64].replace(marker.encode(),
        (marker+'\tdefault "hisilicon/kirin980-lya-cfc" if HUAWEI_LYA_TC_CFC_BOARD\n').encode())
    kconfig = 'drivers/soc/hisilicon/Kconfig'
    addition = '''config HUAWEI_LYA_TC_CFC
	bool "Kirin980 TrustedCore CPU0 CFC trace component"
	depends on ARM64 && OF && COMMON_CLK && HAS_IOMEM
	help
	  Compile the four Linux-owned trace blocks of the measured LYA path.
	  Requires an explicit board node and prepared CFC clock providers.
	  No firmware registration, seqlock protocol, session or Keymaster is
	  implemented by this component. Initial profile is CPU0-only and
	  boot-lifetime, without runtime power management or hot removal.

'''
    addition += '''config HUAWEI_LYA_TC_CFC_BOARD
	bool "Explicit LYA CFC resource/clock board trial"
	depends on HUAWEI_LYA_TC_CFC && HUAWEI_LYA_UFS_NATIVE_STAGE
	help
	  Select the separate CPU0 CFC board DT. No firmware registration
	  or trace starts automatically. Prior Android DT remains the default.

'''
    addition += '''config HUAWEI_LYA_TC_BOOTSTRAP
	bool "LYA TrustedCore bootstrap, shared ring and CFC sequence protocol"
	depends on HUAWEI_LYA_TC_CFC
	help
	  Compile the actual wire metadata/response, shared ring and bounded sequence
	  protocol. No initcall, SMC, firmware registration or user interface
	  is installed. Real client markers and transport are still required.

'''
    assert overlays[kconfig].count(b'endmenu') == 1
    overlays[kconfig] = overlays[kconfig].replace(b'endmenu', addition.encode()+b'endmenu')
    makefile = 'drivers/soc/hisilicon/Makefile'
    overlays[makefile] += b'\nobj-$(CONFIG_HUAWEI_LYA_TC_CFC) += lya-trustedcore-cfc.o\n'
    overlays[makefile] += b'obj-$(CONFIG_HUAWEI_LYA_TC_BOOTSTRAP) += lya-trustedcore-exchange.o lya-trustedcore-exchange-native.o\n'
    overlays[makefile] += b'obj-$(CONFIG_HUAWEI_LYA_TC_BOOTSTRAP) += lya-trustedcore-bootstrap.o lya-trustedcore-cfc-sequence.o lya-trustedcore-ring.o lya-trustedcore-smc.o lya-trustedcore-secs.o lya-trustedcore-startup.o lya-trustedcore-startup-native.o lya-trustedcore-crypto.o lya-trustedcore-crypto-native.o lya-trustedcore-session.o lya-trustedcore-mailbox.o lya-trustedcore-mailbox-native.o lya-trustedcore-dispatch.o lya-trustedcore-notify.o lya-trustedcore-wait.o lya-trustedcore-notify-worker.o lya-trustedcore-notify-irq.o lya-trustedcore-shadow.o lya-trustedcore-shadow-native.o lya-trustedcore-agent.o lya-trustedcore-auth.o lya-trustedcore-token.o\n'
    changed = set(subprocess.check_output(['git','-C',str(SOURCE),'diff','--name-only'],text=True).splitlines())
    changed.update(subprocess.check_output(['git','-C',str(SOURCE),'ls-files','--others','--exclude-standard'],text=True).splitlines())
    assert changed <= overlays.keys(), changed-overlays.keys()
    for name,data in overlays.items():
        target = SOURCE / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    package = BASE / 'devices/huawei/lya/tee'
    if not package.exists():
        package.symlink_to(FILES, target_is_directory=True)
    assert package.resolve() == FILES
    # Kleaf checks fragments separately, so compose an explicit board profile
    # rather than silently overriding the prior profile's BUILTIN_DTB_NAME.
    board_fragment = (ROOT / 'device/huawei/lya/ack/ufs/lya_android_init_full.fragment').read_text()
    original = 'CONFIG_BUILTIN_DTB_NAME="hisilicon/kirin980-lya-ufs-native"'
    assert board_fragment.count(original) == 1
    board_fragment = board_fragment.replace(original, 'CONFIG_BUILTIN_DTB_NAME="hisilicon/kirin980-lya-cfc"')
    board_fragment += (FILES / 'lya_tc_cfc_compile.fragment').read_text()
    board_fragment += 'CONFIG_HUAWEI_LYA_TC_CFC_BOARD=y\n'
    (FILES / 'lya_tc_cfc_board.fragment').write_text(board_fragment)
    inputs = [Path(__file__), *(FILES / name for name in cfc_dt), FILES / 'lya_tc_cfc_board.fragment', FILES / 'BUILD.bazel', FILES / 'lya_tc_cfc_compile.fragment', FILES / 'lya_tc_bootstrap_compile.fragment',
              *[FILES / n for n in (*components, 'lya-trustedcore-cfc.lds.h')]]
    manifest = dict(ack_commit=pin, baseline_manifest=dict(path=str(baseline_path.relative_to(ROOT)),sha256=sha(baseline_path)),
                    prepared_files={name:sha(SOURCE/name) for name in sorted(overlays)},
                    parent_inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                    scope='Separate CFC compile and opt-in board targets; board target prepares clocks only, no trace or firmware calls')
    MANIFEST.write_text(json.dumps(manifest,indent=2)+'\n')
    print('ACK_TEE_CHECKOUT_PREPARED',len(overlays),'files')


if __name__ == '__main__':
    main()
