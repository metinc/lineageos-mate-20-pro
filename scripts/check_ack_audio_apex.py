#!/usr/bin/env python3
"""Check the reference Audio APEX against the actual staged Android system."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from elftools.elf.elffile import ELFFile
from check_image import Ext4, debug_quote

ROOT=Path(__file__).resolve().parents[1]
TOOLS=ROOT/'work/out-gapps/host/linux-x86/bin'

def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def elf(p):
    with p.open('rb') as f:
        e=ELFFile(f);d=e.get_section_by_name('.dynamic')
        return e.elfclass, [x.needed for x in d.iter_tags() if x.entry.d_tag=='DT_NEEDED']

def check(vendor,system_report,out):
    vendor=vendor.resolve();out=out.resolve()
    assert vendor.is_relative_to(ROOT/'work') and out.is_relative_to(ROOT/'work')
    out.mkdir(exist_ok=True)
    def run(name,argv):
        p=subprocess.run([str(a) for a in argv],capture_output=True,text=True,timeout=240)
        (out/(name+'.log')).write_text(p.stdout+p.stderr)
        assert p.returncode==0,(name,p.stdout[-1000:],p.stderr[-2000:])
        return p.stdout
    apex=vendor/'apex/com.android.hardware.audio.apex'
    manifest=json.loads(run('manifest',[TOOLS/'deapexer','info',apex]))
    assert manifest['name']=='com.android.hardware.audio' and int(manifest['version'])==1
    assert run('payload-type',[TOOLS/'deapexer','info','--print-payload-type',apex]).strip()=='ext4'
    payload=out/'audio-payload.img'
    with zipfile.ZipFile(apex) as z:
        assert z.testzip() is None
        assert z.read('apex_pubkey')==(ROOT/'work/android/hardware/interfaces/apexkey/com.android.hardware.avbpubkey').read_bytes()
        payload.write_bytes(z.read('apex_payload.img'))
    run('payload-avb',[TOOLS/'avbtool','verify_image','--image',payload,
        '--key',ROOT/'work/android/hardware/interfaces/apexkey/com.android.hardware.pem'])
    tree=out/'root';assert not tree.exists(),'Inspect an existing APEX check before replacing it'
    run('extract',[TOOLS/'deapexer','--debugfs_path',TOOLS/'debugfs_static',
        '--fsckerofs_path',TOOLS/'fsck.erofs','extract',apex,tree])
    fs=Ext4(payload,out)
    for name in ['android.hardware.audio.service-aidl.example','android.hardware.audio.effect.service-aidl.example']:
        path='/bin/hw/'+name;label=out/'label-readback';label.unlink(missing_ok=True)
        fs.command('ea_get -f '+debug_quote(str(label))+' '+debug_quote(path)+' security.selinux')
        assert label.read_bytes()==b'u:object_r:hal_audio_default_exec:s0\0',path
        assert fs.stat(path)['mode'] & 0o111,path
    instances=set()
    for p in (tree/'etc/vintf').glob('*.xml'):
        for hal in ET.parse(p).getroot().findall('hal'):
            if hal.get('format')=='aidl':
                instances.update((hal.findtext('name'),hal.findtext('version'),q.text) for q in hal.findall('fqname'))
    required={('android.hardware.audio.core','4','IConfig/default'),
              ('android.hardware.audio.core','4','IModule/default'),
              ('android.hardware.audio.effect','4','IFactory/default')}
    assert required<=instances
    rc=tree/'etc/android.hardware.audio.service-aidl.example.rc'
    assert 'service vendor.audio-hal-aidl ' in rc.read_text() and 'service vendor.audio-effect-hal-aidl ' in rc.read_text()
    # Resolve the actual local include closure; never fetch XML from the network.
    config=vendor/'etc/audio_policy_configuration.xml';pending=[config];xmls={}
    while pending:
        p=pending.pop();assert p.resolve().is_relative_to(vendor/'etc') and p.is_file(),p
        if str(p) in xmls:continue
        xmls[str(p)]=sha(p)
        for include in ET.parse(p).getroot().iter('{http://www.w3.org/2001/XInclude}include'):
            href=include.get('href');assert href and '/' not in href and ':' not in href,href
            pending.append(p.parent/href)
    spec=json.loads(system_report.read_text());image=ROOT/spec['image']['path'];assert sha(image)==spec['image']['sha256']
    system=Ext4(image,out);runtime_apex=out/'runtime.apex';system.dump('/system/apex/com.android.runtime.apex',runtime_apex)
    runtime_payload=out/'runtime-payload.img'
    with zipfile.ZipFile(runtime_apex) as z:runtime_payload.write_bytes(z.read('apex_payload.img'))
    runtime=Ext4(runtime_payload,out);graphs={};roots=[]
    for p in tree.rglob('*'):
        if not p.is_file():continue
        assert p.resolve().is_relative_to(tree)
        with p.open('rb') as f:
            if f.read(4)==b'\x7fELF':roots.append(p)
    reader=ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/llvm-readobj'
    for bits,lib in [(64,'lib64'),(32,'lib')]:
        graph={};dest=out/('elf-'+str(bits));dest.mkdir()
        these=[p for p in roots if elf(p)[0]==bits];pending=[n for p in these for n in elf(p)[1]]
        while pending:
            name=pending.pop()
            if name in graph:continue
            assert '/' not in name and name.endswith('.so'),name
            source=tree/lib/name;origin='/apex/com.android.hardware.audio/'+lib+'/'+name
            if not source.is_file():
                assert name in manifest.get('requireNativeLibs',[]),('Undeclared external APEX dependency',name)
                source=vendor/lib/name;origin='/vendor/'+lib+'/'+name
                if not source.is_file():
                    path=system.resolve('/system/'+lib+'/'+name);source=dest/name;origin=path
                    if path.startswith('/apex/com.android.runtime/'):
                        runtime.dump(path.removeprefix('/apex/com.android.runtime'),source)
                    else:
                        assert system.stat(path),('Missing external dependency',bits,name,path)
                        system.dump(path,source)
            actual,needed=elf(source);assert actual==bits
            graph[name]={'path':str(source.relative_to(ROOT)),'sha256':sha(source),'origin':origin,'needed':needed}
            if origin.startswith('/apex/com.android.hardware.audio/'):
                pending.extend(needed)
        for index,p in enumerate(these):
            needed=set();todo=list(elf(p)[1])
            while todo:
                name=todo.pop()
                if name in needed:continue
                needed.add(name)
                if graph[name]['origin'].startswith('/apex/com.android.hardware.audio/'):
                    todo.extend(graph[name]['needed'])
            run(f'elf-{bits}-{index}',['python3',ROOT/'scripts/check_ack_elf.py','--llvm-readobj',reader,
                '--max-page-size','4096',*[a for n in sorted(needed) for a in ['--shared-lib',ROOT/graph[n]['path']]],p])
        graphs[str(bits)]=graph
    inputs=[Path(__file__),apex,image,system_report,ROOT/'scripts/check_ack_elf.py',reader,
            ROOT/'work/android/hardware/interfaces/audio/aidl/default/apex/com.android.hardware.audio/Android.bp',
            ROOT/'work/android/hardware/interfaces/audio/aidl/default/main.cpp',
            ROOT/'work/android/hardware/interfaces/audio/aidl/default/primary/StreamPrimary.cpp',
            ROOT/'work/android/hardware/interfaces/apexkey/com.android.hardware.avbpubkey',
            *[Path(x) for x in xmls],*sorted((tree/'etc/vintf').glob('*.xml')),rc,
            *[TOOLS/x for x in ['deapexer','avbtool','debugfs_static','fsck.erofs']]]
    report={'status':'audio_apex_payload_signature_labels_vintf_xml_and_elfs_host_verified_not_device_tested',
        'manifest':manifest,'image':{'path':str(apex.relative_to(ROOT)),'sha256':sha(apex),'bytes':apex.stat().st_size},
        'root':str(tree.relative_to(ROOT)),'init_rc':{'path':str(rc.relative_to(ROOT)),'sha256':sha(rc)},
        'elfs_checked':len(roots),'library_graphs':graphs,'xml_include_files':len(xmls),
        'instances':[list(x) for x in sorted(required)],'host_verified':True,'hardware_tested':False,
        'real_huawei_audio_verified':False,'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},
        'limits':['APEX-local dependencies and declared external provider ABI are checked. External providers own namespaces, live linker configuration, service registration and Huawei audio hardware require device validation.']}
    (out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_AUDIO_APEX_HOST_VERIFIED',len(roots),'ELFs',len(xmls),'XMLs',flush=True)
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor-root',type=Path,required=True)
    parser.add_argument('--system-report',type=Path,required=True)
    parser.add_argument('--work-dir',type=Path,required=True)
    a=parser.parse_args();check(a.vendor_root,a.system_report.resolve(),a.work_dir)
