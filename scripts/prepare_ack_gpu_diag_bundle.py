#!/usr/bin/env python3
"""Prepare a frozen Bionic/Mesa GPU diagnostic bundle; never stage on phone."""
from pathlib import Path
import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from check_image import Ext4

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT/'work/ack-mesa-host'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--joint',action='store_true',help='Bundle the two-frame GPU/KMS diagnostic')
    group.add_argument('--recycle',action='store_true',help='Bundle the two-buffer recycle diagnostic')
    args=parser.parse_args()
    version='v3' if args.recycle else ('v2' if args.joint else 'v1')
    dest=WORK/('gpu-diag-bundle-'+version)
    binary_name='gpu-scanout-test' if args.joint or args.recycle else 'gpu-dmabuf-test'
    assert not dest.exists(), f'inspect existing bundle before replacing {dest}'
    test_report=('ack-gpu-scanout-recycle-test-build.json' if args.recycle else
                 ('ack-gpu-scanout-test-build.json' if args.joint else 'ack-gpu-dmabuf-test-build.json'))
    test = json.loads((ROOT/'reports'/test_report).read_text())
    mesa = json.loads((ROOT/'reports/ack-mesa-panfrost-host.json').read_text())
    image = json.loads((ROOT/'reports/ack-mali-system-image.json').read_text())['image']
    binary = ROOT/test['binary']['path']
    system = ROOT/image['path']
    assert sha(binary) == test['binary']['sha256']
    assert sha(system) == image['sha256']
    deps = {}
    for check in mesa['elf_checks']:
        if '/candidate/lib64/' not in check['path']:
            continue
        assert check['status'] == 0
        for name, info in check['dependencies'].items():
            assert '/' not in name and name.endswith('.so')
            assert name not in deps or deps[name]['sha256'] == info['sha256'], name
            deps[name] = info
    assert {'libc.so','libdl.so','libm.so','libgallium_dri.so','libdrm.so'} <= deps.keys()
    expected = json.loads((ROOT/'work/ack-mali-images-v1/system-file-hashes.json').read_text())
    with tempfile.TemporaryDirectory(prefix='gpu-diag-',dir=WORK) as tmp:
        bundle=Path(tmp)/'bundle';(bundle/'bin').mkdir(parents=True);(bundle/'lib64').mkdir()
        shutil.copyfile(binary,bundle/'bin'/binary_name)
        (bundle/'bin'/binary_name).chmod(0o755)
        for name, info in deps.items():
            src=ROOT/info['path'];assert src.is_file() and sha(src)==info['sha256'],name
            shutil.copyfile(src,bundle/'lib64'/name)
        for name in ('libEGL_mesa.so','libGLESv2_mesa.so'):
            src=WORK/'candidate/lib64/egl'/name
            assert sha(src)==mesa['artifacts'][str(src.relative_to(ROOT))]['sha256']
            shutil.copyfile(src,bundle/'lib64'/name)
        loader=bundle/'bin/linker64'
        Ext4(system,Path(tmp)).dump('/system/bin/bootstrap/linker64',loader)
        assert sha(loader)==expected['system/bin/bootstrap/linker64']['sha256']
        loader.chmod(0o755)
        qemu=shutil.which('qemu-aarch64')
        check='not_available'
        if qemu:
            cmd=[qemu,'-E','LD_LIBRARY_PATH='+str(bundle/'lib64'),str(loader),str(bundle/'bin'/binary_name)]
            p=subprocess.run(cmd,text=True,capture_output=True,timeout=30)
            assert p.returncode==64 and 'usage:' in p.stderr,(p.returncode,p.stderr)
            check='frozen_bundle_linker_usage_exit_64'
        files={str(p.relative_to(bundle)):{'sha256':sha(p),'bytes':p.stat().st_size}
               for p in sorted(bundle.rglob('*')) if p.is_file()}
        (bundle/'manifest.json').write_text(json.dumps({'files':files},indent=2)+'\n')
        bundle.rename(dest)
    report={'status':'gpu_diagnostic_bundle_prepared_not_staged_or_device_tested',
            'path':str(dest.relative_to(ROOT)),'manifest_sha256':sha(dest/'manifest.json'),
            'files':len(files),'bytes':sum(v['bytes'] for v in files.values()),
            'source_system_sha256':image['sha256'],'qemu':check,
            'limits':['No GPU work or direct scanout has been run on the phone.',
                      'Native diagnostic execution, permissions and temporary filesystem setup are not yet integrated.',
                      'Usage-path QEMU run does not prove EGL initialization or Android linker namespaces on hardware.']}
    (ROOT/'reports'/('ack-gpu-diag-bundle-'+version+'.json')).write_text(json.dumps(report,indent=2)+'\n')
    print('Prepared GPU diagnostic bundle:',report['files'],'files',report['bytes'],'bytes')


if __name__ == '__main__':
    main()
