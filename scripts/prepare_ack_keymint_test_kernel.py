#!/usr/bin/env python3
"""Prepare an isolated kernel/supervisor for the separately pinned KeyMint image."""
import hashlib
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import re
import prepare_ack_usb_initramfs as runtime
from prepare_ack_usb_startup_initramfs import read_archive
from check_image import Ext4
from test_ack_return_watchdog import WATCHDOG_CASES

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
WORK=BASE/'keymint-test'
SOURCE=BASE/'keymint-kernel'
FILES=ROOT/'device/huawei/lya/ack/keymint-test'


def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    global WORK
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir',type=Path,default=WORK)
    parser.add_argument('--image-report',type=Path,default=ROOT/'reports/kernel-ack-keymint-software-test-image.json')
    parser.add_argument('--image-hashes',type=Path,default=ROOT/'work/keymint-software-test/image/image-file-hashes.json')
    parser.add_argument('--report',type=Path,default=ROOT/'reports/kernel-ack-keymint-test-kernel-inputs.json')
    parser.add_argument('--previous-inputs',type=Path,default=BASE/'keymint-test/kernel-inputs.json')
    parser.add_argument('--discard-obsolete-prepared-files',action='store_true',
                        help='Remove only hash-verified untracked files from the previous generated overlay')
    parser.add_argument('--extended-watchdog-report',type=Path)
    parser.add_argument('--android-bpf',action='store_true')
    parser.add_argument('--android-netfilter',action='store_true',
                        help='Include the pinned ACK GKI classic Netfilter configuration required by netd')
    parser.add_argument('--android-display-formats',action='store_true',
                        help='Enable tested Android RGB scanout formats and the paired red/blue converter')
    parser.add_argument('--graphics-vendor-report',type=Path,
                        help='Opt in to the verified modern graphics vendor and paired system image')
    parser.add_argument('--graphics-check-report',type=Path,
                        help='Use a separately verified graphics-image check report')
    parser.add_argument('--audio-stub',action='store_true',
                        help='Use the AOSP reference Audio HAL with simulated input and ignored output')
    parser.add_argument('--bpf-jit-start-disabled',action='store_true',
                        help='Diagnostic only: keep the interpreter until JIT is enabled from USB')
    parser.add_argument('--hhee-jit',action='store_true')
    parser.add_argument('--touchscreen',action='store_true',
                        help='Add experimental LYA touch resources and the firmware-shared RMI4 transport')
    parser.add_argument('--touchscreen-packed-widths',action='store_true',
                        help='Decode Huawei protocol-2 Wx/Wy nibbles on the opted-in F12 function')
    parser.add_argument('--battery-observer',action='store_true',
                        help='Add read-only calibrated V700 Coul samples without an Android battery percentage')
    parser.add_argument('--battery-temperature',action='store_true',
                        help='Add an explicit battery-channel HKADC query through the existing shared IPC owner')
    parser.add_argument('--charger-observer',action='store_true',
                        help='Add fixed read-only Hi6523 status on I2C6 using the shared touch resource provider')
    parser.add_argument('--experimental-cpu-dvfs', action='store_true',
                        help='Enable prototype CPU vote clocks with thermal guard and cpufreq-dt')
    parser.add_argument('--experimental-gpu-power-api', action='store_true',
                        help='Compile gated GPU mailbox and minimum vote API; no GPU consumer is enabled')
    parser.add_argument('--experimental-gpu-resources', action='store_true',
                        help='Compile experimental GPU clock/regulator provider without enabling it in DT')
    parser.add_argument('--experimental-gpu-opp-208', action='store_true',
                        help='Use the reference 208 MHz GPU vote in a guarded diagnostic boot')
    parser.add_argument('--experimental-gpu-panfrost', action='store_true',
                        help='Compile Panfrost and add disabled Kirin980 board nodes')
    parser.add_argument('--experimental-gpu-diag-gate', action='store_true',
                        help='Compile an optional one-way probe gate for GPU and DSS IRQ diagnostics')
    parser.add_argument('--experimental-gpu-diag-supervisor', action='store_true',
                        help='Compile PID1 recovery checks and watchdog-gated diagnostic probe arming')
    parser.add_argument('--experimental-gpu-diag-dt', action='store_true',
                        help='Include watchdog-gated GPU/direct-display diagnostic device-tree nodes')
    parser.add_argument('--experimental-gpu-android-handoff', action='store_true',
                        help='Allow guarded Android handoff after GPU/display probe for a recycle trial')
    parser.add_argument('--experimental-ldi-clock-resources', action='store_true',
                        help='Build the opt-in LDI voltage and inherited PPLL2 resources; no DT activation')
    parser.add_argument('--experimental-ldi-clock-diag', action='store_true',
                        help='Enable the guarded LDI clock switch diagnostic')
    parser.add_argument('--experimental-dss-lpae', action='store_true',
                        help='Compile private DSS LPAE builder, without programming the display')
    parser.add_argument('--experimental-dss-irq', action='store_true',
                        help='Compile the PDP interrupt source and add its disabled DT node')
    parser.add_argument('--experimental-dss-irq-trace', action='store_true',
                        help='Compile opt-in tracefs diagnostics of DSS IRQ bits and RDMA address')
    parser.add_argument('--experimental-dss-rdma-debug', action='store_true',
                        help='Observe uncharacterized D2 debug registers in gated diagnostic boots')
    parser.add_argument('--experimental-dss-underflow', action='store_true',
                        help='Enable one-shot display-underflow observation in guarded GPU trials')
    parser.add_argument('--experimental-dss-frame-observe', action='store_true',
                        help='Trace ordered direct-frame start/end without changing buffer release')
    parser.add_argument('--experimental-dss-reuse-vactive', action='store_true',
                        help='Claim a recent unconsumed active-start before refreshing again')
    parser.add_argument('--experimental-dss-wait-te-window', action='store_true',
                        help='Experiment with a longer token only while LDI waits for TE')
    parser.add_argument('--experimental-dss-ldi-stop-window', action='store_true',
                        help='Experiment with one-shot LDI stop on active-start')
    parser.add_argument('--experimental-dss-data-gate', action='store_true',
                        help='Enable command-mode LDI data gate inside the stopped diagnostic window')
    parser.add_argument('--experimental-dss-ovl-flush', action='store_true',
                        help='Request an OVL0 shadow flush in the stopped diagnostic window')
    parser.add_argument('--experimental-dss-defer-retire-refresh', action='store_true',
                        help='Wait briefly for a matching frame end before the retirement refresh')
    parser.add_argument('--experimental-dss-ordered-retire', action='store_true',
                        help='Additionally require an ordered matching start/end before retirement')
    parser.add_argument('--experimental-dss-delayed-retire', action='store_true',
                        help='Keep scanout buffers through two later completed submissions')
    parser.add_argument('--experimental-dss-four-slots', action='store_true',
                        help='Permit four retained buffers without changing the retirement rule')
    parser.add_argument('--experimental-dss-mif-trace', action='store_true',
                        help='Read diagnostic MIF status snapshots around direct scanout')
    parser.add_argument('--experimental-dss-completed-event', action='store_true',
                        help='Send pageflip event after the same commit completed an ordered frame')
    parser.add_argument('--experimental-dss-flip-done-tail', action='store_true',
                        help='Use a diagnostic atomic commit tail that waits for flip_done')
    parser.add_argument('--experimental-dss-defer-program-refresh', action='store_true',
                        help='Request first refresh after IRQ gate reopens')
    parser.add_argument('--experimental-dss-latch-retry', action='store_true',
                        help='Retry one fresh active-start after an address or stride mismatch')
    parser.add_argument('--experimental-dss-vblank', action='store_true',
                        help='Compile optional TE-backed DRM vblank, with no device-tree activation')
    parser.add_argument('--experimental-dss-observe', action='store_true',
                        help='Compile a disabled-by-default retained D2 SMMU read-only observation')
    parser.add_argument('--experimental-dss-cma', action='store_true',
                        help='Build an opt-in GEM DMA allocator with 128 MiB CMA; still uses shadow scanout')
    parser.add_argument('--dss-cma-mib', type=int, choices=(128, 256, 512), default=128,
                        help='Reserve CMA for the experimental display allocator')
    parser.add_argument('--experimental-dss-direct', action='store_true',
                        help='Compile unconnected direct-present register sequence; no caller or DT activation')
    parser.add_argument('--experimental-dss-fence', action='store_true',
                        help='Compile experimental display read-fence and IRQ bridge; no device activation')
    parser.add_argument('--experimental-dss-submit', action='store_true',
                        help='Compile experimental gated direct submission; no DRM caller or device activation')
    parser.add_argument('--experimental-dss-hold', action='store_true',
                        help='Compile opt-in two-buffer diagnostic retention; no DT activation')
    parser.add_argument('--experimental-dss-recycle', action='store_true',
                        help='Enable diagnostic release of replaced buffers after a verified later frame')
    parser.add_argument('--experimental-dss-kms-direct', action='store_true',
                        help='Compile opt-in retained-buffer direct KMS diagnostic; no DT activation')
    parser.add_argument('--cpu-temperature-observer', action='store_true',
                        help='Build opt-in read-only CPU thermal observer; no voting or automatic polling')
    parser.add_argument('--experimental-ufs-hs', action='store_true',
                        help='Enable unverified Kirin980 HS Gear3 Rate B power transition')
    parser.add_argument('--smp-secondary-no-diagnostics', action='store_true',
                        help='Keep primary boot diagnostics out of the stackless secondary entry')
    parser.add_argument('--boot-cpus',type=int,choices=range(1,9),default=1,
                        help='Number of CPUs to bring online at boot for SMP bring-up')
    parser.add_argument('--fast-handoff',action='store_true',
                        help='Skip the repeated graphics-file hash pass during Android handoff')
    parser.add_argument('--battery-power-supply',action='store_true',
                        help='Expose measured battery/USB power supplies using the verified Huawei battery model')
    parser.add_argument('--battery-state-report',type=Path,
                        help='Pinned read-only reference NV capture for battery calibration and learned capacity')
    parser.add_argument('--hhee-static-keys-data',action='store_true',
                        help='Use upstream data-backed static keys instead of patching HHEE-protected kernel text')
    args=parser.parse_args()
    assert not args.experimental_cpu_dvfs or args.cpu_temperature_observer
    assert not args.experimental_gpu_power_api or args.cpu_temperature_observer
    assert not args.experimental_gpu_resources or args.experimental_gpu_power_api
    assert not args.experimental_gpu_opp_208 or (args.experimental_gpu_resources and args.experimental_gpu_diag_supervisor and args.experimental_gpu_diag_dt)
    assert not args.experimental_gpu_panfrost or args.experimental_gpu_resources
    assert not args.experimental_gpu_diag_gate or (args.experimental_gpu_panfrost and args.experimental_dss_irq)
    assert not args.experimental_gpu_diag_supervisor or (args.experimental_gpu_diag_gate and args.experimental_dss_kms_direct and args.extended_watchdog_report)
    assert not args.experimental_gpu_diag_dt or (args.experimental_gpu_diag_supervisor and not args.fast_handoff)
    assert not args.experimental_dss_irq_trace or args.experimental_gpu_diag_dt
    assert not args.experimental_dss_rdma_debug or (args.experimental_dss_irq_trace and args.experimental_dss_recycle)
    assert not args.experimental_dss_underflow or args.experimental_gpu_diag_dt
    assert not args.experimental_dss_frame_observe or (args.experimental_dss_kms_direct and args.experimental_gpu_diag_dt)
    assert not args.experimental_dss_reuse_vactive or (args.experimental_dss_frame_observe and args.experimental_dss_recycle)
    assert not args.experimental_dss_wait_te_window or (args.experimental_dss_reuse_vactive and args.experimental_dss_ordered_retire and args.experimental_dss_latch_retry)
    assert not args.experimental_dss_ldi_stop_window or (args.experimental_dss_frame_observe and args.experimental_dss_ordered_retire and args.experimental_dss_latch_retry and not args.experimental_dss_reuse_vactive)
    assert not args.experimental_dss_four_slots or (args.experimental_dss_delayed_retire and args.experimental_gpu_diag_supervisor)
    assert not args.experimental_dss_data_gate or (args.experimental_dss_ldi_stop_window and args.experimental_dss_delayed_retire and args.experimental_dss_underflow)
    assert not args.experimental_dss_ovl_flush or (args.experimental_dss_ldi_stop_window and args.experimental_dss_delayed_retire and args.experimental_dss_underflow and args.experimental_dss_flip_done_tail)
    assert not args.experimental_ldi_clock_diag or (args.experimental_ldi_clock_resources and args.experimental_dss_ldi_stop_window and args.experimental_dss_delayed_retire and args.experimental_dss_underflow and args.experimental_dss_flip_done_tail and args.experimental_gpu_diag_supervisor)
    assert not args.experimental_dss_defer_retire_refresh or (args.experimental_dss_frame_observe and args.experimental_dss_recycle)
    assert not args.experimental_dss_ordered_retire or (args.experimental_dss_frame_observe and args.experimental_dss_recycle)
    assert not args.experimental_dss_delayed_retire or (args.experimental_dss_ordered_retire and args.experimental_dss_recycle)
    assert not args.experimental_dss_mif_trace or (args.experimental_dss_frame_observe and args.experimental_dss_recycle)
    assert not args.experimental_dss_completed_event or args.experimental_dss_ordered_retire
    assert not args.experimental_dss_flip_done_tail or (args.experimental_dss_completed_event and args.experimental_dss_kms_direct and args.experimental_dss_delayed_retire)
    assert not args.experimental_dss_defer_program_refresh or (args.experimental_dss_ordered_retire and args.experimental_dss_kms_direct)
    assert not args.experimental_dss_latch_retry or args.experimental_dss_ordered_retire
    assert not args.experimental_dss_fence or args.experimental_dss_irq
    assert not args.experimental_dss_vblank or args.experimental_dss_irq
    assert not args.experimental_dss_submit or (args.experimental_dss_irq and args.experimental_dss_direct and args.experimental_dss_fence)
    assert not args.experimental_dss_hold or (args.experimental_dss_submit and args.experimental_dss_cma)
    assert not args.experimental_dss_recycle or (args.experimental_gpu_diag_dt and args.experimental_dss_kms_direct)
    assert not args.experimental_gpu_android_handoff or args.experimental_dss_recycle
    assert not args.experimental_dss_kms_direct or (args.experimental_dss_hold and args.experimental_dss_vblank)
    assert not args.touchscreen_packed_widths or args.touchscreen
    assert not args.battery_temperature or args.battery_observer
    assert not args.charger_observer or args.touchscreen
    assert not args.battery_power_supply or (args.battery_temperature and args.charger_observer and args.battery_state_report)
    assert not args.battery_state_report or args.battery_power_supply
    assert not args.bpf_jit_start_disabled or args.android_bpf
    assert not args.hhee_jit or args.android_bpf
    assert not args.hhee_static_keys_data or args.hhee_jit
    assert not args.android_netfilter or args.android_bpf
    assert not args.graphics_vendor_report or (args.android_display_formats and args.extended_watchdog_report)
    assert not args.graphics_check_report or args.graphics_vendor_report
    assert not args.audio_stub or args.graphics_vendor_report
    if args.audio_stub:
        audio=json.loads(args.graphics_vendor_report.resolve().read_text()).get('audio_reference_apex')
        assert audio and audio['host_verified'] and not audio['real_huawei_audio_verified']
    WORK=args.work_dir.resolve();assert WORK.is_relative_to(BASE)
    WORK.mkdir(exist_ok=True)
    image_report=args.image_report.resolve()
    image=json.loads(image_report.read_text())
    assert sha(ROOT/image['image']['path'])==image['image']['sha256']
    for name,digest in image['inputs'].items():assert sha(ROOT/name)==digest,name
    parent_path=ROOT/'reports/kernel-ack-android-initramfs.json'
    parent=json.loads(parent_path.read_text())
    # The frozen parent keeps the original source hash. Permit only the
    # separately maintained hash-wait implementation to differ, and verify
    # that every other byte still matches the pinned parent runtime header.
    hash_header=ROOT/'device/huawei/lya/ack/android-init/android-handoff.h'
    frozen_header=BASE/'android-init/handoff-build/runtime/android-handoff.h'
    header_name=str(hash_header.relative_to(ROOT))
    assert sha(frozen_header)==parent['source_hashes'][header_name]
    old_text=frozen_header.read_text();new_text=hash_header.read_text()
    begin='static bool handoff_hash(';end='static bool handoff_read_equals('
    assert old_text.count(begin)==new_text.count(begin)==1
    assert old_text.count(end)==new_text.count(end)==1
    old_prefix,old_tail=old_text.split(begin,1);old_function,old_suffix=old_tail.split(end,1)
    new_prefix,new_tail=new_text.split(begin,1);new_function,new_suffix=new_tail.split(end,1)
    assert new_prefix==old_prefix+'#include <poll.h>\n\n' and new_suffix==old_suffix
    for name,digest in parent['source_hashes'].items():
        if name!=header_name:assert sha(ROOT/name)==digest,name
    archive=ROOT/parent['cpio'];assert sha(archive)==parent['cpio_sha256']
    entries=read_archive(archive.read_bytes());before=dict(entries)
    assert parent['return_watchdog']['seconds']==180
    assert parent['unchanged_public_key_and_static_pid1_bridge'] and parent['diagnostic_socket_filter_unchanged']
    staged=WORK/'runtime';staged.mkdir(exist_ok=True)
    old=BASE/'android-init/handoff-build/runtime'
    for p in old.iterdir():
        if p.is_file():
            assert str(p.relative_to(ROOT)) in parent['source_hashes'],p
            shutil.copyfile(p,staged/p.name)
    (staged/'android-handoff.h').write_text(new_text)
    hashes_path=args.image_hashes.resolve()
    hashes=json.loads(hashes_path.read_text())
    # The supervisor embeds these digests in its handoff checks. Never trust a
    # hash inventory merely because it is paired with a separately hashed image.
    image_fs = Ext4(ROOT / image['image']['path'], WORK)
    for name, item in hashes.items():
        path = Path(name)
        assert not path.is_absolute() and '..' not in path.parts and name.startswith('system/'), name
        data = image_fs.read('/' + name, limit=256 * 1024**2)
        assert len(data) == item['bytes'] and hashlib.sha256(data).hexdigest() == item['sha256'], name
    ids=staged/'android-handoff-ids.h';text=ids.read_text()
    old_hash=parent['expected_hashes']['LYA_ANDROID_SYSTEM_EXT_POLICY_SHA']
    new_hash=hashes['system/system_ext/etc/selinux/system_ext_sepolicy.cil']['sha256']
    assert old_hash!=new_hash and text.count(old_hash)==1
    text=text.replace(old_hash,new_hash)
    ramdata=image.get('ramdata_ext4_profile',False) or bool(args.graphics_vendor_report)
    if ramdata:
        if not args.graphics_vendor_report:assert image['ramdata_size_bytes']==1073741824
        old_platform=parent['expected_hashes']['LYA_ANDROID_PLATFORM_RC_SHA']
        assert text.count(old_platform)==1
        text=text.replace(old_platform,hashes['system/etc/init/hw/init.lya-ack-platform.rc']['sha256'])
    watchdog_seconds=180
    extra_inputs=[hash_header]
    if ramdata:
        recipe_path=ROOT/'reports/kernel-ack-ramdata-format-host.json'
        recipe=json.loads(recipe_path.read_text())
        assert recipe['status']=='actual_android_mke2fs_ramdata_recipe_formatted_host_image_e2fsck_passed'
        assert recipe['image_bytes']==1073741824 and recipe['ext4_verity_feature_enabled']
        assert recipe['mke2fs_returncode']==recipe['e2fsck_returncode']==0
        for name,digest in recipe['inputs'].items():assert sha(ROOT/name)==digest,name
        extra_inputs += [recipe_path,*[ROOT/name for name in recipe['inputs']]]
    changed_entries=['sbin/lya-usb-init']
    extended_identity=None
    if args.extended_watchdog_report:
        extended_path=args.extended_watchdog_report.resolve()
        extended=json.loads(extended_path.read_text())
        assert extended['seconds'] in (600,1200,2400) and extended['cases']==WATCHDOG_CASES
        assert extended['status']==f"fixed_{extended['seconds']}_second_watchdog_built_and_actual_main_tested"
        assert extended['only_duration_and_diagnostic_text_changed']
        assert extended['uid_parent_argc_readiness_recovery_gates_preserved']
        for name,digest in extended['inputs'].items():assert sha(ROOT/name)==digest,name
        watchdog=ROOT/extended['binary']['path']
        assert sha(watchdog)==extended['binary']['sha256']
        original=(ROOT/'device/huawei/lya/ack/android-init/return-watchdog.c').read_text()
        generated=ROOT/extended['source']['path']
        assert generated.read_text()==original.replace('180',str(extended['seconds']))
        assert sha(generated)==extended['source']['sha256']
        old_watchdog_hash=parent['expected_hashes']['LYA_RETURN_WATCHDOG_SHA']
        assert text.count(old_watchdog_hash)==1
        text=text.replace(old_watchdog_hash,sha(watchdog))
        name='sbin/lya-android-return-watchdog'
        mode,_,major,minor=entries[name]
        entries[name]=(mode,watchdog.read_bytes(),major,minor)
        changed_entries.append(name)
        watchdog_seconds=extended['seconds']
        extra_inputs += [extended_path,watchdog,*[ROOT/n for n in extended['inputs']]]
        extended_identity={'path':str(extended_path.relative_to(ROOT)),'sha256':sha(extended_path)}
    ids.write_text(text)
    graphics=None
    if args.graphics_vendor_report:
        from ack_graphics_handoff import prepare as prepare_graphics
        graphics=prepare_graphics(staged,entries,hashes,image,args.graphics_vendor_report,
                                  args.graphics_check_report)
        extra_inputs.extend(graphics.pop('inputs'))
        changed_entries.append(graphics.pop('changed_entry'))
        graphics_path=WORK/'graphics-handoff.json'
        graphics_path.write_text(json.dumps(graphics,indent=2)+'\n')
        test=ROOT/'scripts/test_ack_graphics_handoff.py'
        proof_path=ROOT/'reports'/('kernel-ack-graphics-handoff-'+WORK.name+'-host.json')
        subprocess.run(['python3',str(test),'--spec',str(graphics_path),'--report',str(proof_path)],check=True)
        graphics['host_report']={'path':str(proof_path.relative_to(ROOT)),'sha256':sha(proof_path)}
        extra_inputs.extend([graphics_path,test,proof_path])
    if args.fast_handoff:
        assert graphics, 'Fast handoff requires the paired graphics images'
        header=staged/'android-handoff.h'
        text=header.read_text()
        old='if (!handoff_graphics_images()) {'
        assert text.count(old)==1
        text=text.replace(old,'if (false && !handoff_graphics_images()) {')
        # The restore procedure already verifies these partition hashes in the
        # same boot and then marks them read-only. Avoid rereading ~56 MiB over
        # the still-PWM UFS link during a fast handoff.
        for line in ('        {"/dev/sdd40", LYA_REFERENCE_KERNEL_SHA},\n',
                     '        {"/dev/sdd42", LYA_REFERENCE_RAMDISK_SHA},\n'):
            assert text.count(line)==1
            text=text.replace(line,'')
        header.write_text(text)
    if args.experimental_gpu_diag_supervisor:
        from ack_rmi_hwlock import replace_once
        header=ROOT/'device/huawei/lya/ack/android-init/gpu-diagnostic-arm.h'
        shutil.copyfile(header,staged/header.name)
        if args.experimental_gpu_android_handoff:
            staged_header=staged/header.name
            staged_header.write_text('#define LYA_GPU_ANDROID_HANDOFF 1\n'+staged_header.read_text())
        wrapper=staged/'android-rebind.h'
        wrapper_text=wrapper.read_text()
        wrapper_text=replace_once(wrapper_text, '#include "android-uevent-probe.h"',
            '#include "android-uevent-probe.h"\n#include "gpu-diagnostic-arm.h"')
        handoff_guard = ('lya_gpu_android_handoff_ready()' if args.experimental_gpu_android_handoff
                         else '!lya_gpu_diagnostic_started')
        wrapper_text=replace_once(wrapper_text, '    maybe_android_handoff(child);',
            '    maybe_lya_gpu_diagnostic_arm();\n'
            '    if ('+handoff_guard+') maybe_android_handoff(child);')
        wrapper.write_text(wrapper_text)
        extra_inputs.append(header)
    runtime.RUNTIME=staged;runtime.WORKDIR=WORK/'build'
    binary,_,commands,compile_inputs=runtime.compile_runtime(False)
    mode,_,major,minor=entries['sbin/lya-usb-init']
    entries['sbin/lya-usb-init']=(mode,binary.read_bytes(),major,minor)
    cpio=runtime.archive([(name,*record) for name,record in entries.items()])
    assert read_archive(cpio)==entries
    assert sorted(n for n in entries if before[n]!=entries[n])==sorted(changed_entries)
    for name in ['adb_keys','init','sbin/lya-android-first-stage']:
        assert entries[name]==before[name]
    cpio_path=WORK/'lya-keymint-test.cpio';cpio_path.write_bytes(cpio)
    manifest_path=BASE/'display-port/kernel-inputs.json';baseline=json.loads(manifest_path.read_text())
    pin=json.loads((ROOT/'config/kernel-ack.json').read_text())['commit'];assert baseline['ack_commit']==pin
    for name,digest in baseline['prepared_files'].items():assert sha(BASE/'display-kernel'/name)==digest,name
    for name,digest in baseline['parent_inputs'].items():
        if name==header_name:
            assert sha(frozen_header)==digest,name
        else:
            assert sha(ROOT/name)==digest,name
    if not SOURCE.exists():
        subprocess.run(['git','clone','--shared','--no-checkout',str(BASE/'common'),str(SOURCE)],check=True)
        subprocess.run(['git','-C',str(SOURCE),'checkout','--detach',pin],check=True)
    assert subprocess.check_output(['git','-C',str(SOURCE),'rev-parse','HEAD'],text=True).strip()==pin
    overlays={n:(BASE/'display-kernel'/n).read_bytes() for n in baseline['prepared_files']}
    if args.experimental_ldi_clock_resources:
        usb=ROOT/'device/huawei/lya/ack/usb'
        for name in ('lya-usb-gates.c','lya-usb-gates.h','lya-ppll2-core.h',
                     'lya-usb-voltage.c','lya-usb-voltage.h','lya-usb-voltage-core.h',
                     'lya-modem-mailbox-owner.inc',
                     'lya-vivobus-dvfs-core.h','lya-dsi0-clocks-owner.inc','lya-dsi0-pctrl-owner.inc'):
            path=usb/name
            overlays['drivers/soc/hisilicon/'+name]=path.read_bytes()
            extra_inputs.append(path)
        for name in ('lya-usb-gates.h','lya-usb-voltage.h'):
            overlays['include/linux/soc/hisilicon/'+name]=(usb/name).read_bytes()
        from ack_unified_display_overlay import extend_owner
        extend_owner(overlays)
        for name, destination in (
            ('lya-dss-bus-drain.h', 'drivers/soc/hisilicon/'),
            ('lya-dss-bus-owner.inc', 'drivers/soc/hisilicon/'),
            ('lya-dss-bus-drain-api.h', 'include/linux/'),
            ('lya-vivobus-dvfs.h', 'include/linux/'),
            ('lya-dsi0-resources.h', 'include/linux/'),
            ('lya-dsi-resources-core.h', 'drivers/soc/hisilicon/'),
            ('lya-boe-pctrl.h', 'drivers/soc/hisilicon/'),
            ('lya-vivobus-dvfs-owner.inc', 'drivers/soc/hisilicon/')):
            path=ROOT/'device/huawei/lya/ack/display'/name
            overlays[destination+name]=path.read_bytes()
            extra_inputs.append(path)
    overlays['usr/lya-keymint-test.cpio']=cpio
    if args.experimental_ufs_hs:
        ufs=ROOT/'device/huawei/lya/ack/ufs'
        for name in ('lya-ufs-platform.c','lya-ufs-link-ack.c','lya-ufs-link-ack.h'):
            path=ufs/name
            overlays['drivers/ufs/host/'+name]=path.read_bytes()
            extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        marker=b'hisilicon,experimental-cold-ufs;'
        assert overlays[name].count(marker)==1
        overlays[name]=overlays[name].replace(marker,marker+b'\n\t\thisilicon,experimental-ufs-hs;')
    display_proof=None
    if args.android_display_formats:
        from ack_display_formats import prepare as prepare_formats
        proof_path=ROOT/'reports/kernel-ack-display-formats-host.json'
        proof=json.loads(proof_path.read_text())
        assert proof['status']=='actual_drm_blitter_android_rgb_sanitized_tests_passed'
        assert proof['cases']==800 and len(proof['mutations_rejected'])==3
        assert not proof['hardware_tested']
        for name,digest in proof['inputs'].items():assert sha(ROOT/name)==digest,name
        driver_name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        core_name='drivers/gpu/drm/drm_format_helper.c'
        driver_data,core_data=prepare_formats(overlays[driver_name],
                                             (BASE/'display-kernel'/core_name).read_bytes())
        assert hashlib.sha256(driver_data).hexdigest()==proof['patched_driver_sha256']
        assert hashlib.sha256(core_data).hexdigest()==proof['patched_core_sha256']
        overlays[driver_name]=driver_data
        overlays[core_name]=core_data
        display_proof={'path':str(proof_path.relative_to(ROOT)),'sha256':sha(proof_path)}
        extra_inputs.extend([proof_path,ROOT/'scripts/ack_display_formats.py'])
    if args.experimental_dss_observe:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-observe.inc'
        driver_name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[driver_name].decode()
        driver=replace_once(driver, 'static int lya_display_probe(struct platform_device *pdev)',
                            path.read_text()+'\nstatic int lya_display_probe(struct platform_device *pdev)')
        anchor='\tret = devm_aperture_acquire_for_platform_device(pdev, lya->frame, LYA_DISPLAY_BYTES);'
        driver=replace_once(driver, anchor, '\tlya_report_d2_smmu(parent, lya);\n'+anchor)
        overlays[driver_name]=driver.encode()
        extra_inputs.append(path)
    if args.experimental_dss_cma:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-dma.inc'
        kconfig='drivers/gpu/drm/sysfb/Kconfig'
        overlays[kconfig]=replace_once(overlays[kconfig].decode(),
            'config DRM_LYA_BOOT_DISPLAY\n',
            'config DRM_LYA_BOOT_DISPLAY\n\tselect DRM_GEM_DMA_HELPER\n').encode()
        driver_name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[driver_name].decode()
        driver=replace_once(driver, '\tbool handed_off;\n',
                            '\tbool handed_off;\n\tbool direct_dma_import;\n')
        driver=replace_once(driver, '#include <linux/io.h>',
                            '#include <linux/io.h>\n#include <linux/dma-mapping.h>\n'
                            '#include <linux/iommu.h>\n#include <linux/overflow.h>\n'
                            '#include <linux/dma-buf.h>\n#include <linux/scatterlist.h>\n#include <linux/slab.h>\n'
                            '#include <drm/drm_gem_dma_helper.h>\n#include <drm/drm_framebuffer.h>')
        driver=replace_once(driver, 'static int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)',
                            'static int lya_dma_validate_plane(struct drm_plane *, struct drm_atomic_state *);\n\n'
                            'static int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)')
        driver=replace_once(driver, '\t\tret = drm_sysfb_plane_helper_atomic_check(plane, state);',
                            '\t\tret = drm_sysfb_plane_helper_atomic_check(plane, state);\n'
                            '\tif (!ret)\n\t\tret = lya_dma_validate_plane(plane, state);')
        anchor='static void __iomem *map_window(struct platform_device *pdev, unsigned int index,'
        driver=replace_once(driver, anchor, path.read_text()+'\n'+anchor)
        anchor='\tlya = devm_drm_dev_alloc(parent, &lya_drm_driver, struct lya_boot_display, sysfb.dev);'
        replacement=('\tret = lya_dma_prepare(parent);\n'
                     '\tif (ret)\n\t\treturn ret;\n'
                     '\tlya = devm_drm_dev_alloc(parent, lya_choose_drm_driver(parent), '
                     'struct lya_boot_display, sysfb.dev);')
        driver=replace_once(driver, anchor, replacement)
        overlays[driver_name]=driver.encode()
        extra_inputs.append(path)
    if args.experimental_dss_vblank:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-vblank.inc'
        # Retained panel power is owned by the maintained unified driver.
        # Historical diagnostic drivers have no panel state or callbacks.
        vblank_source = replace_once(path.read_text(),
            '\tlya_panel_disable(to_lya(crtc->dev));\n', '')
        header=ROOT/'device/huawei/lya/ack/display/lya-dss-irq.h'
        overlays['include/linux/lya-dss-irq.h']=header.read_bytes()
        extra_inputs.extend([path,header])
        driver_name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[driver_name].decode()
        driver=replace_once(driver, '#include <linux/io.h>',
            '#include <linux/io.h>\n#include <linux/notifier.h>\n#include <linux/wait.h>\n'
            '#include <linux/lya-dss-irq.h>\n#include <drm/drm_vblank.h>')
        driver=replace_once(driver, '\tbool handed_off;\n',
            '\tbool handed_off;\n\tstruct lya_dss_irq *dss_irq;\n'
            '\tstruct notifier_block vblank_nb;\n\tbool hw_vblank;\n'
            '\tatomic64_t active_start_seq;\n\tatomic64_t frame_end_seq;\n'
            '\tu32 frame_end_address;\n\tspinlock_t frame_end_lock;\n'
            '\twait_queue_head_t active_start_wait;\n')
        driver=replace_once(driver, 'static int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)',
            vblank_source+'\nstatic int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)')
        driver=replace_once(driver, '\tDRM_SYSFB_CRTC_HELPER_FUNCS,\n',
            '\tDRM_SYSFB_CRTC_HELPER_FUNCS,\n\t.atomic_flush = lya_crtc_atomic_flush,\n'
            '\t.atomic_enable = lya_crtc_atomic_enable,\n\t.atomic_disable = lya_crtc_atomic_disable,\n')
        driver=replace_once(driver, '\tDRM_SYSFB_CRTC_FUNCS,\n',
            '\tDRM_SYSFB_CRTC_FUNCS,\n\t.enable_vblank = lya_enable_vblank,\n'
            '\t.disable_vblank = lya_disable_vblank,\n')
        driver=replace_once(driver, '\tdrm_crtc_helper_add(&lya->crtc, &crtc_helpers);',
            '\tdrm_crtc_helper_add(&lya->crtc, &crtc_helpers);\n'
            '\tret = lya_vblank_prepare(pdev, lya);\n\tif (ret)\n\t\treturn ret;')
        overlays[driver_name]=driver.encode()
    if args.experimental_dss_hold:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-hold.inc'
        retain = ROOT/'device/huawei/lya/ack/display/lya-dss-retain.inc'
        overlays['drivers/gpu/drm/sysfb/lya-dss-retain.inc'] = retain.read_bytes()
        extra_inputs.append(retain)
        for basename in ('lya-dss-fence.h','lya-dss-resv.h'):
            header=ROOT/'device/huawei/lya/ack/display'/basename
            overlays['include/linux/'+basename]=header.read_bytes()
            extra_inputs.append(header)
        extra_inputs.append(path)
        driver_name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[driver_name].decode()
        driver=replace_once(driver, '#include <linux/io.h>',
            '#include <linux/io.h>\n#include <linux/dma-fence-unwrap.h>\n'
            '#include <linux/lya-dss-fence.h>\n#include <linux/lya-dss-resv.h>')
        driver=replace_once(driver, 'struct lya_boot_display {',
            'struct lya_diag_hold;\n\nstruct lya_boot_display {')
        driver=replace_once(driver, '\tbool handed_off;\n',
            '\tbool handed_off;\n\tstruct lya_diag_hold *diag_hold;\n')
        driver=replace_once(driver, 'static int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)',
            path.read_text()+'\nstatic int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)')
        driver=replace_once(driver, '\tdrm_sysfb_plane_helper_atomic_update(plane, state);',
            '\tif (!lya_diag_hold_mark(lya, new)) {\n'
            '\t\tdrm_err(plane->dev, "diagnostic framebuffer not retained\\n");\n'
            '\t\tgoto out;\n\t}\n\tdrm_sysfb_plane_helper_atomic_update(plane, state);')
        driver=replace_once(driver, '\tDRM_GEM_SHADOW_PLANE_HELPER_FUNCS,\n',
            '\tDRM_GEM_SHADOW_PLANE_HELPER_FUNCS,\n\t.prepare_fb = lya_diag_prepare_fb,\n'
            '\t.cleanup_fb = lya_diag_cleanup_fb,\n')
        driver=replace_once(driver, '\tplatform_set_drvdata(pdev, lya);',
            '\tplatform_set_drvdata(pdev, lya);\n\tret = lya_diag_hold_prepare(pdev, lya);\n'
            '\tif (ret)\n\t\treturn ret;')
        overlays[driver_name]=driver.encode()
    if args.experimental_dss_kms_direct:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-kms-direct.inc'
        for basename in ('lya-dss-direct.h','lya-dss-format.h'):
            header=ROOT/'device/huawei/lya/ack/display'/basename
            overlays['include/linux/'+basename]=header.read_bytes()
            extra_inputs.append(header)
        extra_inputs.append(path)
        driver_name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[driver_name].decode()
        driver=replace_once(driver, '#include <linux/io.h>',
            '#include <linux/io.h>\n#include <linux/lya-dss-direct.h>\n#include <linux/ioport.h>')
        driver=replace_once(driver, 'struct lya_boot_display {',
            'struct lya_kms_direct;\n\nstruct lya_boot_display {')
        driver=replace_once(driver, '\tbool handed_off;\n',
            '\tbool handed_off;\n\tstruct lya_kms_direct *direct;\n'
            '#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT\n'
            '\tstruct drm_atomic_state *direct_event_state;\n#endif\n')
        driver=replace_once(driver, 'static int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)',
            path.read_text()+'\nstatic int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)')
        driver=replace_once(driver, '\tDRM_GEM_SHADOW_PLANE_HELPER_FUNCS,',
            '\t.begin_fb_access = lya_begin_fb_access,\n'
            '\t.end_fb_access = lya_end_fb_access,')
        driver=replace_once(driver, 'if (!display_live(to_lya(plane->dev)))',
            'if (!lya_kms_direct_live(to_lya(plane->dev)) &&\n'
            '\t    drm_atomic_get_new_plane_state(state, plane)->fb)')
        driver=replace_once(driver, 'if (!new->visible || !display_live(lya))',
            'if (!new->visible || !lya_kms_direct_live(lya))')
        driver=replace_once(driver, '\t\tif (!display_live(lya))\n\t\t\tgoto out;',
            '\t\tif (!lya_kms_direct_live(lya))\n\t\t\tgoto out;')
        driver=replace_once(driver, '\tif (!lya_diag_hold_mark(lya, new)) {',
            '\tif (lya->direct) {\n\t\tint ret;\n'
            '#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT\n'
            '\t\tbool event_ref = false;\n'
            '\t\tstruct drm_crtc_state *cs = new->crtc ?\n'
            '\t\t\tdrm_atomic_get_new_crtc_state(state, new->crtc) : NULL;\n'
            '\t\tif (cs && cs->active && cs->event && !drm_atomic_crtc_needs_modeset(cs) &&\n'
            '\t\t    !drm_crtc_vblank_get(new->crtc))\n\t\t\tevent_ref = true;\n'
            '#endif\n'
            '\t\tret = lya_kms_direct_update(lya, new);\n'
            '#ifdef CONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT\n'
            '\t\tif (event_ref) {\n'
            '\t\t\tif (!ret)\n\t\t\t\tWRITE_ONCE(lya->direct_event_state, state);\n'
            '\t\t\telse\n\t\t\t\tdrm_crtc_vblank_put(new->crtc);\n\t\t}\n'
            '#endif\n'
            '\t\tif (ret) {\n\t\t\tWRITE_ONCE(lya->faulted, true);\n'
            '\t\t\tdrm_err(plane->dev, "direct diagnostic update failed: %d\\n", ret);\n'
            '\t\t}\n\t\tgoto out;\n\t}\n\tif (!lya_diag_hold_mark(lya, new)) {')
        driver=replace_once(driver, '\tif (!lya->handed_off || !display_live(lya))',
            '\tif (lya->direct)\n\t\tgoto out;\n\tif (!lya->handed_off || !display_live(lya))')
        driver=replace_once(driver, '\tret = lya_vblank_prepare(pdev, lya);\n\tif (ret)\n\t\treturn ret;',
            '\tret = lya_vblank_prepare(pdev, lya);\n\tif (ret)\n\t\treturn ret;\n'
            '\tret = lya_kms_direct_prepare(pdev, lya);\n\tif (ret)\n\t\treturn ret;')
        overlays[driver_name]=driver.encode()
    if args.experimental_dss_flip_done_tail:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-commit-tail.inc'
        extra_inputs.append(path)
        name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[name].decode()
        driver=replace_once(driver, 'static int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)',
            path.read_text()+'\nstatic int plane_check(struct drm_plane *plane, struct drm_atomic_state *state)')
        anchor='\tret = lya_kms_direct_prepare(pdev, lya);\n\tif (ret)\n\t\treturn ret;'
        driver=replace_once(driver, anchor, anchor+'\n#ifdef CONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL\n'
            '\tif (lya->direct)\n\t\tdev->mode_config.helper_private = &lya_dss_mode_helpers;\n#endif')
        overlays[name]=driver.encode()
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_FLIP_DONE_TAIL\n'
            '\tbool "Mate 20 Pro diagnostic flip-done atomic commit tail"\n'
            '\tdepends on HUAWEI_LYA_DSS_COMPLETED_EVENT && HUAWEI_LYA_DSS_DELAYED_RETIRE\n'
            '\thelp\n\t  Wait for tracked flip completion before plane cleanup.\n\n'
            'endmenu').encode()
    hhee_proof=None
    if args.hhee_jit:
        helper=ROOT/'device/huawei/lya/ack/lya-hhee-jit.h'
        proof_path=ROOT/'reports/kernel-ack-hhee-jit-host.json'
        proof=json.loads(proof_path.read_text())
        assert proof['status']=='actual_hhee_helper_sanitized_tests_passed'
        assert proof['device_tested'] is False and proof['hvc_abi_matches_huawei_source']
        for name,digest in proof['inputs'].items():assert sha(ROOT/name)==digest,name
        hhee_proof={'path':str(proof_path.relative_to(ROOT)),'sha256':sha(proof_path)}
        extra_inputs += [helper,proof_path,*[ROOT/name for name in proof['inputs']]]
        from ack_hhee_pack import patch_core
        pack_proof_path=ROOT/'reports/kernel-ack-hhee-pack-host.json'
        pack_proof=json.loads(pack_proof_path.read_text())
        assert pack_proof['status']=='actual_ack_allocator_isolated_lifetime_tests_passed'
        assert pack_proof['shared_page_control_rejected'] and not pack_proof['hardware_tested']
        for name,digest in pack_proof['inputs'].items():assert sha(ROOT/name)==digest,name
        extra_inputs += [pack_proof_path,*[ROOT/name for name in pack_proof['inputs']]]
        name='kernel/bpf/core.c'
        core=subprocess.check_output(['git','-C',str(BASE/'common'),'show',pin+':'+name]).decode()
        core=patch_core(core).encode()
        assert hashlib.sha256(core).hexdigest()==pack_proof['patched_core_sha256']
        overlays[name]=core
        overlays['arch/arm64/net/lya-hhee-jit.h']=helper.read_bytes()
        name='arch/arm64/net/bpf_jit_comp.c'
        text=overlays.get(name)
        if text is None:
            text=subprocess.check_output(['git','-C',str(BASE/'common'),'show',pin+':'+name])
        text=text.decode()
        anchor='#include <linux/bpf.h>\n';assert text.count(anchor)==1
        text=text.replace(anchor,anchor+'#include "lya-hhee-jit.h"\n')
        anchor='\t\tbpf_flush_icache(ro_header, ctx.ro_image + ctx.idx);\n'
        assert text.count(anchor)==1
        text=text.replace(anchor,anchor+'''\t\t/* EL1 ROX alone is insufficient on Mate20Pro HHEE firmware.
\t\t * Finalization freed the RW buffer; free only the RO allocation
\t\t * and its accounting if authorization fails. Never publish it.
\t\t */
\t\tif (lya_hhee_jit_authorize(ro_header, ro_header->size)) {
\t\t\tbpf_jit_binary_pack_free(ro_header, NULL);
\t\t\tro_header = NULL;
\t\t\tprog = orig_prog;
\t\t\tgoto out_off;
\t\t}
''')
        overlays[name]=text.encode()
        if args.hhee_static_keys_data:
            name='arch/arm64/Kconfig'
            text=overlays.get(name)
            if text is None:
                text=subprocess.check_output(['git','-C',str(BASE/'common'),'show',pin+':'+name])
            text=text.decode()
            anchor='\tselect JUMP_LABEL\n';assert text.count(anchor)==1
            overlays[name]=text.replace(anchor,'\tselect JUMP_LABEL if !HUAWEI_LYA_HHEE_STATIC_KEYS_DATA\n').encode()
            name='arch/arm64/kernel/Makefile'
            text=overlays.get(name)
            if text is None:
                text=subprocess.check_output(['git','-C',str(BASE/'common'),'show',pin+':'+name])
            text=text.decode();anchor='rsi.o jump_label.o\n';assert text.count(anchor)==1
            overlays[name]=(text.replace(anchor,'rsi.o\n')+
                            '\nobj-$(CONFIG_JUMP_LABEL) += jump_label.o\n').encode()
            name='drivers/soc/hisilicon/Kconfig';text=overlays[name].decode()
            assert text.count('endmenu')==1
            overlays[name]=text.replace('endmenu','''config HUAWEI_LYA_HHEE_STATIC_KEYS_DATA
\tbool "Mate20Pro data-backed static keys for HHEE-protected text"
\tdepends on ARM64 && OF
\thelp
\t  Board-only exception to ARM64's mandatory jump-label optimization.
\t  Use the generic static-key counters instead of late text rewriting.
\t  All guarded functionality and BPF attachments remain enabled.
\t  Also exposed to the isolated QEMU control without Huawei hardware.

endmenu''').encode()
        name='drivers/soc/hisilicon/Kconfig';text=overlays[name].decode()
        assert text.count('endmenu')==1
        text=text.replace('endmenu','''config HUAWEI_LYA_HHEE_JIT
\tbool "Mate20Pro HHEE authorization of finalized BPF JIT code"
\tdepends on ARM64 && OF && HUAWEI_LYA_DIAG && BPF_JIT
\thelp
\t  Use the Huawei token/LKM firmware ABI before publishing ROX JIT code.
\t  Restricted at runtime to huawei,lya. Authorization failure falls back
\t  through the existing compiler error path; HHEE is not disabled.

endmenu''')
        overlays[name]=text.encode()
    touch_fragment=None
    if args.touchscreen:
        from ack_touch_hardware import prepare as prepare_touch
        touch_fragment,touch_inputs=prepare_touch(overlays,BASE/'common',pin,
                                               packed_widths=args.touchscreen_packed_widths)
        extra_inputs.extend(touch_inputs)
    coul_fragment=None
    if args.battery_observer:
        from ack_coul_hardware import prepare as prepare_coul
        coul_fragment,coul_inputs=prepare_coul(overlays)
        extra_inputs.extend(coul_inputs)
    if args.battery_temperature:
        from ack_battery_adc import prepare as prepare_battery_adc
        extra_inputs.extend(prepare_battery_adc(overlays))
    charger_fragment=None
    if args.charger_observer:
        from ack_charger_hardware import prepare as prepare_charger
        charger_fragment,charger_inputs=prepare_charger(overlays)
        extra_inputs.extend(charger_inputs)
    power_fragment=None
    power_parameters=None
    if args.battery_power_supply:
        from ack_battery_power import prepare as prepare_power
        power_fragment,power_inputs,power_parameters=prepare_power(overlays,args.battery_state_report.resolve())
        extra_inputs.extend(power_inputs)
    if args.cpu_temperature_observer:
        from ack_rmi_hwlock import replace_once
        for basename in ('lya-cpu-temperature.c','lya-cpu-temperature-convert.h','lya-cpu-temperature.h'):
            path=ROOT/'device/huawei/lya/ack/cpufreq'/basename
            overlays['drivers/soc/hisilicon/'+basename]=path.read_bytes()
            extra_inputs.append(path)
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_CPU_TEMP_OBSERVER) += lya-cpu-temperature.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_CPU_TEMP_OBSERVER\n'
            '\tbool "Mate 20 Pro read-only CPU temperature observer"\n'
            '\tdepends on ARM64 && OF\n'
            '\thelp\n'
            '\t  Manually read the Huawei CPU thermal SMC; no cooling policy.\n\n'
            'endmenu').encode()
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/ { lya_cpu_temperature: lya-cpu-temperature { compatible = "huawei,kirin980-lya-cpu-temperature"; huawei,experimental-read-only; }; };\n'
    if args.experimental_cpu_dvfs:
        from ack_cpu_vote_hardware import prepare as prepare_cpu_vote
        extra_inputs.extend(prepare_cpu_vote(overlays))
        base=ROOT/'device/huawei/lya/ack/cpufreq'
        for basename in ('lya-cpu-vote-clock.c','lya-cpu-vote-guard.h','lya-cpu-temperature.h'):
            path=base/basename
            overlays['drivers/soc/hisilicon/'+basename]=path.read_bytes()
            extra_inputs.append(path)
        path=base/'kirin980-lya-cpu-vote.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-cpu-vote.dtsi"\n'
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_CPU_VOTE_CLOCK) += lya-cpu-vote-clock.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_CPU_VOTE_CLOCK\n'
            '\tbool "Mate 20 Pro guarded CPU hardware-vote clocks"\n'
            '\tdepends on ARM64 && OF && COMMON_CLK && HUAWEI_LYA_CPU_TEMP_OBSERVER\n'
            '\thelp\n'
            '\t  Experimental CPU frequency votes with independent thermal guard.\n\n'
            'endmenu').encode()
    if args.experimental_gpu_power_api:
        from ack_gpu_power import prepare as prepare_gpu_power
        extra_inputs.extend(prepare_gpu_power(overlays))
    if args.experimental_gpu_resources:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/gpu/lya-gpu-resources.c'
        overlays['drivers/soc/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        path=ROOT/'device/huawei/lya/ack/gpu/lya-gpu-pctrl.h'
        overlays['include/linux/soc/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        path=ROOT/'device/huawei/lya/ack/gpu/lya-gpu-pctrl-owner.c'
        overlays['drivers/hwspinlock/lya-usb-voltage-hwspin.c']=path.read_bytes()
        extra_inputs.append(path)
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_GPU_RESOURCES) += lya-gpu-resources.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_GPU_RESOURCES\n'
            '\tbool "Mate 20 Pro experimental Mali resources"\n'
            '\tdepends on ARM64 && OF && COMMON_CLK && REGULATOR && HUAWEI_LYA_CPU_TEMP_OBSERVER\n'
            '\thelp\n'
            '\t  GPU regulator, minimum clock vote and prototype thermal guard.\n\n'
            'config HUAWEI_LYA_GPU_208_DIAG\n'
            '\tbool "Mate 20 Pro guarded 208 MHz GPU vote diagnostic"\n'
            '\tdepends on HUAWEI_LYA_GPU_RESOURCES\n'
            '\thelp\n'
            '\t  Experimental reference OPP vote for watchdog-gated diagnostics.\n\n'
            'endmenu').encode()
    if args.experimental_gpu_panfrost:
        path=ROOT/'device/huawei/lya/ack/gpu/kirin980-lya-panfrost.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-panfrost.dtsi"\n'
    if args.experimental_dss_lpae:
        from ack_rmi_hwlock import replace_once
        for basename in ('lya-dss-lpae.h', 'lya-dss-lpae-map.c'):
            path=ROOT/'device/huawei/lya/ack/display'/basename
            overlays['drivers/soc/hisilicon/'+basename]=path.read_bytes()
            extra_inputs.append(path)
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_DSS_LPAE) += lya-dss-lpae-map.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_LPAE\n'
            '\tbool "Mate 20 Pro experimental DSS table builder"\n'
            '\tdepends on ARM64 && OF\n'
            '\thelp\n'
            '\t  Build unpublished DSS page tables; no register programming.\n\n'
            'endmenu').encode()
    if args.experimental_dss_irq:
        from ack_rmi_hwlock import replace_once
        for basename in ('lya-dss-irq.h', 'lya-dss-irq.c'):
            path=ROOT/'device/huawei/lya/ack/display'/basename
            overlays['drivers/soc/hisilicon/'+basename]=path.read_bytes()
            extra_inputs.append(path)
        path=ROOT/'device/huawei/lya/ack/display/kirin980-lya-dss-irq.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-dss-irq.dtsi"\n'
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_DSS_IRQ) += lya-dss-irq.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_IRQ\n'
            '\tbool "Mate 20 Pro experimental DSS IRQ source"\n'
            '\tdepends on ARM64 && OF\n'
            '\thelp\n'
            '\t  Expose retained panel PDP events, with opt-in DT node.\n\n'
            'config HUAWEI_LYA_DSS_IRQ_TRACE\n'
            '\tbool "Mate 20 Pro diagnostic DSS IRQ tracing"\n'
            '\tdepends on HUAWEI_LYA_DSS_IRQ && TRACING\n'
            '\thelp\n'
            '\t  Record IRQ bits and RDMA address when explicitly enabled in DT.\n\n'
            'endmenu').encode()
    if args.experimental_gpu_diag_gate:
        from ack_rmi_hwlock import replace_once
        for basename, target in [('lya-gpu-diag-gate.c','drivers/soc/hisilicon/'),
                                 ('lya-gpu-diag-gate.h','include/linux/')]:
            path=ROOT/'device/huawei/lya/ack/gpu'/basename
            overlays[target+basename]=path.read_bytes()
            extra_inputs.append(path)
        for name, property_name in [('drivers/soc/hisilicon/lya-gpu-resources.c','huawei,experimental-gpu-resources'),
                                    ('drivers/soc/hisilicon/lya-dss-irq.c','huawei,experimental-dss-irq')]:
            code=overlays[name].decode()
            code=replace_once(code, '#include <linux/device.h>',
                '#include <linux/device.h>\n#include <linux/lya-gpu-diag-gate.h>')
            anchor='\t    !of_property_read_bool(dev->of_node, "'+property_name+'"))\n\t\treturn -ENODEV;'
            code=replace_once(code,anchor,anchor+'\n\tif (!lya_gpu_diag_probe_allowed(dev))\n\t\treturn -EPROBE_DEFER;')
            overlays[name]=code.encode()
        name='drivers/gpu/drm/panfrost/panfrost_drv.c'
        source=BASE/'common'/name
        code=overlays.get(name,source.read_bytes()).decode()
        code=replace_once(code, '#include <linux/pm_runtime.h>',
            '#include <linux/pm_runtime.h>\n#include <linux/lya-gpu-diag-gate.h>')
        anchor='\tpfdev = devm_kzalloc(&pdev->dev, sizeof(*pfdev), GFP_KERNEL);'
        code=replace_once(code,anchor,'\tif (!lya_gpu_diag_probe_allowed(&pdev->dev))\n'
            '\t\treturn -EPROBE_DEFER;\n\n'+anchor)
        overlays[name]=code.encode()
        extra_inputs.append(source)
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_GPU_DIAG_GATE) += lya-gpu-diag-gate.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(),'endmenu',
            'config HUAWEI_LYA_GPU_DIAG_GATE\n'
            '\tbool "Mate 20 Pro GPU diagnostic probe gate"\n'
            '\tdepends on ARM64 && OF\n'
            '\thelp\n\t  Defer explicitly marked GPU and display IRQ probes until armed.\n\n'
            'endmenu').encode()
    if args.experimental_dss_frame_observe:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-frame-observe.h'
        overlays['include/linux/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[name].decode()
        driver=replace_once(driver, '#include <linux/io.h>',
            '#include <linux/io.h>\n#include <linux/lya-dss-frame-observe.h>')
        driver=replace_once(driver, '\tbool handed_off;\n',
            '\tbool handed_off;\n\tspinlock_t frame_observe_lock;\n'
            '\tstruct lya_frame_observation frame_observe;\n')
        overlays[name]=driver.encode()
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_FRAME_OBSERVE\n'
            '\tbool "Mate 20 Pro diagnostic frame ordering"\n'
            '\tdepends on HUAWEI_LYA_DSS_IRQ && TRACING\n'
            '\thelp\n\t  Trace ordered scanout events without releasing buffers.\n\n'
            'endmenu').encode()
    if args.experimental_dss_defer_program_refresh:
        from ack_rmi_hwlock import replace_once
        name="drivers/soc/hisilicon/Kconfig"
        overlays[name]=replace_once(overlays[name].decode(), "endmenu",
            "config HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH\n"
            "\tbool \"Mate 20 Pro deferred diagnostic refresh\"\n"
            "\tdepends on HUAWEI_LYA_DSS_ORDERED_RETIRE\n"
            "\thelp\n\t  Request the first update after IRQ delivery resumes.\n\n"
            "endmenu").encode()
    if args.experimental_dss_latch_retry:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_LATCH_RETRY\n'
            '\tbool "Mate 20 Pro diagnostic bounded MCTL latch retry"\n'
            '\tdepends on HUAWEI_LYA_DSS_ORDERED_RETIRE\n'
            '\thelp\n\t  Retry one frame while retaining buffers if readback mismatches.\n\n'
            'endmenu').encode()
    if args.experimental_dss_completed_event:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_COMPLETED_EVENT\n'
            '\tbool "Mate 20 Pro diagnostic completed-frame pageflip event"\n'
            '\tdepends on HUAWEI_LYA_DSS_ORDERED_RETIRE\n'
            '\thelp\n\t  Deliver the matching commit event after ordered frame completion.\n\n'
            'endmenu').encode()
    if args.experimental_dss_mif_trace:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_MIF_TRACE\n'
            '\tbool "Mate 20 Pro diagnostic MIF register trace"\n'
            '\tdepends on HUAWEI_LYA_DSS_FRAME_OBSERVE\n'
            '\thelp\n\t  Read status registers without changing buffer retirement.\n\n'
            'endmenu').encode()
    if args.experimental_dss_delayed_retire:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_DELAYED_RETIRE\n'
            '\tbool "Mate 20 Pro diagnostic delayed scanout retirement"\n'
            '\tdepends on HUAWEI_LYA_DSS_ORDERED_RETIRE\n'
            '\thelp\n\t  Hold a buffer for two later completed submissions.\n\n'
            'config HUAWEI_LYA_DSS_FOUR_SLOTS\n'
            '\tbool "Mate 20 Pro diagnostic four retained scanout buffers"\n'
            '\tdepends on HUAWEI_LYA_DSS_DELAYED_RETIRE\n'
            '\thelp\n\t  Increase capacity without changing retirement conditions.\n\n'
            'endmenu').encode()
    if args.experimental_dss_ordered_retire:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_ORDERED_RETIRE\n'
            '\tbool "Mate 20 Pro diagnostic ordered frame retirement"\n'
            '\tdepends on HUAWEI_LYA_DSS_FRAME_OBSERVE\n'
            '\thelp\n\t  Require an ordered observed frame in addition to existing guards.\n\n'
            'endmenu').encode()
    if args.experimental_dss_defer_retire_refresh:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_DEFER_RETIRE_REFRESH\n'
            '\tbool "Mate 20 Pro diagnostic deferred retirement refresh"\n'
            '\tdepends on HUAWEI_LYA_DSS_FRAME_OBSERVE\n'
            '\thelp\n\t  Briefly wait for the existing refresh before requesting another.\n\n'
            'endmenu').encode()
    if args.experimental_dss_reuse_vactive:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-vactive-token.h'
        overlays['include/linux/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[name].decode()
        driver=replace_once(driver, '#include <linux/io.h>',
            '#include <linux/io.h>\n#include <linux/ktime.h>\n#include <linux/lya-dss-vactive-token.h>')
        driver=replace_once(driver, '\tbool handed_off;\n',
            '\tbool handed_off;\n\tspinlock_t active_token_lock;\n\tatomic64_t active_start_ns;\n')
        overlays[name]=driver.encode()
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_REUSE_VACTIVE\n'
            '\tbool "Mate 20 Pro diagnostic cached vactive"\n'
            '\tdepends on HUAWEI_LYA_DSS_FRAME_OBSERVE\n'
            '\thelp\n\t  Reuse a recent unconsumed start event before programming.\n\n'
            'endmenu').encode()
    if args.experimental_dss_ldi_stop_window:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-dss-ldi-window.h'
        overlays['include/linux/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='drivers/gpu/drm/sysfb/lya-boot-display.c'
        driver=overlays[name].decode()
        driver=replace_once(driver, '#include <linux/io.h>',
            '#include <linux/io.h>\n#include <linux/lya-dss-ldi-window.h>')
        driver=replace_once(driver, '\tbool handed_off;\n',
            '\tbool handed_off;\n\tspinlock_t ldi_window_lock;\n\tstruct lya_ldi_window ldi_window;\n')
        overlays[name]=driver.encode()
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_LDI_STOP_WINDOW\n'
            '\tbool "Mate 20 Pro diagnostic one-shot LDI stop"\n'
            '\tdepends on HUAWEI_LYA_DSS_FRAME_OBSERVE && HUAWEI_LYA_DSS_ORDERED_RETIRE && HUAWEI_LYA_DSS_LATCH_RETRY && !HUAWEI_LYA_DSS_REUSE_VACTIVE\n'
            '\thelp\n\t  Stop LDI for one programming opportunity on active-start.\n\n'
            'endmenu').encode()
    if args.experimental_ldi_clock_diag:
        from ack_rmi_hwlock import replace_once
        path=ROOT/'device/huawei/lya/ack/display/lya-ldi-clock-core.h'
        overlays['include/linux/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_LDI_CLOCK_DIAG\n'
            '\tbool "Mate 20 Pro diagnostic LDI clock switch"\n'
            '\tdepends on HUAWEI_LYA_DSS_LDI_STOP_WINDOW && HUAWEI_LYA_DSS_DELAYED_RETIRE && HUAWEI_LYA_USB_GATES\n'
            '\thelp\n\t  Guarded, opt-in test of the inherited PPLL2 LDI source.\n\n'
            'endmenu').encode()
        path=ROOT/'device/huawei/lya/ack/display/kirin980-lya-ldi-clock-diagnostic.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-ldi-clock-diagnostic.dtsi"\n'
    if args.experimental_dss_wait_te_window:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_WAIT_TE_WINDOW\n'
            '\tbool "Mate 20 Pro diagnostic wait-TE programming window"\n'
            '\tdepends on HUAWEI_LYA_DSS_REUSE_VACTIVE && HUAWEI_LYA_DSS_ORDERED_RETIRE && HUAWEI_LYA_DSS_LATCH_RETRY\n'
            '\thelp\n\t  Experiment with older start tokens only while LDI waits for TE.\n\n'
            'endmenu').encode()
    if args.experimental_dss_data_gate:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_DIAG_DATA_GATE\n'
            '\tbool "Mate 20 Pro diagnostic command-mode data gate"\n'
            '\tdepends on HUAWEI_LYA_DSS_LDI_STOP_WINDOW && HUAWEI_LYA_DSS_DELAYED_RETIRE\n'
            '\thelp\n\t  Set the Huawei command-mode data gate only in a stopped window.\n\n'
            'endmenu').encode()
    if args.experimental_dss_ovl_flush:
        from ack_rmi_hwlock import replace_once
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_OVL_FLUSH\n'
            '\tbool "Mate 20 Pro diagnostic OVL0 shadow flush"\n'
            '\tdepends on HUAWEI_LYA_DSS_LDI_STOP_WINDOW && HUAWEI_LYA_DSS_DELAYED_RETIRE && HUAWEI_LYA_DSS_FLIP_DONE_TAIL\n'
            '\thelp\n\t  Request OVL0 shadow flush for the guarded direct scanout test.\n\n'
            'endmenu').encode()
    if args.experimental_gpu_diag_dt:
        path=ROOT/'device/huawei/lya/ack/gpu/kirin980-lya-gpu-display-diagnostic.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-gpu-display-diagnostic.dtsi"\n'
    if args.experimental_dss_recycle:
        path=ROOT/'device/huawei/lya/ack/display/kirin980-lya-dss-recycle-diagnostic.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-dss-recycle-diagnostic.dtsi"\n'
    if args.experimental_dss_rdma_debug:
        path=ROOT/'device/huawei/lya/ack/display/kirin980-lya-dss-rdma-debug.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-dss-rdma-debug.dtsi"\n'
    if args.experimental_dss_underflow:
        path=ROOT/'device/huawei/lya/ack/display/kirin980-lya-dss-underflow-diagnostic.dtsi'
        overlays['arch/arm64/boot/dts/hisilicon/'+path.name]=path.read_bytes()
        extra_inputs.append(path)
        name='arch/arm64/boot/dts/hisilicon/kirin980-lya-ufs-native.dts'
        overlays[name]+=b'\n/include/ "kirin980-lya-dss-underflow-diagnostic.dtsi"\n'
    if args.experimental_dss_direct:
        from ack_rmi_hwlock import replace_once
        for basename in ('lya-dss-format.h','lya-dss-direct.h','lya-dss-direct.c'):
            path=ROOT/'device/huawei/lya/ack/display'/basename
            overlays['drivers/soc/hisilicon/'+basename]=path.read_bytes()
            extra_inputs.append(path)
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_DSS_DIRECT) += lya-dss-direct.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_DIRECT\n'
            '\tbool "Mate 20 Pro experimental direct display core"\n'
            '\tdepends on ARM64 && OF && DRM\n'
            '\thelp\n'
            '\t  Compile unconnected direct-present code; no device is enabled.\n\n'
            'endmenu').encode()
    if args.experimental_dss_fence:
        from ack_rmi_hwlock import replace_once
        for basename in ('lya-dss-fence.h','lya-dss-fence.c'):
            path=ROOT/'device/huawei/lya/ack/display'/basename
            overlays['drivers/soc/hisilicon/'+basename]=path.read_bytes()
            extra_inputs.append(path)
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_DSS_FENCE) += lya-dss-fence.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_FENCE\n'
            '\tbool "Mate 20 Pro experimental display fence"\n'
            '\tdepends on ARM64 && OF && DRM && HUAWEI_LYA_DSS_IRQ\n'
            '\thelp\n'
            '\t  Compile an unconnected one-shot display fence and IRQ bridge.\n\n'
            'endmenu').encode()
    if args.experimental_dss_submit:
        from ack_rmi_hwlock import replace_once
        for basename in ('lya-dss-submit.h','lya-dss-submit.c','lya-dss-resv.h','lya-dss-resv.c'):
            path=ROOT/'device/huawei/lya/ack/display'/basename
            overlays['drivers/soc/hisilicon/'+basename]=path.read_bytes()
            extra_inputs.append(path)
        name='drivers/soc/hisilicon/Makefile'
        overlays[name]+=b'\nobj-$(CONFIG_HUAWEI_LYA_DSS_SUBMIT) += lya-dss-submit.o lya-dss-resv.o\n'
        name='drivers/soc/hisilicon/Kconfig'
        overlays[name]=replace_once(overlays[name].decode(), 'endmenu',
            'config HUAWEI_LYA_DSS_SUBMIT\n'
            '\tbool "Mate 20 Pro experimental display submission"\n'
            '\tdepends on ARM64 && OF && DRM && HUAWEI_LYA_DSS_IRQ && HUAWEI_LYA_DSS_DIRECT && HUAWEI_LYA_DSS_FENCE\n'
            '\thelp\n'
            '\t  Compile unconnected gated display submission.\n\n'
            'endmenu').encode()
    previous=WORK/'kernel-inputs.json'
    owner=previous if previous.exists() else args.previous_inputs
    if owner.exists():
        recorded=json.loads(owner.read_text())
        for name,digest in recorded['prepared_files'].items():assert sha(SOURCE/name)==digest,name
    changes=set(subprocess.check_output(['git','-C',str(SOURCE),'diff','--name-only'],text=True).splitlines())
    untracked=set(subprocess.check_output(['git','-C',str(SOURCE),'ls-files','--others','--exclude-standard'],text=True).splitlines())
    changes.update(untracked)
    obsolete=changes-overlays.keys()
    if obsolete and args.discard_obsolete_prepared_files:
        assert owner.exists() and obsolete <= untracked and obsolete <= recorded['prepared_files'].keys()
        for name in obsolete:
            path=SOURCE/name
            assert path.is_file() and not path.is_symlink() and sha(path)==recorded['prepared_files'][name]
            path.unlink()
        changes-=obsolete
    assert changes<=overlays.keys(),changes-overlays.keys()
    for name,data in overlays.items():
        dest=SOURCE/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
    if args.smp_secondary_no_diagnostics:
        smp_patch=ROOT/'patches/kernel-ack/0015-lya-smp-skip-primary-diag.patch'
        subprocess.run(['patch','--batch','--forward','-p1','-i',str(smp_patch)],cwd=SOURCE,check=True)
        extra_inputs.append(smp_patch)
    fragment=(ROOT/'device/huawei/lya/ack/ufs/lya_android_init_full.fragment').read_text()
    assert fragment.count('usr/lya-android-initramfs.cpio')==1
    assert fragment.count('androidboot.apex.early_adbd=1')==1
    fragment=fragment.replace('usr/lya-android-initramfs.cpio','usr/lya-keymint-test.cpio')
    fragment=fragment.replace('androidboot.apex.early_adbd=1',
        'androidboot.apex.early_adbd=1 androidboot.lya_keymint_test=1 androidboot.selinux=permissive')
    if args.audio_stub:
        assert fragment.count('androidboot.lya_keymint_test=1')==1
        fragment=fragment.replace('androidboot.lya_keymint_test=1',
            'androidboot.lya_keymint_test=1 androidboot.audio.tinyalsa.simulate_input=true androidboot.audio.tinyalsa.ignore_output=true')
    # The Android17 ART image uses UFFD GC. Without the actual kernel API,
    # odrefresh rejects the prebuilt boot artifacts and recompiles at boot.
    assert 'CONFIG_USERFAULTFD' not in fragment
    fragment+='\n# Match Android17 ART GC and its prebuilt boot artifacts.\nCONFIG_USERFAULTFD=y\n'
    if ramdata:
        assert 'CONFIG_BLK_DEV_RAM' not in fragment
        fragment+='\n# Volatile EXT4 userdata with real fs-verity support.\nCONFIG_BLK_DEV_RAM=y\nCONFIG_BLK_DEV_RAM_COUNT=1\nCONFIG_BLK_DEV_RAM_SIZE=1048576\n'
    if graphics:
        fragment=re.sub(r'^(?:CONFIG_FUSE_FS=.*|# CONFIG_FUSE_FS is not set)\n','',fragment,flags=re.M)
        fragment+='\n# Android emulated storage on the isolated graphics profile.\nCONFIG_FUSE_FS=y\n'
        fragment=re.sub(r'^(?:CONFIG_COMPAT_32BIT_TIME=.*|# CONFIG_COMPAT_32BIT_TIME is not set)\n','',fragment,flags=re.M)
        fragment+='\n# The paired Android image declares ARM32 apps and runs a secondary zygote.\nCONFIG_COMPAT_32BIT_TIME=y\n'
    if args.android_bpf:
        bpf_fragment=FILES/'android-bpf.fragment'
        # Replace earlier diagnostic choices rather than emitting conflicting
        # assignments; the packager rejects ambiguous generated fragments.
        for setting in bpf_fragment.read_text().splitlines():
            if setting.startswith('CONFIG_'):
                key=re.escape(setting.split('=',1)[0])
                fragment=re.sub(r'^(?:'+key+r'=.*|# '+key+r' is not set)\n',
                                '',fragment,flags=re.M)
        fragment+='\n'+bpf_fragment.read_text()
        extra_inputs.append(bpf_fragment)
        if args.bpf_jit_start_disabled:
            assert fragment.count('CONFIG_BPF_JIT_ALWAYS_ON=y\n')==1
            fragment=fragment.replace('CONFIG_BPF_JIT_ALWAYS_ON=y\n',
                                      '# CONFIG_BPF_JIT_ALWAYS_ON is not set\n')
            # Android's unchanged NetBpfLoad enables JIT later. This only
            # allows establishing diagnostic USB before exercising it.
            assert 'sysctl.net.core.bpf_jit_enable=' not in fragment
            fragment=fragment.replace('sysctl.debug.exception-trace=1',
                                      'sysctl.debug.exception-trace=1 sysctl.net.core.bpf_jit_enable=0')
    if args.android_netfilter:
        netfilter_fragment=FILES/'android-netfilter.fragment'
        gki_config=BASE/'common/arch/arm64/configs/gki_defconfig'
        gki_settings=set(gki_config.read_text().splitlines())
        for setting in netfilter_fragment.read_text().splitlines():
            if setting.startswith('CONFIG_'):
                assert setting in gki_settings,setting
                key=re.escape(setting.split('=',1)[0])
                fragment=re.sub(r'^(?:'+key+r'=.*|# '+key+r' is not set)\n',
                                '',fragment,flags=re.M)
        fragment+='\n'+netfilter_fragment.read_text()
        extra_inputs.extend([netfilter_fragment,gki_config])
    if args.hhee_jit:
        fragment+='\nCONFIG_HUAWEI_LYA_HHEE_JIT=y\n'
    if args.hhee_static_keys_data:
        fragment=re.sub(r'^(?:CONFIG_JUMP_LABEL=.*|# CONFIG_JUMP_LABEL is not set)\n',
                        '',fragment,flags=re.M)
        fragment+='\n# HHEE may prevent late kernel-text updates: retain real static-key semantics via data.\nCONFIG_HUAWEI_LYA_HHEE_STATIC_KEYS_DATA=y\n# CONFIG_JUMP_LABEL is not set\n'
    if touch_fragment:
        for setting in touch_fragment.splitlines():
            if setting.startswith('CONFIG_'):
                key=setting.split('=',1)[0]
            elif setting.startswith('# CONFIG_') and setting.endswith(' is not set'):
                key=setting.split()[1]
            else:
                continue
            fragment=re.sub(r'^(?:'+key+r'=.*|# '+key+r' is not set)\n','',fragment,flags=re.M)
        fragment+='\n'+touch_fragment
    if coul_fragment:
        fragment+='\n'+coul_fragment
    if charger_fragment:
        fragment+='\n'+charger_fragment
    if power_fragment:
        fragment+='\n'+power_fragment
    if args.cpu_temperature_observer:
        fragment+='\nCONFIG_HUAWEI_LYA_CPU_TEMP_OBSERVER=y\n'
    if args.experimental_cpu_dvfs:
        fragment+='\nCONFIG_HUAWEI_LYA_CPU_VOTE_CLOCK=y\nCONFIG_CPU_FREQ=y\n'
        fragment+='# CONFIG_CPU_FREQ_DEFAULT_GOV_PERFORMANCE is not set\n'
        fragment+='CONFIG_CPU_FREQ_DEFAULT_GOV_SCHEDUTIL=y\nCONFIG_CPU_FREQ_GOV_SCHEDUTIL=y\n'
        fragment+='CONFIG_CPUFREQ_DT=y\nCONFIG_CPUFREQ_DT_PLATDEV=y\nCONFIG_PM_OPP=y\n'
    if args.experimental_gpu_resources:
        fragment+='\nCONFIG_HUAWEI_LYA_GPU_RESOURCES=y\n'
    if args.experimental_gpu_opp_208:
        fragment+='CONFIG_HUAWEI_LYA_GPU_208_DIAG=y\n'
    if args.experimental_gpu_panfrost:
        fragment+='\nCONFIG_DRM_PANFROST=y\n'
    if args.experimental_gpu_diag_gate:
        fragment+='\nCONFIG_HUAWEI_LYA_GPU_DIAG_GATE=y\n'
    if args.experimental_dss_lpae:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_LPAE=y\n'
    if args.experimental_dss_irq:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_IRQ=y\n'
    if args.experimental_dss_irq_trace:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_IRQ_TRACE=y\n'
    if args.experimental_dss_frame_observe:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_FRAME_OBSERVE=y\n'
    if args.experimental_dss_reuse_vactive:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_REUSE_VACTIVE=y\n'
    if args.experimental_dss_wait_te_window:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_WAIT_TE_WINDOW=y\n'
    if args.experimental_dss_ldi_stop_window:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_LDI_STOP_WINDOW=y\n'
    if args.experimental_ldi_clock_diag:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_LDI_CLOCK_DIAG=y\n'
    if args.experimental_dss_data_gate:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_DIAG_DATA_GATE=y\n'
    if args.experimental_dss_ovl_flush:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_OVL_FLUSH=y\n'
    if args.experimental_dss_defer_retire_refresh:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_DEFER_RETIRE_REFRESH=y\n'
    if args.experimental_dss_ordered_retire:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_ORDERED_RETIRE=y\n'
    if args.experimental_dss_delayed_retire:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_DELAYED_RETIRE=y\n'
    if args.experimental_dss_four_slots:
        fragment+='CONFIG_HUAWEI_LYA_DSS_FOUR_SLOTS=y\n'
    if args.experimental_dss_mif_trace:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_MIF_TRACE=y\n'
    if args.experimental_dss_completed_event:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_COMPLETED_EVENT=y\n'
    if args.experimental_dss_flip_done_tail:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_FLIP_DONE_TAIL=y\n'
    if args.experimental_dss_defer_program_refresh:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_DEFER_PROGRAM_REFRESH=y\n'
    if args.experimental_dss_latch_retry:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_LATCH_RETRY=y\n'
    if args.experimental_dss_cma:
        fragment+='\nCONFIG_CMA=y\nCONFIG_DMA_CMA=y\nCONFIG_CMA_SIZE_SEL_MBYTES=y\n'
        fragment+=f'CONFIG_CMA_SIZE_MBYTES={args.dss_cma_mib}\nCONFIG_DRM_GEM_DMA_HELPER=y\n'
        fragment+='CONFIG_DMABUF_HEAPS_CMA=y\n'
    if args.experimental_dss_direct:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_DIRECT=y\n'
    if args.experimental_dss_fence:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_FENCE=y\n'
    if args.experimental_dss_submit:
        fragment+='\nCONFIG_HUAWEI_LYA_DSS_SUBMIT=y\n'
    assert fragment.count('maxcpus=1')==1
    fragment=fragment.replace('maxcpus=1',f'maxcpus={args.boot_cpus}')
    (FILES/'lya_keymint_test.fragment').write_text(fragment)
    package=BASE/'devices/huawei/lya/keymint-test'
    if not package.exists():package.symlink_to(FILES,target_is_directory=True)
    assert package.resolve()==FILES
    inputs=[Path(__file__),image_report,parent_path,manifest_path,hashes_path,archive,cpio_path,
            FILES/'BUILD.bazel',FILES/'lya_keymint_test.fragment',*[p for p in staged.iterdir() if p.is_file()],*extra_inputs]
    manifest={'ack_commit':pin,'baseline_manifest':{'path':str(manifest_path.relative_to(ROOT)),'sha256':sha(manifest_path)},
        'prepared_files':{n:sha(SOURCE/n) for n in sorted(overlays)},
        'parent_inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},'runtime_compile_inputs':compile_inputs,
        'image':image['image'],'cpio':{'path':str(cpio_path.relative_to(ROOT)),'sha256':sha(cpio_path)},
        'changed_cpio_entries':changed_entries,'unchanged_adb_keys_filter_and_watchdog':watchdog_seconds==180,
        'unchanged_adb_keys_and_filter':True,'extended_watchdog':extended_identity,
        'art_uffd_enabled':True,
        'touchscreen_enabled':args.touchscreen,
        'touchscreen_packed_widths':args.touchscreen_packed_widths,
        'battery_observer_enabled':args.battery_observer,
        'battery_temperature_enabled':args.battery_temperature,
        'charger_observer_enabled':args.charger_observer,
        'battery_power_supply_enabled':args.battery_power_supply,
        'experimental_ufs_hs':args.experimental_ufs_hs,
        'cpu_temperature_observer':args.cpu_temperature_observer,
        'experimental_cpu_dvfs':args.experimental_cpu_dvfs,
        'experimental_gpu_power_api':args.experimental_gpu_power_api,
        'experimental_ldi_clock_resources':args.experimental_ldi_clock_resources,
        'experimental_ldi_clock_diag':args.experimental_ldi_clock_diag,
        'experimental_gpu_resources':args.experimental_gpu_resources,
        'experimental_gpu_opp_208':args.experimental_gpu_opp_208,
        'experimental_gpu_panfrost':args.experimental_gpu_panfrost,
        'experimental_gpu_diag_gate':args.experimental_gpu_diag_gate,
        'experimental_gpu_diag_supervisor':args.experimental_gpu_diag_supervisor,
        'experimental_gpu_diag_dt':args.experimental_gpu_diag_dt,
        'experimental_gpu_android_handoff':args.experimental_gpu_android_handoff,
        'experimental_dss_lpae':args.experimental_dss_lpae,
        'experimental_dss_irq':args.experimental_dss_irq,
        'experimental_dss_irq_trace':args.experimental_dss_irq_trace,
        'experimental_dss_underflow':args.experimental_dss_underflow,
        'experimental_dss_frame_observe':args.experimental_dss_frame_observe,
        'experimental_dss_reuse_vactive':args.experimental_dss_reuse_vactive,
        'experimental_dss_wait_te_window':args.experimental_dss_wait_te_window,
        'experimental_dss_ldi_stop_window':args.experimental_dss_ldi_stop_window,
        'experimental_dss_data_gate':args.experimental_dss_data_gate,
        'experimental_dss_ovl_flush':args.experimental_dss_ovl_flush,
        'experimental_dss_defer_retire_refresh':args.experimental_dss_defer_retire_refresh,
        'experimental_dss_ordered_retire':args.experimental_dss_ordered_retire,
        'experimental_dss_delayed_retire':args.experimental_dss_delayed_retire,
        'experimental_dss_four_slots':args.experimental_dss_four_slots,
        'experimental_dss_mif_trace':args.experimental_dss_mif_trace,
        'experimental_dss_completed_event':args.experimental_dss_completed_event,
        'experimental_dss_flip_done_tail':args.experimental_dss_flip_done_tail,
        'experimental_dss_defer_program_refresh':args.experimental_dss_defer_program_refresh,
        'experimental_dss_latch_retry':args.experimental_dss_latch_retry,
        'experimental_dss_vblank':args.experimental_dss_vblank,
        'experimental_dss_observe':args.experimental_dss_observe,
        'experimental_dss_cma':args.experimental_dss_cma,
        'dss_cma_mib':args.dss_cma_mib if args.experimental_dss_cma else None,
        'experimental_dss_direct':args.experimental_dss_direct,
        'experimental_dss_fence':args.experimental_dss_fence,
        'experimental_dss_submit':args.experimental_dss_submit,
        'experimental_dss_hold':args.experimental_dss_hold,
        'experimental_dss_recycle':args.experimental_dss_recycle,
        'experimental_dss_rdma_debug':args.experimental_dss_rdma_debug,
        'experimental_dss_kms_direct':args.experimental_dss_kms_direct,
        'boot_cpus':args.boot_cpus,
        'smp_secondary_no_diagnostics':args.smp_secondary_no_diagnostics,
        'fast_handoff':args.fast_handoff,
        'battery_power_parameters':power_parameters,
        'android_bpf_enabled':args.android_bpf,
        'android_netfilter_enabled':args.android_netfilter,
        'android_display_formats':args.android_display_formats,
        'android_display_formats_host_report':display_proof,
        'graphics_handoff':graphics,
        'android_compat_time32':bool(graphics),
        'bpf_jit_start_disabled':args.bpf_jit_start_disabled,
        'hhee_jit_authorization':args.hhee_jit,'hhee_jit_host_report':hhee_proof,
        'hhee_static_keys_data':args.hhee_static_keys_data,
        'ramdata_ext4_profile':ramdata,'ramdata_size_bytes':1073741824 if ramdata else None,
        'watchdog_seconds':watchdog_seconds,'test_boot_flag':'androidboot.lya_keymint_test=1',
        'audio_stub_enabled':args.audio_stub,'runtime_compile_commands':commands}
    previous.write_text(json.dumps(manifest,indent=2)+'\n')
    args.report.write_text(json.dumps(manifest,indent=2)+'\n')
    print('ACK_KEYMINT_KERNEL_PREPARED',len(overlays),'files',manifest['cpio'])


if __name__=='__main__':main()
