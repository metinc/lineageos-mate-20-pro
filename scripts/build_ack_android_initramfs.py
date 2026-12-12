#!/usr/bin/env python3
"""Build an isolated authenticated supervisor with an explicit Android PID1 handoff."""
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess

import prepare_ack_usb_initramfs as runtime
from prepare_ack_usb_startup_initramfs import read_archive
from prepare_ack_recovery_runtime import elf_info
from test_ack_return_watchdog import WATCHDOG_CASES

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT/'work/kernel-ack-6.18'
OUT = BASE/'android-init/handoff-build'
FILES = ROOT/'device/huawei/lya/ack/android-init'

def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
    OUT.mkdir(parents=True,exist_ok=True)
    watchdog_tests=ROOT/'reports/kernel-ack-android-return-watchdog-tests.json'
    tested=json.loads(watchdog_tests.read_text())
    assert tested['status']=='passed_actual_watchdog_main_mock_syscalls' and tested['cases']==WATCHDOG_CASES
    assert tested['source_sha256']==sha(FILES/'return-watchdog.c')
    assert tested['fixture_sha256']==sha(ROOT/'scripts/tests/ack-return-watchdog.c')
    assert tested['runner_sha256']==sha(ROOT/'scripts/test_ack_return_watchdog.py')
    source = ROOT/'device/huawei/lya/ack/runtime'
    staged = OUT/'runtime'
    staged.mkdir(exist_ok=True)
    inputs = [Path(__file__), FILES/'android-handoff.h', FILES/'android-uevent-probe.h', FILES/'fstab.lya', watchdog_tests, ROOT/'scripts/tests/ack-return-watchdog.c', ROOT/'scripts/test_ack_return_watchdog.py']
    for name in ['init.cpp','properties.cpp','socket_filter.h','rebind.h','test_socket_filter.cpp','test_usbfs.cpp']:
        p = source/name
        shutil.copyfile(p,staged/name)
        inputs.append(p)
    text = (staged/'init.cpp').read_text()
    assert text.count('#include "rebind.h"')==1
    (staged/'init.cpp').write_text(text.replace('#include "rebind.h"','#include "android-rebind.h"'))
    (staged/'android-rebind.h').write_text('''#define supervise_binding baseline_supervise_binding
#include "rebind.h"
#undef supervise_binding
#include "android-handoff.h"
#include "android-uevent-probe.h"
static int supervise_binding(pid_t child, const char* expected, RebindState* state) {
    maybe_android_uevent_probe();
    maybe_android_handoff(child);
    return baseline_supervise_binding(child, expected, state);
}
''')
    shutil.copyfile(FILES/'android-handoff.h',staged/'android-handoff.h')
    shutil.copyfile(FILES/'android-uevent-probe.h',staged/'android-uevent-probe.h')
    first_report = ROOT/'reports/kernel-ack-android-first-stage-build.json'
    first_spec = json.loads(first_report.read_text())
    first = ROOT/first_spec['binary']['path']
    assert sha(first)==first_spec['binary']['sha256']
    inputs += [first_report,first]
    first_info = elf_info(first)
    assert not first_info['interpreter'], first_info
    watchdog=OUT/'return-watchdog'
    watchdog_source=FILES/'return-watchdog.c'
    watchdog_compiler=BASE/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    watchdog_cmd=[str(watchdog_compiler),'--target=aarch64-linux-gnu','-O2','-Wall','-Wextra','-Werror',
        '-ffreestanding','-fno-builtin','-fno-stack-protector','-nostdlib','-static','-fuse-ld=lld',
        '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
        '-I'+str(BASE/'android-boot/primitives/uapi/include'),str(watchdog_source),'-o',str(watchdog)]
    subprocess.run(watchdog_cmd,check=True)
    watchdog.chmod(0o644)
    assert not elf_info(watchdog)['interpreter']
    inputs += [watchdog_source,watchdog_compiler]
    ids = {
        'LYA_REFERENCE_KERNEL_SHA':'8a541816a60aa78303e3351284b20371c2662b997d2be3dd24ddd6e043248689',
        'LYA_REFERENCE_RAMDISK_SHA':'47f221caf4cab1a2dfbe9fd77a22a5545735fd46a0564631eae9cb1a291fbf25',
        'LYA_RETURN_WATCHDOG_SHA':sha(watchdog),
        'LYA_FIRST_STAGE_SHA':sha(first), 'LYA_FIRST_STAGE_FSTAB_SHA':sha(FILES/'fstab.lya'),
    }
    hashes_path = BASE/'android-init/android17-image-file-hashes.json'
    hashes = json.loads(hashes_path.read_text())
    inputs.append(hashes_path)
    for macro,name in [('LYA_ANDROID_INIT_SHA','system/bin/init'),('LYA_ANDROID_LINKER_SHA','system/bin/bootstrap/linker64'),('LYA_ANDROID_PROPERTIES_SHA','system/build.prop'),('LYA_ANDROID_CGROUPS28_SHA','system/etc/task_profiles/cgroups_28.json'),('LYA_ANDROID_ENTRY_RC_SHA','system/etc/init/hw/init.lya-ack.rc'),('LYA_ANDROID_PLATFORM_RC_SHA','system/etc/init/hw/init.lya-ack-platform.rc'),('LYA_ANDROID_LEGACY_RW_SHA','system/bin/rw-system.sh'),('LYA_ANDROID_BOOTLOG_RC_SHA','system/etc/init/init.lya-ack-bootlog.rc'),('LYA_ANDROID_SYSTEM_EXT_POLICY_SHA','system/system_ext/etc/selinux/system_ext_sepolicy.cil'),('LYA_ANDROID_USB_RC_SHA','system/etc/init/init.lya-ack-usb.rc'),('LYA_ANDROID_ADB_KEYS_SHA','system/product/etc/security/adb_keys'),('LYA_ANDROID_EARLY_ADBD_APEX_SHA','system/apex/com.android.adbd.lya_early.apex')]:
        ids[macro]=hashes[name]['sha256']
    assert all(len(value)==64 for value in ids.values())
    (staged/'android-handoff-ids.h').write_text(''.join('#define '+name+' "'+value+'"\n' for name,value in ids.items())+'#define LYA_FIRST_STAGE_BYTES '+str(first.stat().st_size)+'\n')
    runtime.RUNTIME = staged
    runtime.WORKDIR = OUT/'build'
    binary,_,commands,compile_inputs = runtime.compile_runtime(False)
    info = elf_info(binary)
    series = json.loads((ROOT/'patches/kernel-ack/series.json').read_text())
    original = BASE/'lya-kernel/usr/lya-usb-rebind-initramfs.cpio'
    assert sha(original)==series['generated_files']['usr/lya-usb-rebind-initramfs.cpio']
    entries = read_archive(original.read_bytes())
    previous = dict(entries)
    assert 'first_stage_ramdisk' not in entries and 'sbin/lya-android-first-stage' not in entries
    mode,_,major,minor = entries['sbin/lya-usb-init']
    entries['sbin/lya-usb-init']=(mode,binary.read_bytes(),major,minor)
    entries['sbin/lya-android-first-stage']=(stat.S_IFREG|0o555,first.read_bytes(),0,0)
    entries['sbin/lya-android-return-watchdog']=(stat.S_IFREG|0o555,watchdog.read_bytes(),0,0)
    entries['first_stage_ramdisk']=(stat.S_IFDIR|0o755,b'',0,0)
    entries['first_stage_ramdisk/fstab.lya']=(stat.S_IFREG|0o444,(FILES/'fstab.lya').read_bytes(),0,0)
    # Mount targets used unconditionally by normal FirstStageMain.
    for name in ['mnt','debug_ramdisk','second_stage_resources']:
        assert name not in entries
        entries[name]=(stat.S_IFDIR|0o755,b'',0,0)
    payload = runtime.archive([(name,*record) for name,record in entries.items()])
    parsed = read_archive(payload)
    assert parsed==entries
    changed = [name for name in previous if previous[name]!=parsed[name]]
    assert changed==['sbin/lya-usb-init']
    assert parsed['adb_keys']==previous['adb_keys'] and parsed['init']==previous['init']
    digest = hashlib.sha256(payload).hexdigest()
    dest = ROOT/'artifacts'/('ack-android-initramfs-'+digest[:12])
    dest.mkdir(exist_ok=True)
    cpio = dest/'lya-android-initramfs.cpio'
    assert not cpio.exists() or cpio.read_bytes()==payload
    cpio.write_bytes(payload)
    source_hashes = {str(p.relative_to(ROOT)):sha(p) for p in inputs}
    source_hashes.update(compile_inputs)
    source_hashes.update({str(p.relative_to(ROOT)):sha(p) for p in staged.iterdir() if p.is_file()})
    report = {'status':'built_android_handoff_initramfs_not_device_tested','cpio':str(cpio.relative_to(ROOT)),
              'cpio_sha256':digest,'cpio_bytes':len(payload),'source_hashes':source_hashes,
              'baseline':{'path':str(original.relative_to(ROOT)),'sha256':sha(original)},
              'changed_existing_entries':changed,'added_entries':sorted(set(entries)-set(previous)),
              'unchanged_public_key_and_static_pid1_bridge':True,'diagnostic_socket_filter_unchanged':True,
              'normal_first_stage':first_spec['binary'],'supervisor':{'path':str(binary.relative_to(ROOT)),'sha256':sha(binary),'elf_info':info},
              'expected_hashes':ids,'return_watchdog':{'sha256':sha(watchdog),'seconds':180,'compile_command':watchdog_cmd},'compile_commands':commands,'dummy_test_enabled':False,
              'entries':{name:{'mode':oct(mode),'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data),'rdev_major':major,'rdev_minor':minor} for name,(mode,data,major,minor) in entries.items()},
              'limits':['New PID1 handoff code is built, not yet device tested.','No arbitrary execution argument, no block writes, no changed ADB authentication/filter.','The caller must restore the reference kernel and prepare read-only mounts before requesting handoff.']}
    encoded=json.dumps(report,indent=2)+'\n'
    (dest/'manifest.json').write_text(encoded)
    (ROOT/'reports/kernel-ack-android-initramfs.json').write_text(encoded)
    print('ACK_ANDROID_HANDOFF_CPIO',str(cpio.relative_to(ROOT)),digest,len(payload))

if __name__=='__main__':
    main()
