#!/usr/bin/env python3
"""Reproduce the matched installed policy, then add only thermal labels/read access."""
import argparse,hashlib,json,re,subprocess
from pathlib import Path
from check_image import Ext4
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'work/ack-thermal-hal-policy-v1'
POLICY=ROOT/'device/huawei/lya_ack_mali/sepolicy/vendor'
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    global OUT
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision",type=int,choices=[1,2],default=2)
    args=parser.parse_args();OUT=ROOT/("work/ack-thermal-hal-policy-v"+str(args.revision))
    OUT.mkdir(exist_ok=True)
    image_path=ROOT/'work/ack-thermal-hal-integration-v2/manifest.json';images=json.loads(image_path.read_text())
    system_path=ROOT/'work/ack-charging-system-v1/system.img';vendor_path=ROOT/images['vendor_path']
    assert sha(system_path)==images['system_sha256'] and sha(vendor_path)==images['vendor_sha256']
    system,vendor=Ext4(system_path,OUT),Ext4(vendor_path,OUT)
    version=vendor.read('/etc/selinux/plat_sepolicy_vers.txt').decode().strip()
    genfs=vendor.read('/etc/selinux/genfs_labels_version.txt').decode().strip()
    assert version==genfs=='202604'
    cils=[]
    def extract(fs,path,name,required=True):
        if fs.stat(path) is None:
            assert not required,path;return
        p=OUT/name;p.write_bytes(fs.read(path));cils.append(p)
    for prefix,kind in [('/system','plat'),('/system/system_ext','system_ext'),('/system/product','product')]:
        extract(system,prefix+'/etc/selinux/'+kind+'_sepolicy.cil',kind+'_sepolicy.cil')
        for suffix in ['.cil','.compat.cil']:
            extract(system,prefix+'/etc/selinux/mapping/'+version+suffix,kind+'-mapping-'+version+suffix,required=kind=='plat'and suffix=='.cil')
    extract(system,'/system/etc/selinux/plat_sepolicy_genfs_'+genfs+'.cil','plat_genfs.cil')
    for name in ['plat_pub_versioned.cil','vendor_sepolicy.cil']:extract(vendor,'/etc/selinux/'+name,name)
    compiler=ROOT/'work/out-gapps/host/linux-x86/bin/secilc'
    def compile_policy(paths,target,log):
        command=[str(compiler),'-m','-M','true','-G','-c','30',*map(str,paths),'-o',str(target),'-f','/dev/null']
        result=subprocess.run(command,text=True,capture_output=True,timeout=180)
        log.write_text(result.stdout+result.stderr);assert result.returncode==0,result.stderr
        return command
    baseline=OUT/'baseline-policy';command=compile_policy(cils,baseline,OUT/'baseline.log')
    installed=vendor.read('/etc/selinux/precompiled_sepolicy')
    assert baseline.read_bytes()==installed,'Policy input/flag mismatch: refuse to patch a different baseline'
    te=(POLICY/'thermal.te').read_text()
    assert re.findall(r'allow\s+(\w+)\s+(\w+):(\w+)\s*\{([^}]+)\};',te)==[
        ('hal_thermal_default','sysfs_thermal','dir',' open read getattr search '),
        ('hal_thermal_default','sysfs_thermal','file',' open read getattr ')]
    genfs_source=(POLICY/'genfs_contexts').read_text()
    line='genfscon sysfs /devices/virtual/thermal u:object_r:sysfs_thermal:s0'
    assert genfs_source.count(line)==1
    class_line='genfscon sysfs /class/thermal u:object_r:sysfs_thermal:s0'
    if args.revision==2:assert genfs_source.count(class_line)==1
    additions='''\n; Unified ACK thermal reader: no writes or generic-sysfs allow.\n(allow hal_thermal_default sysfs_thermal_202604 (dir (open read getattr search)))\n(allow hal_thermal_default sysfs_thermal_202604 (file (open read getattr)))\n(genfscon sysfs "/devices/virtual/thermal" (u object_r sysfs_thermal ((s0) (s0))))\n'''
    if args.revision==2:additions+='(genfscon sysfs "/class/thermal" (u object_r sysfs_thermal ((s0) (s0))))\n'
    current=(OUT/'vendor_sepolicy.cil').read_text();assert '/devices/virtual/thermal' not in current
    patched=OUT/'vendor-thermal.cil';patched.write_text(current+additions)
    policy=OUT/'thermal-policy';new_command=compile_policy([*cils[:-1],patched],policy,OUT/'thermal.log')
    assert policy.read_bytes()!=installed
    neverallows=sum(p.read_text().count('(neverallow')for p in cils)
    assert neverallows>6000
    report={'status':'matched_policy_reproduced_and_thermal_read_only_extension_compiled','device_tested':False,
            'baseline_byte_identical':True,'baseline_sha256':sha(baseline),'policy_sha256':sha(policy),'vendor_cil_sha256':sha(patched),
            'policy_path':str(policy.relative_to(ROOT)),'vendor_cil_path':str(patched.relative_to(ROOT)),
            'neverallow_forms_checked':neverallows,'neverallows_disabled':False,
            'source_changes':['thermal.te read-only directory/file access','genfs_contexts virtual thermal subtree label']+(['thermal class directory label']if args.revision==2 else []),
            'commands':[command,new_command],
            'inputs':{str(p.relative_to(ROOT)):sha(p)for p in [Path(__file__).resolve(),image_path,system_path,vendor_path,compiler,POLICY/'thermal.te',POLICY/'genfs_contexts',*cils]}}
    (ROOT/('reports/ack-thermal-hal-policy-host'+(''if args.revision==1 else '-v2')+'.json')).write_text(json.dumps(report,indent=2)+'\n');print('THERMAL_READ_ONLY_POLICY_COMPILED',neverallows,sha(policy))
if __name__=='__main__':main()
