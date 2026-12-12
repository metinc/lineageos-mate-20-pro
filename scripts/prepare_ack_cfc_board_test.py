#!/usr/bin/env python3
"""Package the explicit CFC board trial with the existing full boot/MMU gates."""
import gzip
import hashlib
import json
from pathlib import Path
import struct

from ack_geometry import target_build, target_report
from collect_lya_usb_reference import fdt_nodes
from extract_ack_ufs_mphy_firmware import DATA_SHA, OUTPUT as FW_DATA
from prepare_ack_usb_observe_test import REPORT_STATUSES, verify_host_reports, package_stock
from prepare_ack_ufs_native_test import identity, sha
from verify_ack_ufs_host import check_inputs
from sync_ack_build import ROOT, WORK


def main():
    target = 'lya_tc_cfc_board'
    build = target_build(target)
    source = WORK / 'tee-kernel'
    proof_path = ROOT / 'reports/kernel-ack-trustedcore-cfc-board-build.json'
    proof = json.loads(proof_path.read_text())
    assert proof['status'] == 'cfc_board_clock_resources_built_not_device_tested'
    assert proof['cfc_device_tree_node_present'] and proof['prior_board_preserved_except_explicit_cfc_additions']
    for name,digest in proof['inputs'].items():
        assert sha(ROOT / name) == digest, name
    for name in ('Image','Image.gz','vmlinux','System.map'):
        assert sha(build / name) == proof['artifacts'][name]['sha256']
    raw, packed = (build / 'Image').read_bytes(), (build / 'Image.gz').read_bytes()
    assert raw[56:60] == b'ARM\x64' and gzip.decompress(packed) == raw
    config = gzip.decompress(raw[raw.index(b'IKCFG_ST')+8:raw.index(b'IKCFG_ED')])
    assert config == (build.parent / (target+'_config/out_dir/.config')).read_bytes()
    settings = config.decode().splitlines()
    for setting in ('CONFIG_CFI=y','CONFIG_SHADOW_CALL_STACK=y','CONFIG_ZONE_DMA32=y',
                    'CONFIG_PSI=y','CONFIG_HUAWEI_LYA_TC_CFC_BOARD=y'):
        assert setting in settings, setting
    symbols = {p[2]:int(p[0],16) for line in (build / 'System.map').read_text().splitlines() if len(p:=line.split()) == 3}
    for symbol in ('lya_platform_probe','lya_display_probe','ufshcd_intr','lya_tc_cfc_probe','lya_cfc_clocks_health'):
        assert symbol in symbols, symbol
    assert sha(FW_DATA) == DATA_SHA
    start = symbols['lya_mphy_image'] - symbols['_text']
    assert raw[start:start+12288] == FW_DATA.read_bytes()
    tests = {}
    for name in ('ufs-platform','ufs-host','ufs-supply','ufs-vops-error','ufs-hce-mapping',
                 'regulator-exclusive','display-protocol','display-demo','erofs-huawei'):
        path = ROOT / ('reports/kernel-ack-'+name+'-tests.json')
        report = json.loads(path.read_text())
        check_inputs(report)
        for relative,digest in report.get('tested_patched_core_sha256',{}).items():
            assert sha(source / relative) == digest, relative
        if name == 'regulator-exclusive':
            assert sha(source / 'drivers/regulator/core.c') == report['patched_core_sha256']
        tests[name] = identity(path)
    # Match the actually built native platform and DRM code to maintained inputs.
    for folder, destination in [('ufs','drivers/ufs/host'),('display','drivers/gpu/drm/sysfb')]:
        for path in (ROOT / ('device/huawei/lya/ack/'+folder)).iterdir():
            if folder == 'display' and not path.name.startswith('lya-boot-display'):
                continue
            if path.suffix in ('.c','.h') and '-test' not in path.name:
                assert sha(source / destination / path.name) == sha(path), path.name
    handoff_path = ROOT / 'reports/kernel-ack-android-initramfs.json'
    handoff = json.loads(handoff_path.read_text())
    for name,digest in handoff['source_hashes'].items():
        assert sha(ROOT / name) == digest, name
    initramfs = source / 'usr/lya-android-initramfs.cpio'
    assert sha(initramfs) == handoff['cpio_sha256'] == sha(ROOT / handoff['cpio'])
    assert initramfs.read_bytes() in raw and handoff['return_watchdog']['seconds'] == 180
    pinned = {name:sha(build / name) for name in ('Image','Image.gz','vmlinux','System.map')}
    reports = {name:json.loads(target_report(name,target).read_text()) for name in REPORT_STATUSES}
    coverage = verify_host_reports(reports,symbols,settings,target=target,pinned_outputs=pinned,source=source)
    image = package_stock(packed)
    digest = hashlib.sha256(image).hexdigest()
    dest = ROOT / ('artifacts/kernel-ack-cfc-board-'+digest[:12])
    dest.mkdir(exist_ok=True)
    offset = symbols['__dtb_start'] - symbols['_text']
    magic,size = struct.unpack_from('>II',raw,offset)
    assert magic == 0xd00dfeed
    dt = raw[offset:offset+size]
    assert '/trustedcore-cfc@ed840000' in fdt_nodes(dt)
    outputs = {'kernel.img':image,'Image':raw,'Image.gz':packed,'kernel.config':config,'embedded.dtb':dt}
    for name,data in outputs.items():
        path = dest / name
        assert not path.exists() or path.read_bytes() == data
        path.write_bytes(data)
    report = {
        'status':'host_verified_cfc_clock_board_candidate_not_device_tested',
        'kernel':identity(dest/'kernel.img'),
        'artifacts':{name:identity(dest/name) for name in outputs},
        'board_build':identity(proof_path),'driver_tests':tests,'coverage':coverage,
        'boot_reports':{name:identity(target_report(name,target)) for name in REPORT_STATUSES},
        'handoff_initramfs':identity(handoff_path),
        'inputs':{str(p.relative_to(ROOT)):sha(p) for p in [Path(__file__),ROOT/'scripts/prepare_ack_usb_observe_test.py',
                  ROOT/'scripts/prepare_ack_ufs_native_test.py',ROOT/'scripts/ack_geometry.py']},
        'fallback_kernel_sha256':'8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689',
        'required_ramdisk_sha256':'47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25',
        'hardware_tested':False,'trace_started':False,'firmware_registration_tested':False,
        'limits':['CFC resource/clock probe only; no trace markers/rules, firmware ring or Keymaster.',
                  'Physical clock/voltage behavior, critical power management and Android UI remain unverified.',
                  'Restore the reference kernel before Android handoff; the unchanged watchdog applies only after handoff.'],
    }
    encoded = json.dumps(report,indent=2)+'\n'
    (dest/'manifest.json').write_text(encoded)
    (ROOT / 'reports/kernel-ack-trustedcore-cfc-board-preparation.json').write_text(encoded)
    print('ACK_CFC_BOARD_CANDIDATE_PREPARED',report['kernel'])


if __name__ == '__main__':
    main()
