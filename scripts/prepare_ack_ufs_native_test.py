#!/usr/bin/env python3
"""Package the combined native UFS/DRM/USB trial after exact host checks."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from elftools.elf.elffile import ELFFile
from ack_geometry import target_build, target_report, target_source
from collect_lya_usb_reference import fdt_nodes
from extract_ack_ufs_mphy_firmware import DATA_SHA, OUTPUT as FW_DATA
from prepare_ack_usb_observe_test import REPORT_STATUSES, verify_host_reports, package_stock
from verify_ack_ufs_resources_device import build_id
from verify_ack_ufs_host import check_inputs
from prepare_ack_usb_startup_initramfs import read_archive

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
TARGETS=('lya_ufs_native','lya_ufs_android','lya_android_init','lya_keymint_test')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def identity(path):
    return {'path':str(path.relative_to(ROOT)),'sha256':sha(path),'bytes':path.stat().st_size}


def canonical(nodes):
    handles={int.from_bytes(props['phandle'],'big'):name for name,props in nodes.items() if 'phandle' in props}
    tuples={'clocks':'#clock-cells','phys':'#phy-cells','hwlocks':'#hwlock-cells'}
    singles={'interrupt-parent','memory-region','hisilicon,pericrg-syscon','hisilicon,sctrl-syscon',
             'hisilicon,pctrl-syscon','hisilicon,usb-misc-syscon','hisilicon,usb-voltage','hisilicon,pmic',
             'usb-phy-supply','lya-vcc-supply'}
    result={}
    for name,props in nodes.items():
        converted={}
        for key,data in props.items():
            if key in ('phandle','linux,phandle'):
                continue
            if key in singles:
                assert len(data)==4
                converted[key]=handles[int.from_bytes(data,'big')]
            elif key in tuples:
                cells=list(struct.unpack('>'+str(len(data)//4)+'I',data));items=[]
                while cells:
                    provider=handles[cells.pop(0)]
                    count=int.from_bytes(nodes[provider][tuples[key]],'big')
                    assert len(cells)>=count
                    items.append((provider,tuple(cells[:count])));del cells[:count]
                converted[key]=items
            else:
                converted[key]=data
        result[name]=converted
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target',choices=TARGETS,default='lya_ufs_native')
    parser.add_argument('--keymint-inputs',type=Path,default=BASE/'keymint-test/kernel-inputs.json')
    args=parser.parse_args();target=args.target
    source=target_source(target)
    out=target_build(target);raw=(out/'Image').read_bytes();packed=(out/'Image.gz').read_bytes()
    assert raw[56:60]==b'ARM\x64' and gzip.decompress(packed)==raw
    config=gzip.decompress(raw[raw.index(b'IKCFG_ST')+8:raw.index(b'IKCFG_ED')])
    assert config==(out.parent/(target+'_config/out_dir/.config')).read_bytes()
    settings=config.decode().splitlines()
    fragments=[ROOT/'device/huawei/lya/ack/ufs/lya_ufs_native.fragment']
    if target in ('lya_ufs_android','lya_android_init'):
        fragments.append(ROOT/'device/huawei/lya/ack/ufs/lya_ufs_android.fragment')
    if target=='lya_android_init':
        fragments.append(ROOT/'device/huawei/lya/ack/ufs/lya_android_init.fragment')
    if target=='lya_keymint_test':
        fragments=[ROOT/'device/huawei/lya/ack/keymint-test/lya_keymint_test.fragment']
    effective={}
    for fragment in fragments:
        for setting in fragment.read_text().splitlines():
            if setting.startswith('CONFIG_'):
                key=setting.split('=',1)[0]
            elif setting.startswith('# CONFIG_') and setting.endswith(' is not set'):
                key=setting.split()[1]
            else:
                continue
            if key in effective and effective[key]!=setting:
                assert target=='lya_android_init' and key in ('CONFIG_CMDLINE','CONFIG_INITRAMFS_SOURCE'), ('Unexpected override',key)
            effective[key]=setting
    for setting in effective.values():
        assert setting in settings,setting
    for setting in ('CONFIG_CFI=y','CONFIG_SHADOW_CALL_STACK=y','CONFIG_ZONE_DMA32=y'):
        assert setting in settings,setting
    assert 'CONFIG_SCSI_UFS_CRYPTO=y' not in settings
    symbols={words[2]:int(words[0],16) for line in (out/'System.map').read_text().splitlines()
             if len(words:=line.split())==3}
    for name in ('lya_platform_probe','lya_platform_driver_init','lya_platform_vops','lya_platform_stop',
                 'lya_display_probe','lya_display_driver_init','lya_drm_fops','ufshcd_init','ufshcd_intr'):
        assert name in symbols,name
    firmware=FW_DATA.read_bytes();assert sha(FW_DATA)==DATA_SHA and len(firmware)==12288
    position=symbols['lya_mphy_image']-symbols['_text']
    assert raw[position:position+12288]==firmware
    offset=symbols['__dtb_start']-symbols['_text'];magic,size=struct.unpack_from('>II',raw,offset)
    assert magic==0xd00dfeed
    dt=raw[offset:offset+size];nodes=fdt_nodes(dt)
    prior=ROOT/'artifacts/kernel-ack-display-326a059dc07f-e070a00e2885/embedded.dtb'
    before=canonical(fdt_nodes(prior.read_bytes()));after=canonical(nodes)
    native='/ufs@ff3c0000'
    extension_manifest=json.loads(args.keymint_inputs.read_text()) if target=='lya_keymint_test' else {}
    base_nodes=nodes
    if extension_manifest.get('battery_power_supply_enabled'):
        from ack_battery_power import verify_tree as verify_power_tree, parameters as power_parameters
        power_settings=extension_manifest['battery_power_parameters']
        _,verified_settings,_=power_parameters(ROOT/power_settings['state_report'])
        assert power_settings==verified_settings
        base_nodes=verify_power_tree(base_nodes,power_settings)
        after=canonical(base_nodes)
    if extension_manifest.get('charger_observer_enabled'):
        assert extension_manifest.get('touchscreen_enabled')
        from test_ack_charger_hardware import verify_tree as verify_charger_tree
        base_nodes=verify_charger_tree(base_nodes)
        after=canonical(base_nodes)
    if extension_manifest.get('battery_temperature_enabled'):
        assert extension_manifest.get('battery_observer_enabled')
        from ack_battery_adc import verify_tree as verify_adc_tree
        base_nodes=verify_adc_tree(base_nodes)
    if extension_manifest.get('battery_observer_enabled'):
        from ack_coul_hardware import verify_tree
        base_nodes=verify_tree(base_nodes)
        after=canonical(base_nodes)
    if extension_manifest.get('touchscreen_enabled'):
        from test_ack_touch_hardware import verify_touch_tree
        verify_touch_tree(base_nodes, packed_widths=bool(extension_manifest.get('touchscreen_packed_widths')))
        # The full tree is checked against the independently compiled touch DT
        # above. Keep the established USB/UFS baseline checks below as well.
        after={name:props for name,props in after.items() if name in before or name==native}
    assert set(after)-set(before)=={native} and not set(before)-set(after)
    before['/usb-clocks']['compatible']=b'hisilicon,kirin980-usb-ufs-clocks\0'
    before['/spmi']['hisilicon,allow-writes']=b''
    before['/spmi/pmic@9']['compatible']=b'hisilicon,hi6421v700-lya-usb-ufs-active\0'
    before['/spmi/pmic@9']['hisilicon,enable-ufs-power-control']=b''
    for name,properties in before.items():
        assert after[name]==properties,('Unexpected DT change',name)
    assert after[native]=={
        'compatible':b'huawei,lya-kirin980-ufs\0',
        'reg':struct.pack('>8I',0,0xff3c0000,0,0x20000,0,0xff3e0000,0,0x1000),
        'reg-names':b'hci\0sysctrl\0','interrupt-parent':'/interrupt-controller@ea000000',
        'interrupts':struct.pack('>3I',0,278,4),
        'clocks':[('/usb-clocks',(7,)),('/usb-clocks',(5,))],
        'clock-names':b'subsystem\0parent\0','hisilicon,sctrl-syscon':'/syscon@fff0a000',
        'hisilicon,pmic':'/spmi/pmic@9','lya-vcc-supply':'/spmi/pmic@9/regulators/ldo15',
        'hisilicon,experimental-cold-ufs':b'','lanes-per-direction':struct.pack('>I',2),'status':b'okay\0'}
    manifest_path=args.keymint_inputs.resolve() if target=='lya_keymint_test' else BASE/'display-port/kernel-inputs.json';manifest=json.loads(manifest_path.read_text())
    for key,prefix in [('prepared_files',source),('parent_inputs',ROOT)]:
        for name,digest in manifest[key].items():
            assert sha(prefix/name)==digest,name
    baseline=manifest['baseline_manifest'];assert sha(ROOT/baseline['path'])==baseline['sha256']
    if target=='lya_keymint_test':
        display=json.loads((ROOT/baseline['path']).read_text())
        for key,prefix in [('prepared_files',BASE/'display-kernel'),('parent_inputs',ROOT)]:
            for name,digest in display[key].items():assert sha(prefix/name)==digest,name
        baseline=display['baseline_manifest'];assert sha(ROOT/baseline['path'])==baseline['sha256']
    ufs_manifest=json.loads((ROOT/baseline['path']).read_text())
    for key,prefix in [('prepared_files',BASE/'ufs-kernel'),('parent_inputs',ROOT)]:
        for name,digest in ufs_manifest[key].items():
            assert sha(prefix/name)==digest,name
    native_source=ROOT/'device/huawei/lya/ack/ufs/lya-ufs-platform.c'
    assert sha(source/'drivers/ufs/host/lya-ufs-platform.c')==sha(native_source)
    logs={'lya_ufs_native':'native-device-build.log','lya_ufs_android':'android-foundation-build.log','lya_android_init':'android-init-build.log'}
    log=manifest_path.parent/'kernel-build.log' if target=='lya_keymint_test' else BASE/'ufs-port'/logs[target];assert 'Build completed successfully' in log.read_text()
    tests={}
    for reportname in ('kernel-ack-ufs-platform-tests','kernel-ack-ufs-host-tests','kernel-ack-ufs-supply-tests',
                 'kernel-ack-ufs-vops-error-tests','kernel-ack-ufs-hce-mapping-tests','kernel-ack-regulator-exclusive-tests',
                 'kernel-ack-display-protocol-tests','kernel-ack-display-demo-tests','kernel-ack-erofs-huawei-tests'):
        path=ROOT/'reports'/(reportname+'.json');report=json.loads(path.read_text());check_inputs(report)
        assert report.get('hardware_tested') is False or reportname.startswith('kernel-ack-display')
        if reportname=='kernel-ack-ufs-vops-error-tests':
            for name,digest in report['tested_patched_core_sha256'].items():
                assert sha(source/name)==digest
        if reportname=='kernel-ack-erofs-huawei-tests':
            assert report['status']=='passed_actual_ack_huawei_vle_mapping_sanitized'
            for name,digest in report['tested_patched_core_sha256'].items():
                assert sha(source/name)==digest
        if reportname=='kernel-ack-regulator-exclusive-tests':
            assert sha(source/'drivers/regulator/core.c')==report['patched_core_sha256']
        tests[reportname]=identity(path)
    handoff=None
    if target=='lya_keymint_test':
        handoff_path=manifest_path
        handoff=manifest
        power_proof=None
        if handoff.get('battery_power_supply_enabled'):
            assert handoff.get('battery_temperature_enabled') and handoff.get('charger_observer_enabled')
            assert 'CONFIG_HUAWEI_LYA_BATTERY_POWER=y' in settings
            for symbol in ('lya_battery_power_probe','lya_battery_coul_read','lya_battery_charger_read'):
                assert symbol in symbols,symbol
            for report_name in ('kernel-ack-battery-lookup-host','kernel-ack-battery-load-host',
                                'kernel-ack-battery-provider-host','kernel-ack-battery-power-host'):
                proof_path=ROOT/'reports'/f'{report_name}.json'
                proof=json.loads(proof_path.read_text());check_inputs(proof)
                assert not proof['hardware_tested']
                tests[report_name]=identity(proof_path)
                if report_name=='kernel-ack-battery-power-host':power_proof=proof
            assert power_proof['property_cases']==25 and power_proof['refresh_cases']==138
            assert power_proof['provider_error_paths_tested'] and power_proof['poll_refresh_paths_tested']
            assert power_proof['invalid_dt_variants_rejected']==10 and power_proof['baseline_full_dt_unchanged']
            for name,digest in power_proof['patched_sources'].items():
                assert sha(source/name)==digest,name
        if handoff.get('charger_observer_enabled'):
            assert 'CONFIG_HUAWEI_LYA_HI6523_OBSERVE=y' in settings
            assert 'lya_hi6523_probe' in symbols
            proof_path=ROOT/'reports/kernel-ack-hi6523-host.json'
            proof=json.loads(proof_path.read_text());check_inputs(proof)
            assert proof['decode_cases']==65536 and proof['sample_cases']==283
            assert proof['rejected_transfer_shapes']==1024 and proof['transfer_cases']==5
            assert not proof['hardware_tested'] and not proof['register_values_written']
            tests['kernel-ack-hi6523-host']=identity(proof_path)
            proof_path=ROOT/'reports/kernel-ack-charger-hardware-host.json'
            proof=json.loads(proof_path.read_text());check_inputs(proof)
            assert proof['resource_cases']==59 and proof['prior_resource_cases_preserved']==34
            assert proof['invalid_dt_variants_rejected']==8
            assert proof['baseline_full_dt_unchanged'] and not proof['hardware_tested']
            assert sha(source/'drivers/soc/hisilicon/lya-touch-resources.c')==proof['patched_resource_sha256']
            from ack_charger_hardware import FILES as charger_files
            for name in ('lya-hi6523-observe.c','lya-hi6523.h'):
                if name=='lya-hi6523-observe.c' and power_proof:
                    # Full provider-patched translation unit checked above.
                    continue
                assert (source/'drivers/soc/hisilicon'/name).read_bytes()==(charger_files/name).read_bytes()
            tests['kernel-ack-charger-hardware-host']=identity(proof_path)
        if handoff.get('battery_temperature_enabled'):
            proof_path=ROOT/'reports/kernel-ack-battery-adc-host.json'
            proof=json.loads(proof_path.read_text());check_inputs(proof)
            assert proof['transport_cases']==45 and proof['decode_cases']==393216
            assert proof['invalid_dt_variants_rejected']==3
            assert proof['original_usb_cfc_functions_unchanged'] and proof['no_second_mmio_owner']
            assert not proof['hardware_tested'] and not proof['temperature_request_sent']
            for name,digest in proof['patched_sources'].items():
                if name=='drivers/soc/hisilicon/lya-coul-observe.c' and power_proof:
                    # Provider include changes this unit; exact final hash checked above.
                    continue
                assert sha(source/name)==digest,name
            for symbol in ('lya_battery_adc_read','devm_lya_battery_adc_get'):assert symbol in symbols,symbol
            tests['kernel-ack-battery-adc-host']=identity(proof_path)
            proof_path=ROOT/'reports/kernel-ack-battery-ntc-host.json'
            proof=json.loads(proof_path.read_text());check_inputs(proof)
            assert proof['valid_adc_codes']==3655 and proof['invalid_codes_rejected']==443
            assert proof['default_table_matches_old_and_modern_sources']
            tests['kernel-ack-battery-ntc-host']=identity(proof_path)
        if handoff.get('battery_observer_enabled'):
            proof_path=ROOT/'reports/kernel-ack-coul-charge-host.json'
            proof=json.loads(proof_path.read_text());check_inputs(proof)
            assert proof['ocv_cases']==196608 and proof['charge_cases']==30000 and proof['net_cases']==30000
            assert proof['anchor_read_cases']==18 and proof['anchor_change_and_io_errors_rejected']
            assert proof['overflow_and_invalid_calibration_rejected'] and not proof['hardware_tested']
            tests['kernel-ack-coul-charge-host']=identity(proof_path)
            assert 'CONFIG_HUAWEI_LYA_COUL_OBSERVE=y' in settings
            assert 'lya_coul_observer_probe' in symbols
            from ack_coul_hardware import FILES as coul_files
            for name in ('lya-coul-observe.c','lya-coul-v700.h'):
                if name=='lya-coul-observe.c' and handoff.get('battery_temperature_enabled'):continue
                assert (source/'drivers/soc/hisilicon'/name).read_bytes()==(coul_files/name).read_bytes()
            for report_name in ('kernel-ack-coul-observer-host','kernel-ack-coul-hardware-host'):
                proof_path=ROOT/'reports'/f'{report_name}.json'
                proof=json.loads(proof_path.read_text());check_inputs(proof)
                assert not proof['hardware_tested']
                assert not proof['soc_temperature_charging_status_implemented']
                tests[report_name]=identity(proof_path)
            assert proof['baseline_dt_unchanged']
        if handoff.get('touchscreen_enabled'):
            proof_path=ROOT/'reports/kernel-ack-touch-hardware-host.json'
            proof=json.loads(proof_path.read_text());check_inputs(proof)
            assert proof['resource_cases']==34 and proof['reset_cases']==12
            assert proof['voltage_tables_match_live_reference_dt'] and not proof['hardware_tested']
            for symbol in ('rmi_i2c_probe','lya_touch_resources_probe','lya_touch_power_probe','pl061_probe'):
                assert symbol in symbols,symbol
            tests['kernel-ack-touch-hardware-host']=identity(proof_path)
            if handoff.get('touchscreen_packed_widths'):
                from ack_rmi_f12_widths import prepare as prepare_widths
                widths_path=ROOT/'reports/kernel-ack-rmi-f12-widths-host.json'
                widths=json.loads(widths_path.read_text());check_inputs(widths)
                assert widths['cases']==131080 and widths['packed_xy_pressure_type_unchanged']
                assert widths['standard_width_behavior_preserved'] and not widths['hardware_tested']
                original=subprocess.check_output(['git','-C',str(BASE/'common'),'show',
                                                 manifest['ack_commit']+':drivers/input/rmi4/rmi_f12.c'])
                assert (source/'drivers/input/rmi4/rmi_f12.c').read_bytes()==prepare_widths(original)
                assert sha(source/'drivers/input/rmi4/rmi_f12.c')==widths['patched_source_sha256']
                assert proof['packed_widths_only_f12_property_differs']
                tests['kernel-ack-rmi-f12-widths-host']=identity(widths_path)
        if handoff.get('art_uffd_enabled',False):
            for setting in ['CONFIG_USERFAULTFD=y','CONFIG_PER_VMA_LOCK=y','CONFIG_SHMEM=y']:
                assert setting in settings,setting
            assert '__arm64_sys_userfaultfd' in symbols
        if handoff.get('ramdata_ext4_profile',False):
            assert handoff['ramdata_size_bytes']==1073741824
            for setting in ['CONFIG_BLK_DEV_RAM=y','CONFIG_BLK_DEV_RAM_COUNT=1',
                            'CONFIG_BLK_DEV_RAM_SIZE=1048576','CONFIG_EXT4_FS=y','CONFIG_FS_VERITY=y']:
                assert setting in settings,setting
        if handoff.get('graphics_handoff'):
            graphics=handoff['graphics_handoff']
            assert 'CONFIG_FUSE_FS=y' in settings
            assert 'fuse_init' in symbols
            if handoff.get('android_compat_time32'):
                assert 'CONFIG_COMPAT=y' in settings and 'CONFIG_COMPAT_32BIT_TIME=y' in settings
                assert '__arm64_sys_futex_time32' in symbols
            item=graphics['host_report']
            assert sha(ROOT/item['path'])==item['sha256']
            proof=json.loads((ROOT/item['path']).read_text());check_inputs(proof)
            assert proof['status']=='prepared_graphics_loop_and_image_gates_host_cases_passed'
            assert proof['cases']==23+2*proof['hash_controls']
            item=graphics['vendor_image']
            assert sha(ROOT/item['path'])==item['sha256']
            tests['kernel-ack-graphics-handoff-host']=identity(ROOT/graphics['host_report']['path'])
        if handoff.get('android_bpf_enabled',False):
            bpf_fragment=ROOT/'device/huawei/lya/ack/keymint-test/android-bpf.fragment'
            assert str(bpf_fragment.relative_to(ROOT)) in handoff['parent_inputs']
            for setting in bpf_fragment.read_text().splitlines():
                if setting.startswith('CONFIG_'):
                    if handoff.get('bpf_jit_start_disabled',False) and setting=='CONFIG_BPF_JIT_ALWAYS_ON=y':
                        setting='# CONFIG_BPF_JIT_ALWAYS_ON is not set'
                    assert setting in settings,setting
            if handoff.get('bpf_jit_start_disabled',False):
                assert 'sysctl.net.core.bpf_jit_enable=0' in next(
                    line for line in settings if line.startswith('CONFIG_CMDLINE='))
            for symbol in ['__arm64_sys_bpf','bpf_int_jit_compile']:
                assert symbol in symbols,symbol
        if handoff.get('android_display_formats',False):
            item=handoff['android_display_formats_host_report']
            assert sha(ROOT/item['path'])==item['sha256']
            proof=json.loads((ROOT/item['path']).read_text())
            assert proof['status']=='actual_drm_blitter_android_rgb_sanitized_tests_passed'
            assert proof['cases']==800 and len(proof['mutations_rejected'])==3
            assert not proof['hardware_tested']
            for name,digest in proof['inputs'].items():assert sha(ROOT/name)==digest,name
            assert sha(source/'drivers/gpu/drm/sysfb/lya-boot-display.c')==proof['patched_driver_sha256']
            assert sha(source/'drivers/gpu/drm/drm_format_helper.c')==proof['patched_core_sha256']
            tests['kernel-ack-display-formats-host']=item
        if handoff.get('android_netfilter_enabled',False):
            netfilter_fragment=ROOT/'device/huawei/lya/ack/keymint-test/android-netfilter.fragment'
            assert str(netfilter_fragment.relative_to(ROOT)) in handoff['parent_inputs']
            for setting in netfilter_fragment.read_text().splitlines():
                if setting.startswith('CONFIG_'):
                    assert setting in settings,setting
            # Android NetworkStats uses AF_KEY socket close as its RCU barrier.
            # Check the linked implementation as well as the requested config.
            for symbol in ['ipt_do_table','ip6t_do_table','pfkey_create','pfkey_release']:
                assert symbol in symbols,symbol
        if handoff.get('hhee_jit_authorization',False):
            assert 'CONFIG_HUAWEI_LYA_HHEE_JIT=y' in settings
            item=handoff['hhee_jit_host_report']
            assert sha(ROOT/item['path'])==item['sha256']
            proof=json.loads((ROOT/item['path']).read_text())
            assert proof['status']=='actual_hhee_helper_sanitized_tests_passed'
            assert proof['mutations_rejected']==3 and proof['hvc_abi_matches_huawei_source']
            for name,digest in proof['inputs'].items():assert sha(ROOT/name)==digest,name
            compiler=(source/'arch/arm64/net/bpf_jit_comp.c').read_text()
            assert compiler.index('bpf_flush_icache(ro_header, ctx.ro_image + ctx.idx);') < compiler.index(
                'lya_hhee_jit_authorize(ro_header, ro_header->size)') < compiler.index(
                'prog->bpf_func = (void *)ctx.ro_image + cfi_get_offset();')
            assert 'bpf_jit_binary_pack_free(ro_header, NULL);' in compiler
            pack_proof_path=ROOT/'reports/kernel-ack-hhee-pack-host.json'
            assert str(pack_proof_path.relative_to(ROOT)) in handoff['parent_inputs']
            pack_proof=json.loads(pack_proof_path.read_text())
            assert pack_proof['status']=='actual_ack_allocator_isolated_lifetime_tests_passed'
            assert pack_proof['shared_page_control_rejected'] and not pack_proof['hardware_tested']
            for name,digest in pack_proof['inputs'].items():assert sha(ROOT/name)==digest,name
            assert sha(source/'kernel/bpf/core.c')==pack_proof['patched_core_sha256']
        if handoff.get('hhee_static_keys_data',False):
            assert handoff['hhee_jit_authorization'] and handoff['android_bpf_enabled']
            assert 'CONFIG_HUAWEI_LYA_HHEE_STATIC_KEYS_DATA=y' in settings
            assert '# CONFIG_JUMP_LABEL is not set' in settings
            arch_kconfig=(source/'arch/arm64/Kconfig').read_text()
            exception='\tselect JUMP_LABEL if !HUAWEI_LYA_HHEE_STATIC_KEYS_DATA\n'
            assert arch_kconfig.count(exception)==1
            assert arch_kconfig.replace(exception,'\tselect JUMP_LABEL\n') == (
                BASE/'display-kernel/arch/arm64/Kconfig').read_text()
            jump_bounds=('__start___jump_table','__stop___jump_table')
            assert (all(name not in symbols for name in jump_bounds) or
                    all(name in symbols for name in jump_bounds) and
                    symbols[jump_bounds[0]]==symbols[jump_bounds[1]])
            with (out/'vmlinux').open('rb') as stream:
                jump_section=ELFFile(stream).get_section_by_name('__jump_table')
                assert jump_section is None or jump_section['sh_size']==0
            control_path=ROOT/'reports/kernel-ack-bpf-sockopt-data-keys-qemu.json'
            control=json.loads(control_path.read_text())
            assert control['status']=='qemu_owned_cgroup_socket_contract_passed'
            assert control['data_static_keys'] and not control['physical_device_used']
            for name,digest in control['inputs'].items():assert sha(ROOT/name)==digest,name
            tests['kernel-ack-bpf-sockopt-data-keys-qemu']=identity(control_path)
        initramfs=source/'usr/lya-keymint-test.cpio'
        assert sha(initramfs)==handoff['cpio']['sha256']==sha(ROOT/handoff['cpio']['path'])
        if handoff['watchdog_seconds']==180:
            assert handoff['changed_cpio_entries']==['sbin/lya-usb-init']
            assert handoff['unchanged_adb_keys_filter_and_watchdog']
        else:
            assert handoff['watchdog_seconds'] in (600,1200,2400) and handoff['unchanged_adb_keys_and_filter']
            assert not handoff['unchanged_adb_keys_filter_and_watchdog']
            expected=['sbin/lya-usb-init','sbin/lya-android-return-watchdog']
            if handoff.get('graphics_handoff'):expected.append('first_stage_ramdisk/fstab.lya')
            assert handoff['changed_cpio_entries']==expected
            watchdog_report=handoff['extended_watchdog']
            assert sha(ROOT/watchdog_report['path'])==watchdog_report['sha256']
            watchdog=json.loads((ROOT/watchdog_report['path']).read_text())
            assert watchdog['seconds']==handoff['watchdog_seconds'] and watchdog['cases']==8
            assert watchdog['status']==f"fixed_{watchdog['seconds']}_second_watchdog_built_and_actual_main_tested"
            for name,digest in watchdog['inputs'].items():assert sha(ROOT/name)==digest,name
            cpio_watchdog=read_archive(initramfs.read_bytes())['sbin/lya-android-return-watchdog'][1]
            assert hashlib.sha256(cpio_watchdog).hexdigest()==watchdog['binary']['sha256']
            assert cpio_watchdog==(ROOT/watchdog['binary']['path']).read_bytes()
        assert 'androidboot.lya_keymint_test=1' in next(s for s in settings if s.startswith('CONFIG_CMDLINE='))
    elif target=='lya_android_init':
        handoff_path=ROOT/'reports/kernel-ack-android-initramfs.json'
        handoff=json.loads(handoff_path.read_text())
        for name,digest in handoff['source_hashes'].items():
            assert sha(ROOT/name)==digest,name
        assert handoff['changed_existing_entries']==['sbin/lya-usb-init']
        assert handoff['added_entries']==sorted(['sbin/lya-android-first-stage','sbin/lya-android-return-watchdog',
            'first_stage_ramdisk','first_stage_ramdisk/fstab.lya','mnt','debug_ramdisk','second_stage_resources'])
        assert handoff['return_watchdog']['seconds']==180
        assert handoff['unchanged_public_key_and_static_pid1_bridge'] and handoff['diagnostic_socket_filter_unchanged']
        initramfs=BASE/'display-kernel/usr/lya-android-initramfs.cpio'
        assert sha(initramfs)==handoff['cpio_sha256']==sha(ROOT/handoff['cpio'])
    else:
        initramfs=BASE/'display-kernel/usr/lya-usb-rebind-initramfs.cpio'
        series=json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
        assert sha(initramfs)==series['generated_files']['usr/lya-usb-rebind-initramfs.cpio']
    assert initramfs.read_bytes() in raw
    pinned={name:sha(out/name) for name in ('Image','Image.gz','vmlinux','System.map')}
    host={name:json.loads(target_report(name,target).read_text()) for name in REPORT_STATUSES}
    coverage=verify_host_reports(host,symbols,settings,target=target,pinned_outputs=pinned,source=source)
    image=package_stock(packed);digest=hashlib.sha256(image).hexdigest()
    prefixes={'lya_ufs_native':'kernel-ack-ufs-native-','lya_ufs_android':'kernel-ack-ufs-android-','lya_android_init':'kernel-ack-android-init-','lya_keymint_test':'kernel-ack-keymint-test-'}
    dest=ROOT/'artifacts'/(prefixes[target]+digest[:12]);dest.mkdir(exist_ok=True)
    demo=ROOT/'artifacts/kernel-ack-display-326a059dc07f-e070a00e2885/lya-drm-demo'
    assert sha(demo)=='e070a00e28854d04bbb1bbe85e813e0f17c33dd260ec771c7714bfce25d6899f'
    outputs={'kernel.img':image,'Image':raw,'Image.gz':packed,'vmlinux':(out/'vmlinux').read_bytes(),
             'System.map':(out/'System.map').read_bytes(),'embedded.dtb':dt,'kernel.config':config,
             'lya-drm-demo':demo.read_bytes()}
    for name,data in outputs.items():
        path=dest/name;assert not path.exists() or path.read_bytes()==data
        path.write_bytes(data)
    with (out/'vmlinux').open('rb') as stream:
        kernel_id=build_id(ELFFile(stream).get_section_by_name('.notes').data())
    report={'status':'host_verified_native_ufs_drm_candidate_not_device_tested','target':target,
            'kernel':identity(dest/'kernel.img'),'kernel_build_id':kernel_id,
            'artifacts':{name:identity(dest/name) for name in outputs},'source_manifest':identity(manifest_path),
            'source_inputs':{str(p.relative_to(ROOT)):sha(p) for p in (Path(__file__),*fragments,native_source,
                ROOT/'scripts/ack_geometry.py',ROOT/'scripts/prepare_ack_usb_observe_test.py',prior)},
            'host_reports':{name:identity(target_report(name,target)) for name in REPORT_STATUSES},
            'driver_tests':tests,'coverage':coverage,'firmware_sha256':DATA_SHA,'build_log':identity(log),
            'hardware_tested':False,'ufs_access_verified':False,'android_boot_verified':False,
            'fallback_kernel_sha256':'8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689',
            'required_ramdisk_sha256':'47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25',
            'limits':['Cold-boot prototype, PWM G1 only; no HS, runtime PM or complete error recovery.',
                      'A failed HCI stop deliberately panics before DMA memory/clocks are released.',
                      'SPMI writes and the UFS controller are enabled only in this explicit native profile.',
                      'The authenticated RAM userspace has no automounter; first storage tests must only read.',
                      'Probe/IRQ/DMA/supplier binding and real UFS behavior are not proven by host tests.']}
    if handoff is not None:
        report['android_handoff_initramfs']=identity(handoff_path)
    encoded=json.dumps(report,indent=2)+'\n'
    target_report('preparation',target).write_text(encoded)
    (dest/'manifest.json').write_text(encoded)
    print('ACK_NATIVE_UFS_CANDIDATE_PREPARED',report['kernel'],'build',kernel_id)


if __name__=='__main__':
    main()
