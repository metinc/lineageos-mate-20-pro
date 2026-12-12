#!/usr/bin/env python3
"""Prepare a separate, hash-matched thermal HAL vendor/handoff set; no phone access."""
import argparse,hashlib,json,shutil,subprocess,sys
from pathlib import Path
from check_image import Ext4,debug_quote
from prepare_ack_usb_startup_initramfs import read_archive
import prepare_ack_usb_initramfs as runtime
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-thermal-hal-integration-v1'
BASE=ROOT/'work/ack-display-integration-v1/vendor-display-v1.img'
PARENT=ROOT/'work/ack-charging-system-v1'
BASE_SHA='32dc99b3229002bbb46be236651644592c032faeb74a9a1bb55681f01c2df1e3'
CPIO_SHA='b666d7a2f7f7558132aeaa56e06c3bf1a0b77972bd2c0c38da9ab440ecbfe3db'
MOUNTS_SHA='0feb7785f22c1d200bc42028c7b774becacc85e5568109cd27675824c157a6e7'
HAL=ROOT/'device/huawei/lya/ack/thermal/hal'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision',type=int,choices=[1,2,3,4],default=1)
    args=parser.parse_args()
    suffix='' if args.revision==1 else '-v'+str(args.revision)
    OUT=ROOT/('work/ack-thermal-hal-integration-v'+str(args.revision))
    assert not OUT.exists(),'Preserve prior image inputs and evidence'
    assert shutil.disk_usage(ROOT).free>4*1024**3
    assert sha(BASE)==BASE_SHA and sha(PARENT/'charging-handoff.cpio')==CPIO_SHA
    mounts=ROOT/'work/ack-display-integration-v1/prepare-mounts-display.sh';assert sha(mounts)==MOUNTS_SHA
    report_path=ROOT/('reports/ack-thermal-hal-build'+('' if args.revision==1 else '-v2')+'.json');build=json.loads(report_path.read_text())
    for p,d in build['inputs'].items():assert sha(ROOT/p)==d,p
    assert build['binder_stability_support'] and build['vendor_compilation_unit']
    binary=ROOT/build['binary'];assert sha(binary)==build['binary_sha256']
    OUT.mkdir(mode=0o700);old=Ext4(BASE,OUT)
    context=old.read('/etc/selinux/vendor_file_contexts')
    assert b'thermal-service\\.lya' not in context
    context+=b'\n/vendor/bin/hw/android\\.hardware\\.thermal-service\\.lya u:object_r:hal_thermal_default_exec:s0\n'
    context_path=OUT/'vendor_file_contexts';context_path.write_bytes(context)
    # The diagnostic vendor policy already defines this standard HAL domain.
    policy=old.read('/etc/selinux/precompiled_sepolicy')
    assert b'hal_thermal_default_exec' in policy and b'hal_thermal_default' in policy
    additions={'/bin/hw/android.hardware.thermal-service.lya':(binary,0o755,'hal_thermal_default_exec'),
               '/etc/init/thermal-lya.rc':(HAL/'thermal-lya.rc',0o644,'vendor_configs_file'),
               '/etc/vintf/manifest/thermal-lya.xml':(HAL/'thermal-lya.xml',0o644,'vendor_configs_file')}
    replacements={'/etc/selinux/vendor_file_contexts':(context_path,0o644,'vendor_file_contexts_file')}
    policy_inputs=[]
    if args.revision>=3:
        policy_report=ROOT/('reports/ack-thermal-hal-policy-host'+(''if args.revision==3 else '-v2')+'.json')
        policy=json.loads(policy_report.read_text())
        assert policy['baseline_byte_identical'] and not policy['neverallows_disabled']
        for name,digest in policy['inputs'].items():assert sha(ROOT/name)==digest,name
        compiled,cil=ROOT/policy['policy_path'],ROOT/policy['vendor_cil_path']
        assert sha(compiled)==policy['policy_sha256'] and sha(cil)==policy['vendor_cil_sha256']
        replacements['/etc/selinux/precompiled_sepolicy']=(compiled,0o644,None)
        replacements['/etc/selinux/vendor_sepolicy.cil']=(cil,0o644,None)
        policy_inputs=[policy_report,compiled,cil]

    image=OUT/('vendor-thermal-v'+str(args.revision)+'.img');subprocess.run(['cp','--reflink=auto','--sparse=always',BASE,image],check=True)
    commands=[];metadata={}
    for target,(source,mode,label_type) in (additions|replacements).items():
        if target in additions:assert old.stat(target) is None,target
        else:
            assert old.stat(target)['type']=='regular'
            commands.append('rm '+debug_quote(target))
        label=OUT/(source.name+'.label')
        if target in replacements:
            old.command('ea_get -f '+debug_quote(str(label))+' '+debug_quote(target)+' security.selinux')
            assert label.read_bytes().endswith(b':s0\0')
        else:
            label.write_bytes(('u:object_r:'+label_type+':s0\0').encode())
        commands.extend(['write '+debug_quote(str(source))+' '+debug_quote(target),
                         'set_inode_field '+debug_quote(target)+' mode '+oct(0o100000|mode).replace('0o','0'),
                         'set_inode_field '+debug_quote(target)+' uid 0','set_inode_field '+debug_quote(target)+' gid 0',
                         'ea_set -f '+debug_quote(str(label))+' '+debug_quote(target)+' security.selinux'])
        metadata[target]={'sha256':sha(source),'mode':mode,'selinux':label.read_bytes().decode().rstrip('\0')}
    patch=OUT/'vendor-debugfs.cmd';patch.write_text('\n'.join(commands)+'\n')
    result=subprocess.run(['debugfs','-w','-f',patch,image],capture_output=True,check=True)
    (OUT/'vendor-debugfs.log').write_bytes(result.stdout+result.stderr)
    changed=Ext4(image,OUT)
    for target,info in metadata.items():
        assert hashlib.sha256(changed.read(target)).hexdigest()==info['sha256']
        assert changed.stat(target)['mode']==info['mode']
        check=OUT/'label-check';changed.command('ea_get -f '+debug_quote(str(check))+' '+debug_quote(target)+' security.selinux')
        assert check.read_bytes()==(info['selinux']+'\0').encode()
    result=subprocess.run(['e2fsck','-fn',image],capture_output=True)
    (OUT/'vendor-e2fsck.log').write_bytes(result.stdout+result.stderr);assert result.returncode==0
    staged=OUT/'runtime';shutil.copytree(PARENT/'runtime',staged)
    header=staged/'android-handoff.h';before=header.read_text()
    assert before.count('vendor-display-v1.img')==2
    after=before.replace('vendor-display-v1.img',image.name)
    for target,(source,unused_mode,unused_label) in replacements.items():
        old_digest=hashlib.sha256(old.read(target)).hexdigest()
        assert after.count(old_digest)==1,target
        after=after.replace(old_digest,sha(source))
    anchor='static bool handoff_graphics_images() {\n    const struct { const char *path, *sha; } checks[] = {\n'
    assert after.count(anchor)==1
    extra=''.join('        {"/mnt/lya-a17-vendor'+target+'", "'+info['sha256']+'"},\n' for target,info in metadata.items() if target in additions)
    header.write_text(after.replace(anchor,anchor+extra))
    text=mounts.read_text().replace('vendor-display-v1.img',image.name)
    for target,(source,unused_mode,unused_label) in replacements.items():
        old_digest=hashlib.sha256(old.read(target)).hexdigest()
        assert text.count(old_digest)==1,target
        text=text.replace(old_digest,sha(source))
    anchor='file="$stage/unencrypted/lya-ack/userdata.img"';assert text.count(anchor)==1
    extra=''.join('[ "$(tb sha256sum /mnt/lya-a17-vendor'+target+')" = "'+info['sha256']+'  /mnt/lya-a17-vendor'+target+'" ]\n' for target,info in metadata.items() if target in additions)
    mountfile=OUT/'prepare-mounts-thermal.sh';mountfile.write_text(text.replace(anchor,extra+anchor))
    before_archive=read_archive((PARENT/'charging-handoff.cpio').read_bytes())
    runtime.RUNTIME=staged;runtime.WORKDIR=OUT/'runtime-build'
    init,unused,compile_commands,inputs=runtime.compile_runtime(False)
    after_archive=dict(before_archive);mode,unused,major,minor=before_archive['sbin/lya-usb-init']
    after_archive['sbin/lya-usb-init']=(mode,init.read_bytes(),major,minor)
    handoff=OUT/'thermal-handoff.cpio';handoff.write_bytes(runtime.archive([(name,*entry)for name,entry in after_archive.items()]))
    assert read_archive(handoff.read_bytes())==after_archive
    assert [name for name in before_archive if before_archive[name]!=after_archive[name]]==['sbin/lya-usb-init']
    changed_runtime=[str(p.relative_to(staged))for p in staged.rglob('*') if p.is_file() and p.read_bytes()!=(PARENT/'runtime'/p.relative_to(staged)).read_bytes()]
    assert changed_runtime==['android-handoff.h']
    for p in [Path(__file__).resolve(),report_path,BASE,PARENT/'charging-handoff.cpio',mounts,*policy_inputs,*HAL.glob('*')]:
        if p.is_file():inputs[str(p.relative_to(ROOT))]=sha(p)
    report={'status':'thermal_hal_matched_vendor_handoff_host_prepared_not_staged','vendor_name':image.name,'vendor_path':str(image.relative_to(ROOT)),'vendor_sha256':sha(image),
            'handoff_path':str(handoff.relative_to(ROOT)),'handoff_sha256':sha(handoff),'mounts_path':str(mountfile.relative_to(ROOT)),'mounts_sha256':sha(mountfile),
            'base_vendor_sha256':BASE_SHA,'system_sha256':'8c964b4e1b757b4904d841291356ea385ff9ab418415c4dbc6c782d892e23175',
            'files':metadata,'runtime_changed_files':changed_runtime,'cpio_changed_files':['sbin/lya-usb-init'],'ext4_check_passed':True,
            'selinux':'Existing permissive diagnostic profile and standard hal_thermal_default domain; enforcing acceptance remains open.',
            'compile_commands':compile_commands,'inputs':inputs}
    (OUT/'manifest.json').write_text(json.dumps(report,indent=2)+'\n')
    (ROOT/('reports/ack-thermal-hal-images-host'+suffix+'.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('THERMAL_HAL_MATCHED_IMAGES_PREPARED',report['vendor_sha256'])
if __name__=='__main__':main()
