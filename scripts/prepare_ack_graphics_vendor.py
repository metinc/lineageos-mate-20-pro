#!/usr/bin/env python3
"""Assemble a read-only graphics vendor image and check it against real Android17.

No device access. Runtime linker namespaces and HAL/display behavior need a
separate hardware test; this is not a complete hardware vendor implementation.
"""
import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import stat
import subprocess
import zipfile
import xml.etree.ElementTree as ET
from elftools.elf.elffile import ELFFile
from check_image import Ext4

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-graphics-vendor'
PRODUCT=ROOT/'work/out-gapps/target/product/lya_ack'
TOOLS=ROOT/'work/out-gapps/host/linux-x86/bin'


def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def run(name,command):
    p=subprocess.run([str(a) for a in command],capture_output=True,text=True,timeout=240)
    (OUT/(name+'.log')).write_text(p.stdout+p.stderr)
    assert p.returncode==0,(name,p.stdout[-1000:],p.stderr[-2000:])
    return p


def elf(p):
    with p.open('rb') as stream:
        e=ELFFile(stream);d=e.get_section_by_name('.dynamic')
        assert d is not None,p
        return e.elfclass,[t.needed for t in d.iter_tags() if t.entry.d_tag=='DT_NEEDED']


def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--system-image-report',type=Path,required=True,
                        help='Report for the actual graphics system image, including its replacement policy.')
    parser.add_argument('--work-dir',type=Path,default=OUT)
    parser.add_argument('--policy-build-log',type=Path,default=ROOT/'work/ack-graphics-policy-bundle-build.log')
    args=parser.parse_args()
    OUT=args.work_dir.resolve()
    assert OUT.is_relative_to(ROOT/'work')
    system_report=args.system_image_report.resolve()
    assert system_report.is_relative_to(ROOT/'reports')
    spec=json.loads(system_report.read_text())
    BASE=(ROOT/spec['image']['path']).resolve()
    BASE_SHA=spec['image']['sha256']
    assert BASE.is_relative_to(ROOT/'artifacts')
    policy_report=ROOT/'reports/kernel-ack-graphics-policy.json'
    policy_spec=json.loads(policy_report.read_text())
    assert policy_spec['neverallows_disabled'] is False
    assert policy_spec['actual_system_image_checked'] is False
    assert policy_spec['battery_power_supply_genfs_label_verified'] is True
    for name,digest in policy_spec['inputs'].items():assert sha(ROOT/name)==digest,name
    OUT.mkdir(exist_ok=True)
    log=args.policy_build_log.resolve()
    assert log.is_relative_to(ROOT/'work')
    assert 'build completed successfully' in log.read_text()
    assert 'ACK_GRAPHICS_POLICY_BUNDLE_VERIFIED' in log.read_text()
    assert sha(BASE)==BASE_SHA
    tree=OUT/'root';assert not tree.exists(),'Inspect existing vendor stage before replacing it'
    shutil.copytree(PRODUCT/'vendor',tree,symlinks=True)
    tree.chmod(0o755)
    assert (tree/'etc/ueventd.rc').read_bytes()==(ROOT/'device/huawei/lya_ack/ueventd.rc').read_bytes()
    assert (tree/'etc/init/init.lya-ack-graphics.rc').read_bytes()==(ROOT/'device/huawei/lya_ack/init.lya-ack-graphics.rc').read_bytes()
    props=(tree/'build.prop').read_text()
    heap_source=ROOT/'work/android/frameworks/native/build/phone-xhdpi-4096-dalvik-heap.mk'
    heap_defaults=dict(re.findall(r'(dalvik\.vm\.\w+)\?=(\S+)',heap_source.read_text()))
    assert len(heap_defaults)==6
    for name,value in heap_defaults.items():
        assert name+'='+value in props.splitlines(),(name,value)
    assert 'ro.hw_timeout_multiplier=5' in props.splitlines()
    for line in ['ro.product.first_api_level=28','ro.board.platform=kirin980',
                 'ro.vendor.build.version.sdk=37','vendor.hwc.drm.device=/dev/dri/card0']:
        assert line in props.splitlines(),line
    assert 'ro.vendor.build.security_patch=\n' not in props
    # A root declaration plus the installed HAL fragments; declare only real HALs.
    manifest=tree/'etc/vintf/manifest.xml'
    assert not manifest.exists()
    manifest.write_text('<manifest version="9.0" type="device" target-level="202604"/>\n')
    health_binary=tree/'bin/hw/android.hardware.health-service.example'
    health_init=tree/'etc/init/android.hardware.health-service.example.rc'
    health_manifest=tree/'etc/vintf/manifest/android.hardware.health-service.example.xml'
    assert health_binary.is_file() and health_init.is_file() and health_manifest.is_file()
    health=ET.parse(health_manifest).getroot().find('hal')
    assert health is not None and health.get('format')=='aidl'
    assert health.findtext('name')=='android.hardware.health'
    assert health.findtext('version')=='5' and health.findtext('fqname')=='IHealth/default'
    power_binary=tree/'bin/hw/android.hardware.power-service.example'
    power_init=tree/'etc/init/power-default.rc'
    power_manifest=tree/'etc/vintf/manifest/power-default.xml'
    assert power_binary.is_file() and power_init.is_file() and power_manifest.is_file()
    power=ET.parse(power_manifest).getroot().find('hal')
    assert power is not None and power.get('format')=='aidl'
    assert power.findtext('name')=='android.hardware.power'
    assert power.findtext('version')=='7' and power.findtext('fqname')=='IPower/default'
    from check_ack_audio_apex import check as check_audio_apex
    audio=check_audio_apex(tree,system_report,OUT/'audio-apex-check')
    audio_report=OUT/'audio-apex-check/report.json'
    for p in tree.rglob('*'):
        assert not p.is_symlink(),p
        p.chmod(0o755 if p.is_dir() or str(p.relative_to(tree)).startswith('bin/') else 0o644)

    fs=Ext4(BASE,OUT)
    policy=OUT/'actual-system-policy';policy.mkdir()
    cil=[];context=[]
    for prefix in ['/system/etc/selinux','/system/system_ext/etc/selinux','/system/product/etc/selinux']:
        kind='plat' if prefix=='/system/etc/selinux' else ('system_ext' if '/system_ext/' in prefix else 'product')
        for suffix in ['sepolicy.cil','file_contexts']:
            name=kind+'_'+suffix;source=prefix+'/'+name
            assert fs.stat(source),source
            dest=policy/name;fs.dump(source,dest)
            (cil if suffix=='sepolicy.cil' else context).append(dest)
    version=(tree/'etc/selinux/plat_sepolicy_vers.txt').read_text().strip()
    assert version and all(c in '0123456789.' for c in version)
    for kind,prefix in [('plat','/system/etc/selinux'),
                        ('system_ext','/system/system_ext/etc/selinux'),
                        ('product','/system/product/etc/selinux')]:
        path=prefix+'/mapping/'+version+'.cil'
        if fs.stat(path):
            dest=policy/(kind+'-mapping-'+version+'.cil')
            fs.dump(path,dest);cil.append(dest)
    for name in ['plat_pub_versioned.cil','vendor_sepolicy.cil']:
        p=tree/'etc/selinux'/name;assert p.is_file();cil.append(p)
    combined=OUT/'combined-policy'
    run('actual-system-secilc',[TOOLS/'secilc','-m','-M','true','-G','-c','30',*cil,'-o',combined,'-f','/dev/null'])
    contexts=OUT/'combined-file-contexts'
    contexts.write_text('\n'.join(p.read_text() for p in [*context,tree/'etc/selinux/vendor_file_contexts']))
    run('actual-system-checkfc',[TOOLS/'checkfc',combined,contexts])
    for suffix,flag in [('vendor_property_contexts','-p'),('vendor_service_contexts','-s'),('vendor_hwservice_contexts','-l')]:
        run(suffix,[TOOLS/'checkfc',flag,'-e',combined,tree/'etc/selinux'/suffix])
    cases=OUT/'label-cases.txt'
    cases.write_text('/dev/dri/card0 gpu_device\n'
        '/vendor/bin/hw/android.hardware.composer.hwc3-service.drm hal_graphics_composer_default_exec\n'
        '/vendor/bin/hw/android.hardware.graphics.allocator-service.minigbm hal_graphics_allocator_default_exec\n'
        '/vendor/lib64/hw/mapper.minigbm.so same_process_hal_file\n'
        '/vendor/lib64/hw/vulkan.pastel.so same_process_hal_file\n'
        '/vendor/bin/hw/android.hardware.health-service.example hal_health_default_exec\n'
        '/vendor/bin/hw/android.hardware.power-service.example hal_power_default_exec\n')
    q=subprocess.run([str(TOOLS/'checkfc'),'-t',str(contexts),str(cases)],capture_output=True,text=True)
    (OUT/'checkfc-cases.log').write_text(q.stdout+q.stderr)
    assert q.returncode in [0,2],q.stdout+q.stderr
    run('vendor-init-verifier',[TOOLS/'host_init_verifier','--out_vendor='+str(tree),
                               '--property-contexts='+str(tree/'etc/selinux/vendor_property_contexts')])
    native_context_checker=ROOT/'scripts/check_ack_native_hal_contexts.py'
    run('native-hal-contexts',['python3',native_context_checker,
        '--contexts',tree/'etc/selinux/vendor_service_contexts','--manifests',tree/'etc/vintf/manifest'])

    # Resolve real vendor/system/runtime-APEX code for both Android ABIs.
    apex=OUT/'runtime.apex';fs.dump('/system/apex/com.android.runtime.apex',apex)
    payload=OUT/'runtime-payload.img'
    with zipfile.ZipFile(apex) as z:payload.write_bytes(z.read('apex_payload.img'))
    runtime=Ext4(payload,OUT);graphs={};checks=0
    def is_elf(p):
        if not p.is_file():return False
        with p.open('rb') as stream:return stream.read(4)==b'\x7fELF'
    elfs=[p for p in tree.rglob('*') if is_elf(p)]
    checker=ROOT/'scripts/check_ack_elf.py';reader=ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/llvm-readobj'
    run('elf-version-tests',['python3',ROOT/'scripts/test_ack_elf.py'])
    for bits,lib in [(64,'lib64'),(32,'lib')]:
        graph={};directory=OUT/('elf-'+str(bits));directory.mkdir()
        roots=[p for p in elfs if elf(p)[0]==bits]
        pending=[n for p in roots for n in elf(p)[1]]
        while pending:
            name=pending.pop()
            if name in graph:continue
            assert '/' not in name and name.endswith('.so'),name
            source=tree/lib/name
            if source.is_file():origin='vendor/'+lib+'/'+name
            else:
                path=fs.resolve('/system/'+lib+'/'+name);source=directory/name
                if path.startswith('/apex/com.android.runtime/'):
                    runtime.dump(path.removeprefix('/apex/com.android.runtime'),source)
                else:
                    assert fs.stat(path),('Unresolved dependency',bits,name,path)
                    fs.dump(path,source)
                origin=path
            actual_bits,needed=elf(source);assert actual_bits==bits,(name,actual_bits)
            graph[name]={'path':str(source.relative_to(ROOT)),'origin':origin,'sha256':sha(source),'needed':needed}
            pending.extend(needed)
        for index,p in enumerate(roots):
            needed=set();todo=list(elf(p)[1])
            while todo:
                name=todo.pop()
                if name in needed:continue
                needed.add(name);todo.extend(graph[name]['needed'])
            run('elf-'+str(bits)+'-'+str(index),['python3',checker,'--llvm-readobj',reader,
                '--max-page-size','4096',*[a for n in sorted(needed) for a in ['--shared-lib',ROOT/graph[n]['path']]],p])
            checks+=1
        graphs[str(bits)]=graph

    sphal_checker=ROOT/'scripts/check_ack_sphal_labels.py'
    run('sphal-labels',['python3',sphal_checker,'--vendor-root',tree,'--contexts',contexts])
    image=OUT/'vendor.img';assert not image.exists()
    image.touch();image.chmod(0o644)
    # Compact loop-backed image, independent of Huawei's vendor partition size.
    payload_size=sum(p.stat().st_size for p in tree.rglob('*') if p.is_file())
    image_size=max(256*1024*1024,
        ((payload_size+64*1024*1024+128*1024*1024-1)//(128*1024*1024))*(128*1024*1024))
    with image.open('r+b') as f:f.truncate(image_size)
    run('mke2fs',[TOOLS/'mke2fs','-t','ext4','-b','4096','-I','256','-m','0',
                 '-O','^has_journal','-L','lya-ack-vendor','-F',image])
    fsconfig=OUT/'fs-config.txt'
    entries=[tree,*sorted(tree.rglob('*'))]
    fsconfig.write_text(''.join(('vendor/'+str(p.relative_to(tree)) if p!=tree else '/')+
                               ' 0 0 '+format(stat.S_IMODE(p.stat().st_mode),'o')+'\n' for p in entries))
    run('e2fsdroid',[TOOLS/'e2fsdroid','-e','-f',tree,'-a','/vendor','-S',contexts,'-C',fsconfig,image])
    run('e2fsck',['e2fsck','-fn',image])
    checked=Ext4(image,OUT);files={}
    for p in entries:
        if p==tree or not p.is_file():continue
        path='/'+str(p.relative_to(tree));data=checked.read(path,limit=max(128*1024*1024,p.stat().st_size))
        assert hashlib.sha256(data).hexdigest()==sha(p),path
        files['vendor'+path]={'sha256':sha(p),'bytes':p.stat().st_size,'mode':oct(stat.S_IMODE(p.stat().st_mode))}
    digest=sha(image);archive=ROOT/'artifacts'/('android17-ack-graphics-vendor-'+digest[:12]);archive.mkdir()
    image.rename(archive/'vendor.img')
    maintained=[*sorted((ROOT/'device/huawei/lya_ack').rglob('*')),ROOT/'scripts/build_ack_graphics_policy.sh',Path(__file__)]
    inputs=[p for p in maintained if p.is_file()]+[BASE,system_report,policy_report,log,contexts,cases,combined,fsconfig,checker,reader,native_context_checker,sphal_checker,
        TOOLS/'e2fsdroid',TOOLS/'mke2fs',TOOLS/'secilc',TOOLS/'checkfc',TOOLS/'host_init_verifier',
        ROOT/'scripts/test_ack_elf.py',ROOT/'work/android/build/make/tools/check_elf_file.py',
        ROOT/'work/android/bionic/linker/linker.cpp',ROOT/'work/android/bionic/linker/linker_soinfo.cpp',
        *[p for p in (PRODUCT/'vendor').rglob('*') if p.is_file()]]
    inputs += [heap_source,audio_report,*[ROOT/name for name in audio['inputs']]]
    report=dict(status='graphics_vendor_image_actual_system_policy_and_elfs_checked_not_device_tested',
        image={'path':str((archive/'vendor.img').relative_to(ROOT)),'sha256':digest,'bytes':image_size},
        system_image_sha256=BASE_SHA,files=files,library_graphs=graphs,elfs_checked=checks,
        dalvik_heap_profile={'source':str(heap_source.relative_to(ROOT)),'properties':heap_defaults},
        hardware_timeout_multiplier=5,
        policy_version=version,actual_system_policy_linked=True,neverallows_disabled=False,
        host_init_checked=True,native_hal_service_contexts_checked=True,sphal_dependency_labels_checked=True,bionic_symbol_version_semantics_checked=True,hardware_tested=False,android_ui_verified=False,
        health_reference_service={'instance':'android.hardware.health.IHealth/default','version':5,
            'implementation':'unmodified AOSP health-service.example',
            'real_battery_telemetry_verified':False},
        power_reference_service={'instance':'android.hardware.power.IPower/default','version':7,
            'implementation':'unmodified AOSP power-service.example',
            'real_huawei_power_control_verified':False},
        audio_reference_apex={**{name:audio[name] for name in
            ['manifest','image','root','init_rc','elfs_checked','instances','host_verified','real_huawei_audio_verified']},
            'host_report':{'path':str(audio_report.relative_to(ROOT)),'sha256':sha(audio_report)}},
        inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
        limits=['Runtime linker namespace resolution and HAL behavior need a device test.',
                'Graphics and AOSP reference Health/Power/Audio services are packaged; real Huawei battery/power/audio control and full device VINTF compatibility are not claimed.'])
    (ROOT/'reports/kernel-ack-graphics-vendor.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_GRAPHICS_VENDOR_IMAGE_PREPARED',report['image'],checks,flush=True)


if __name__=='__main__':main()
