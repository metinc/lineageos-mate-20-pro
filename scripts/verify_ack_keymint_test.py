#!/usr/bin/env python3
"""Check the separately compiled SOFTWARE KeyMint trial, never a hardware claim."""
import hashlib
import argparse
import json
import re
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
from elftools.elf.elffile import ELFFile

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/out-gapps'
FILES=ROOT/'device/huawei/lya/ack/keymint-test'
WORK=ROOT/'work/keymint-software-test'


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report',type=Path,default=ROOT/'reports/kernel-ack-keymint-software-test-build.json')
    parser.add_argument('--policy-log',type=Path,default=WORK/'policy-components.log')
    args=parser.parse_args()
    log=WORK/'build.log'
    assert 'build completed successfully' in log.read_text(), 'Build must finish first'
    original=ROOT/'work/android/hardware/interfaces/security/keymint/aidl/default/service.cpp'
    assert sha(original)=='4e88dda633247cb239cd683f2d748f62c79c022b87f558d8bb317c3092e1ed19'
    src=(FILES/'service.cpp').read_text()
    assert 'addService<AndroidKeyMintDevice>(SecurityLevel::SOFTWARE)' in src
    assert 'SecurityLevel::TRUSTED_ENVIRONMENT' not in src
    assert src.index('ro.boot.lya_keymint_test') < src.index('ABinderProcess_setThreadPoolMaxThreadCount')
    for n in ['ro.debuggable','ro.boot.init_rc','ro.boot.lya_keymint_test']:
        assert n in src and n in (FILES/'init.lya-ack-keymint-test.rc').read_text()
    # Neither default product inherits the test executable or its manifest.
    for path in (ROOT/'device/huawei/lya').glob('*.mk'):
        assert 'lya-ack-keymint-software-test' not in path.read_text(),path
    manifest=FILES/'manifest.lya-ack-keymint-test.xml'
    tree=ET.parse(manifest).getroot();assert tree.attrib['type']=='framework'
    declarations={(h.findtext('name'),h.findtext('fqname')):int(h.findtext('version')) for h in tree.findall('hal')}
    assert declarations=={
        ('android.hardware.security.keymint','IKeyMintDevice/default'):4,
        ('android.hardware.security.keymint','IRemotelyProvisionedComponent/default'):3,
        ('android.hardware.security.secureclock','ISecureClock/default'):1,
        ('android.hardware.security.sharedsecret','ISharedSecret/default'):1,
    }
    tools=OUT/'host/linux-x86/bin'
    subprocess.run([str(tools/'assemble_vintf'),'-i',str(manifest),'-o',str(WORK/'manifest.xml')],check=True)
    subprocess.run([str(tools/'host_init_verifier'),str(FILES/'init.lya-ack-keymint-test.rc')],check=True)
    subprocess.run([str(tools/'host_init_verifier'),str(FILES/'init.lya-ack-ramdata-platform.rc')],check=True)
    product=OUT/'target/product/lya'
    binary=product/'system/system_ext/bin/hw/lya-ack-keymint-software-test'
    with binary.open('rb') as f:
        elf=ELFFile(f);assert elf.elfclass==64 and elf['e_machine']=='EM_AARCH64'
        interp=[p.get_interp_name() for p in elf.iter_segments() if p['p_type']=='PT_INTERP']
        assert interp==['/system/bin/linker64']
        needed=[t.needed for t in elf.get_section_by_name('.dynamic').iter_tags() if t.entry.d_tag=='DT_NEEDED']
    assert 'libkeymint.so' in needed and 'android.hardware.security.keymint-V4-ndk.so' in needed
    assert not any('fake_latest' in name for name in needed)
    libs={}
    for name in needed:
        matches=[p for p in [product/'system/lib64'/name,product/'system/system_ext/lib64'/name] if p.is_file()]
        # Bootstrap libc/libm/libdl are APEX-provided; a complete image dependency
        # closure and linkerconfig validation are still mandatory before boot.
        if matches:libs[name]={'path':str(matches[0].relative_to(ROOT)),'sha256':sha(matches[0])}
    policy_log=args.policy_log.resolve()
    assert 'ninja: build stopped' not in policy_log.read_text()
    policy=OUT/'target/product/lya/system/system_ext/etc/selinux/system_ext_sepolicy.cil'
    contexts=OUT/'target/product/lya/system/system_ext/etc/selinux/system_ext_file_contexts'
    policy_text=policy.read_text()
    assert '(type lya_ack_keymint_test)' in policy_text
    for service_type in ['hal_secureclock_service','hal_sharedsecret_service']:
        assert '(allow keystore '+service_type+' (service_manager (find)))' in policy_text

    assert 'lya_ack_keymint_test_exec' in contexts.read_text()
    assert '/dev/block/ram0' in contexts.read_text() and 'userdata_block_device' in contexts.read_text()
    debug_rules=re.findall(r'\(allow e2fs kmsg_debug_device \(chr_file \(([^)]*)\)\)\)',policy_text)
    assert any(set(rule.split())=={'write','getattr'} for rule in debug_rules)
    bootstrap_rules=re.findall(r'\(allow e2fs system_bootstrap_lib_file \(file \(([^)]*)\)\)\)',policy_text)
    assert any({'execute','read','open','getattr','map'}<=set(rule.split()) for rule in bootstrap_rules)
    neverallows=OUT/'soong/.intermediates/system/sepolicy/sepolicy_neverallows/android_common/timestamp'
    assert neverallows.exists()
    comparison_path=WORK/'policy-comparison.json'
    comparison=json.loads(comparison_path.read_text())
    assert comparison['diagnostic_line_multisets_identical']
    assert comparison['baseline_returncode']==comparison['current_returncode']==1
    for name,digest in comparison['inputs'].items():assert sha(ROOT/name)==digest,name
    inputs=[Path(__file__),original,log,policy_log,policy,contexts,neverallows,comparison_path,ROOT/'scripts/build_ack_keymint_test.sh',
        *[p for p in FILES.iterdir() if p.is_file()],
        ROOT/'device/huawei/lya/ack/android-init/sepolicy/keymint_test.te',
        ROOT/'device/huawei/lya/ack/android-init/sepolicy/bootlog.te',
        ROOT/'device/huawei/lya/ack/android-init/sepolicy/file_contexts',
        ROOT/'work/android/system/security/keystore2/src/globals.rs',
        ROOT/'work/android/frameworks/native/cmds/servicemanager/ServiceManager.cpp']
    report=dict(status='optional_software_keymint_service_and_policy_built_not_image_or_device_tested',
        binary={'path':str(binary.relative_to(ROOT)),'sha256':sha(binary),'needed':needed},
        available_direct_libraries=libs,software_security_level=True,normal_products_select_test_modules=False,
        keystore_clock_and_sharedsecret_lookup_rules_verified=True,
        ramdata_initializer_syntax_verified=True,
        ramdata_device_context_and_e2fs_diagnostics_verified=True,
        init_syntax_verified=True,framework_manifest_verified=True,selinux_neverallows_passed=True,full_selinux_tests_passed=False,
        full_policy_diagnostics_match_prior_system_ext=True,
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},hardware_tested=False,
        limits=['Full generic policy tests still fail on the same diagnostics with prior-image System-Ext policy and identical other inputs.',
                'A separate trial image, transitive ELF closure, linker namespaces and matching policy must still be verified.',
                'Actual binder registration, maintenance publication and Vold progress are not proven.',
                'SOFTWARE operations provide no TEE isolation or hardware-backed key protection.',
                'No kernel/device write, firmware registration or Android UI boot is claimed.'])
    args.report.write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_SOFTWARE_KEYMINT_OPTIONAL_SERVICE_BUILD_VERIFIED_NO_DEVICE_TEST')


if __name__=='__main__':main()
