#!/usr/bin/env python3
"""Verify the isolated UFS kernel build; never create a flash package."""
import gzip
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from collect_lya_usb_reference import fdt_nodes

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
OUT=BASE/'bazel-bin/devices/huawei/lya/ufs/lya_ufs_compile'


def identity(p):
    return {'path':str(p.relative_to(ROOT)),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size}


def main():
    raw=(OUT/'Image').read_bytes()
    if gzip.decompress((OUT/'Image.gz').read_bytes())!=raw or raw[56:60]!=b'ARM\x64':
        raise RuntimeError('Image content/header mismatch')
    begin=raw.index(b'IKCFG_ST')+8
    config=gzip.decompress(raw[begin:raw.index(b'IKCFG_ED',begin)])
    lines=set(config.decode().splitlines())
    required=['CONFIG_SCSI=y','CONFIG_BLK_DEV_SD=y','CONFIG_SCSI_UFSHCD=y',
              'CONFIG_SCSI_UFSHCD_PLATFORM=y','CONFIG_HUAWEI_LYA_UFS_PREP=y',
              '# CONFIG_SCSI_UFS_HISI is not set', '# CONFIG_ARM64_CNP is not set',
              '# CONFIG_ARM64_USE_LSE_ATOMICS is not set']
    for setting in required:
        if setting not in lines:
            raise RuntimeError('Missing compiled setting: '+setting)
    symbols={p[2]:int(p[0],16) for line in (OUT/'System.map').read_text().splitlines()
             if len(p:=line.split())==3}
    pos=symbols['__dtb_start']-symbols['_text']
    magic,size=struct.unpack_from('>II',raw,pos)
    if magic!=0xd00dfeed:
        raise RuntimeError('No embedded DT')
    dt=raw[pos:pos+size];nodes=fdt_nodes(dt)
    if any(b'ufs' in props.get('compatible',b'').lower() for props in nodes.values()):
        raise RuntimeError('Compile-only target must not instantiate UFS')
    known=ROOT/'artifacts/kernel-ack-usb-rebind-test-756988ac66fb-7f5d9e5dee76'
    # Compare DT bytes with the reviewed USB profile through its original Image.
    knownraw=(known/'Image').read_bytes()
    if dt != (known/'embedded.dtb').read_bytes() or dt not in knownraw:
        raise RuntimeError('DT is not the reviewed USB profile DT')
    log=BASE/'ufs-port/kernel-build.log'
    if 'Build completed successfully' not in log.read_text():
        raise RuntimeError('No successful build completion')
    if subprocess.check_output(['git','-C',str(BASE/'common'),'status','--porcelain']):
        raise RuntimeError('Pristine ACK baseline changed')
    manifest=json.loads((BASE/'ufs-port/kernel-inputs.json').read_text())
    for name,digest in manifest['parent_inputs'].items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Parent build input changed: '+name)
    for name,digest in manifest['prepared_files'].items():
        if hashlib.sha256((BASE/'ufs-kernel'/name).read_bytes()).hexdigest()!=digest:
            raise RuntimeError('Prepared source changed: '+name)
    config_path=BASE/'bazel-bin/devices/huawei/lya/ufs/lya_ufs_compile_config/out_dir/.config'
    if config_path.read_bytes()!=config:
        raise RuntimeError('Embedded and build configuration differ')
    warnings=[line for line in log.read_text().splitlines() if 'WARNING:' in line]
    report={'status':'full_kernel_compile_link_passed_ufs_not_instantiated',
            'target':'//devices/huawei/lya/ufs:lya_ufs_compile',
            'required_config':required,'dt_unchanged_from_reviewed_usb_profile':True,
            'dt_sha256':hashlib.sha256(dt).hexdigest(),'ufs_dt_nodes':0,
            'source_manifest':identity(BASE/'ufs-port/kernel-inputs.json'),
            'build_log':identity(log),'build_warnings':warnings,
            'embedded_config_matches_build_config':True,
            'artifacts':{name:identity(OUT/name) for name in ['Image','Image.gz','System.map','vmlinux']},
            'hardware_tested':False,'flash_package_created':False,
            'limits':['Compile/link integration only; no UFS platform variant or DT node.',
                      'Unreferenced helper routines may be removed by LTO.',
                      'No MMU-layout emulation, storage or Android runtime test for this image.']}
    (ROOT/'reports/kernel-ack-ufs-kernel-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_UFS_KERNEL_BUILD_VERIFIED')


if __name__=='__main__':
    main()
