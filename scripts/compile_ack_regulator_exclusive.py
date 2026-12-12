#!/usr/bin/env python3
"""Compile full original/patched regulator core against real pinned headers."""
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
OUT=BASE/'ufs-port/exclusive-tests/full-core'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    common=BASE/'common'
    pin=json.loads((ROOT/'config/kernel-ack.json').read_text())['commit']
    if subprocess.check_output(['git','-C',str(common),'rev-parse','HEAD'],text=True).strip()!=pin or subprocess.check_output(['git','-C',str(common),'status','--porcelain']):
        raise RuntimeError('ACK baseline differs from clean pin')
    adapter_path=ROOT/'reports/kernel-ack-ufs-adapter-compile.json'
    adapter=json.loads(adapter_path.read_text())
    for key in ('compiler','config','header_archive'):
        if sha(ROOT/adapter[key]['path'])!=adapter[key]['sha256']:
            raise RuntimeError('Compile dependency changed: '+key)
    command=adapter['commands'][0]
    assert command[-4]=='-c' and command[-2]=='-o'
    flags=[flag for flag in command[1:-4] if flag!='-DMODULE']+['-Wno-sign-compare','-Wno-pointer-sign',
                           '-DKBUILD_BASENAME="regulator_core"','-I'+str(common/'drivers/regulator')]
    patch=ROOT/'device/huawei/lya/ack/ufs/0004-regulator-exclusive-status-error.patch'
    source=common/'drivers/regulator/core.c'
    OUT.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='lya-exclusive-compile-') as tmp:
        dest=Path(tmp)/'drivers/regulator/core.c';dest.parent.mkdir(parents=True)
        dest.write_bytes(source.read_bytes())
        subprocess.run(['git','apply',str(patch)],cwd=tmp,check=True)
        patched=OUT/'core.patched.c';patched.write_bytes(dest.read_bytes())
    outputs={};commands={}
    for label,path in [('baseline',source),('patched',patched)]:
        obj=OUT/(label+'.arm64.o')
        argv=[command[0],*flags,'-c',str(path),'-o',str(obj)]
        result=subprocess.run(argv,capture_output=True,text=True)
        (OUT/(label+'.log')).write_text(result.stdout+result.stderr)
        if result.returncode:
            raise RuntimeError(result.stdout+result.stderr)
        outputs[str(obj.relative_to(ROOT))]=sha(obj);commands[label]=argv
    inputs=[source,patched,patch,Path(__file__),adapter_path]
    report={'status':'full_regulator_core_arm64_objects_compiled',
            'ack_commit':pin,'inputs':{str(p.relative_to(ROOT)):sha(p) for p in inputs},
            'outputs':outputs,'commands':commands,'compiler':adapter['compiler'],
            'header_archive':adapter['header_archive'],'config':adapter['config'],
            'hardware_tested':False,
            'limits':['Direct object builds with real generated GKI headers, not the device profile.',
                      'Real regulator-core runtime accounting and PMIC behavior remain untested.']}
    (ROOT/'reports/kernel-ack-regulator-exclusive-compile.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_REGULATOR_EXCLUSIVE_CORE_OBJECTS_COMPILED')


if __name__=='__main__':
    main()
