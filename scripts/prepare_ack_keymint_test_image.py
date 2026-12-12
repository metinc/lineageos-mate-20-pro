#!/usr/bin/env python3
"""Build a distinct volatile-data SOFTWARE KeyMint image from the pinned last trial."""
import hashlib
import argparse
import io
import json
from pathlib import Path
import shutil
import subprocess
import zipfile
from elftools.elf.elffile import ELFFile
from check_image import Ext4, debug_quote

ROOT=Path(__file__).resolve().parents[1]
WORK=ROOT/'work/keymint-software-test/image'
PRODUCT=ROOT/'work/out-gapps/target/product/lya'
FILES=ROOT/'device/huawei/lya/ack/keymint-test'
BASE=ROOT/'artifacts/android17-system-2f69ba346cb1/system.img'
BASE_SHA='2f69ba346cb1b41833f2f7b705cbc45d5e7c41b4c6b7c5becada6e157e7b7f2c'


def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def elf(data):
    f=ELFFile(io.BytesIO(data));assert f.elfclass==64 and f['e_machine']=='EM_AARCH64'
    dynamic=f.get_section_by_name('.dynamic')
    needed=[t.needed for t in dynamic.iter_tags() if t.entry.d_tag=='DT_NEEDED']
    sonames=[t.soname for t in dynamic.iter_tags() if t.entry.d_tag=='DT_SONAME']
    return needed,sonames


def main():
    global WORK
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--work-dir',type=Path,default=WORK)
    parser.add_argument('--report',type=Path,default=ROOT/'reports/kernel-ack-keymint-software-test-image.json')
    parser.add_argument('--optional-provider-fix',action='store_true')
    parser.add_argument('--ramdata-ext4',action='store_true')
    parser.add_argument('--kernel-log',action='store_true')
    parser.add_argument('--service-report',type=Path,default=ROOT/'reports/kernel-ack-keymint-software-test-build.json')
    args=parser.parse_args()
    WORK=args.work_dir.resolve()
    assert WORK.is_relative_to(ROOT/'work') and args.report.resolve().is_relative_to(ROOT/'reports')
    WORK.mkdir(parents=True,exist_ok=True)
    tested=args.service_report.resolve();spec=json.loads(tested.read_text())
    for name,digest in spec['inputs'].items():assert sha(ROOT/name)==digest,name
    assert sha(BASE)==BASE_SHA
    fs=Ext4(BASE,WORK)
    apex=WORK/'runtime.apex';fs.dump('/system/apex/com.android.runtime.apex',apex)
    payload=WORK/'runtime-payload.img'
    with zipfile.ZipFile(apex) as z:payload.write_bytes(z.read('apex_payload.img'))
    runtime=Ext4(payload,WORK)
    extracted=WORK/'elf';extracted.mkdir(exist_ok=True)
    binary=ROOT/spec['binary']['path'];assert sha(binary)==spec['binary']['sha256']
    additions={
        '/system/system_ext/bin/hw/lya-ack-keymint-software-test':(binary,0o755,'lya_ack_keymint_test_exec'),
        '/system/system_ext/etc/init/init.lya-ack-keymint-test.rc':(FILES/'init.lya-ack-keymint-test.rc',0o644,'system_file'),
        '/system/system_ext/etc/vintf/manifest/manifest.lya-ack-keymint-test.xml':(FILES/'manifest.lya-ack-keymint-test.xml',0o644,'system_file'),
    }
    code_binaries=[binary]
    if args.ramdata_ext4:
        formatter=PRODUCT/'system/bin/mke2fs'
        additions['/system/bin/mke2fs']=(formatter,0o755,'e2fs_exec')
        additions['/system/etc/mke2fs.conf']=(PRODUCT/'system/etc/mke2fs.conf',0o644,'system_file')
        additions['/system/etc/init/hw/init.lya-ack-platform.rc']=(FILES/'init.lya-ack-ramdata-platform.rc',0o644,'system_file')
        code_binaries.append(formatter)
    if args.kernel_log:
        prop_path='/system/product/etc/build.prop'
        original_props=fs.read(prop_path).decode()
        props='\n'.join(line for line in original_props.splitlines()
                        if not line.startswith(('ro.logd.kernel=','persist.logd.size.kernel=')))
        prop_file=WORK/'product-build-with-kernel-log.prop'
        prop_file.write_text(props+'\n# Isolated ACK userdebug boot diagnostics.\nro.logd.kernel=true\npersist.logd.size.kernel=2M\n')
        additions[prop_path]=(prop_file,0o644,'system_file')
    optional_report=None
    if args.optional_provider_fix:
        optional_report=ROOT/'reports/kernel-ack-keymint-optional-provider-build.json'
        optional=json.loads(optional_report.read_text())
        assert optional['status']=='optional_strongbox_lookup_host_cases_and_arm64_library_build_passed'
        for name,digest in optional['inputs'].items():assert sha(ROOT/name)==digest,name
        lib=ROOT/optional['binary']['path'];assert sha(lib)==optional['binary']['sha256']
        additions['/system/lib64/libkm_compat.so']=(lib,0o644,'system_lib_file')
    graph={};pending=[name for executable in code_binaries for name in elf(executable.read_bytes())[0]]
    pending += [Path(p).name for p in additions if p.startswith('/system/lib64/')]

    while pending:
        name=pending.pop()
        if name in graph:continue
        assert '/' not in name and name.endswith('.so'),name
        path='/system/lib64/'+name;resolved=fs.resolve(path);dest=extracted/name
        if path in additions:
            shutil.copyfile(additions[path][0],dest);origin='override:'+path
        elif resolved.startswith('/apex/com.android.runtime/'):

            runtime.dump(resolved.removeprefix('/apex/com.android.runtime'),dest)
            origin=resolved
        elif fs.stat(resolved):
            fs.dump(resolved,dest);origin=resolved
        else:
            assert resolved==path,('Unresolved non-runtime namespace',name,resolved)
            source=PRODUCT/'system/lib64'/name
            assert source.is_file(),name
            shutil.copyfile(source,dest);origin='addition:'+path
            additions[path]=(source,0o644,'system_lib_file')
        needed,sonames=elf(dest.read_bytes());assert sonames==[name],(name,sonames)
        graph[name]={'path':str(dest.relative_to(ROOT)),'origin':origin,'sha256':sha(dest),'needed':needed}
        pending.extend(needed)
    # Validate newly introduced code against the complete actual image/APEX group,
    # without --allow-undefined-symbols or fake-latest interface substitutions.
    checker=ROOT/'work/out-gapps/host/linux-x86/bin/check_elf_file'
    reader=ROOT/'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/llvm-readobj'
    new_elfs=[*code_binaries,*[src for path,(src,_,_) in additions.items() if path.startswith('/system/lib64/')]]
    for index,path in enumerate(new_elfs):
        reachable=set();todo=list(elf(path.read_bytes())[0])
        while todo:
            name=todo.pop()
            if name in reachable:continue
            reachable.add(name);todo.extend(graph[name]['needed'])
        command=[str(checker),'--llvm-readobj',str(reader),'--max-page-size','4096',
                 *[a for name in sorted(reachable) for a in ['--shared-lib',str(ROOT/graph[name]['path'])]],str(path)]
        run=subprocess.run(command,capture_output=True,text=True)
        (WORK/f'elf-{index}.log').write_text(run.stdout+run.stderr)
        assert run.returncode==0,(path,run.stdout,run.stderr)
    for name in ['system_ext_sepolicy.cil','system_ext_file_contexts','system_ext_sepolicy_and_mapping.sha256']:
        additions['/system/system_ext/etc/selinux/'+name]=(PRODUCT/'system/system_ext/etc/selinux'/name,0o644,
            'file_contexts_file' if name=='system_ext_file_contexts' else 'system_file')
    combined_contexts=WORK/'combined-file-contexts'
    context_inputs=[PRODUCT/'system/etc/selinux/plat_file_contexts',
                    PRODUCT/'system/system_ext/etc/selinux/system_ext_file_contexts',
                    PRODUCT/'system/product/etc/selinux/product_file_contexts']
    combined_contexts.write_text('\n'.join(p.read_text() for p in context_inputs))
    context_cases=WORK/'context-cases.txt'
    context_cases.write_text(''.join(path+' '+kind+'\n' for path,(_,_,kind) in additions.items()))
    if args.ramdata_ext4:
        with context_cases.open('a') as f:f.write('/dev/block/ram0 userdata_block_device\n')
    fc=subprocess.run([str(ROOT/'work/out-gapps/host/linux-x86/bin/checkfc'),'-t',
                       str(combined_contexts),str(context_cases)],capture_output=True,text=True)
    (WORK/'checkfc.log').write_text(fc.stdout+fc.stderr)
    # checkfc reserves exit 2 for untested OTHER regex rules. All supplied
    # paths have passed before it emits this coverage-only status (exit 1
    # rejects any wrong type or failed lookup). We test this image delta.
    fc_source=ROOT/'work/android/system/sepolicy/tools/checkfc.c'
    assert '#define EXIT_MISSING_TEST_ENTRIES 2' in fc_source.read_text()
    assert fc.returncode in (0,2),(fc.stdout+fc.stderr)[-2000:]
    candidate=WORK/'system-keymint-test.img'
    assert not candidate.exists(),'Existing candidate must be inspected, not overwritten'
    subprocess.run(['cp','--reflink=auto','--sparse=always',str(BASE),str(candidate)],check=True)
    commands=[];labels=WORK/'labels';labels.mkdir(exist_ok=True)
    for path,(source,mode,kind) in additions.items():
        assert source.is_file() and fs.stat(str(Path(path).parent))
        if fs.stat(path):commands.append('rm '+debug_quote(path))
        commands.append('write '+debug_quote(str(source))+' '+debug_quote(path))
        for field,value in [('mode','0'+format(0o100000|mode,'o')),('uid','0'),('gid','0')]:
            commands.append('set_inode_field '+debug_quote(path)+' '+field+' '+value)
        label=labels/kind;label.write_bytes(('u:object_r:'+kind+':s0').encode()+b'\0')
        commands.append('ea_set -f '+debug_quote(str(label))+' '+debug_quote(path)+' security.selinux')
    batch=WORK/'debugfs-commands.txt';batch.write_text('\n'.join(commands)+'\n')
    run=subprocess.run(['debugfs','-w','-f',str(batch),str(candidate)],capture_output=True,text=True)
    (WORK/'debugfs.log').write_text(run.stdout+run.stderr);assert run.returncode==0
    assert "Couldn't parse" not in run.stderr
    checked=Ext4(candidate,WORK)
    for path,(source,mode,kind) in additions.items():
        assert checked.read(path)==source.read_bytes(),path
        assert checked.stat(path)['mode']==mode,path
        label_readback=WORK/'label-readback.bin'
        checked.command('ea_get -f '+debug_quote(str(label_readback))+' '+debug_quote(path)+' security.selinux')
        assert label_readback.read_bytes()==('u:object_r:'+kind+':s0').encode()+b'\0',path
    previous=json.loads((ROOT/'work/kernel-ack-6.18/android-init/android17-image-file-hashes.json').read_text())
    replaced_controls={'system/system_ext/etc/selinux/system_ext_sepolicy.cil'}
    if args.ramdata_ext4:replaced_controls.add('system/etc/init/hw/init.lya-ack-platform.rc')
    hashes={}
    for path,old in previous.items():
        data=checked.read('/'+path,limit=256*1024**2);digest=hashlib.sha256(data).hexdigest()
        if path not in replaced_controls:assert digest==old['sha256'],path
        hashes[path]={'sha256':digest,'bytes':len(data)}
    for path,(source,_,_) in additions.items():hashes[path.removeprefix('/') ]={'sha256':sha(source),'bytes':source.stat().st_size}
    (WORK/'image-file-hashes.json').write_text(json.dumps(hashes,indent=2)+'\n')
    check=subprocess.run(['e2fsck','-fn',str(candidate)],capture_output=True,text=True)
    (WORK/'e2fsck.log').write_text(check.stdout+check.stderr);assert check.returncode==0,check.stdout+check.stderr
    digest=sha(candidate);archive=ROOT/'artifacts'/('android17-keymint-software-test-'+digest[:12]);archive.mkdir(exist_ok=True)
    dest=archive/'system.img';assert not dest.exists();candidate.rename(dest)
    inputs=[Path(__file__),tested,BASE,apex,payload,checker,reader,combined_contexts,context_cases,fc_source,ROOT/'work/out-gapps/host/linux-x86/bin/checkfc',*context_inputs,batch,WORK/'image-file-hashes.json',
            *[p for p,_,_ in additions.values()],*[ROOT/item['path'] for item in graph.values()]]
    if optional_report:inputs.append(optional_report)
    report={'optional_provider_fix':args.optional_provider_fix,'ramdata_ext4_profile':args.ramdata_ext4,
        'ramdata_size_bytes':1073741824 if args.ramdata_ext4 else None,'kernel_log_enabled':args.kernel_log,
        'status':'separate_software_keymint_image_built_elfs_and_ext4_checked_not_device_tested',
        'image':{'path':str(dest.relative_to(ROOT)),'sha256':digest,'bytes':dest.stat().st_size},
        'baseline_sha256':BASE_SHA,'added_or_replaced_files':{p:{'sha256':sha(s),'mode':oct(m),'selinux_type':k} for p,(s,m,k) in additions.items()},
        'library_graph':graph,'new_elfs_checked':len(new_elfs),'context_paths_checked':len(additions)+int(args.ramdata_ext4),'context_checker_returncode':fc.returncode,
        'all_prior_handoff_hashes_preserved_except_explicit_system_ext_policy':not args.ramdata_ext4,
        'explicitly_replaced_handoff_control_files':sorted(replaced_controls),
        'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},'hardware_tested':False,
        'limits':['Static ELF closure/symbol/version checks cover system and runtime-APEX inputs, not dynamic linker namespace behavior.',
                  'Full generic policy tests retain the documented baseline legacy failures.',
                  'A matching test-kernel boot flag, pinned handoff supervisor and phone test remain required.',
                  'SOFTWARE KeyMint has no TEE isolation; only the volatile-data ACK profile is intended.']}
    args.report.write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_KEYMINT_TEST_IMAGE_PREPARED',report['image'],len(graph),'libraries',len(new_elfs),'new ELFs')


if __name__=='__main__':main()
