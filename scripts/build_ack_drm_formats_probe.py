#!/usr/bin/env python3
"""Build four guarded DRM scanout probes and exercise their real failure paths."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from elftools.elf.elffile import ELFFile

ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'work/kernel-ack-6.18'
OUT=BASE/'display-formats/probes'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    OUT.mkdir(exist_ok=True)
    source=ROOT/'device/huawei/lya/ack/display/lya-drm-demo.c'
    fixture=source.with_name('lya-drm-demo-test.c')
    text=source.read_text()
    anchor='\t\t\trow[x] = color;'
    assert text.count(anchor)==1
    text=text.replace(anchor,'''#if LYA_DRM_SWAP_RB
\t\t\tcolor = (color & 0xff00ff00U) | ((color & 0xff0000U) >> 16) |
\t\t\t\t((color & 0xffU) << 16);
#endif
#if LYA_DRM_ZERO_ALPHA
\t\t\tcolor &= 0x00ffffffU;
#endif
\t\t\trow[x] = color;''')
    anchor='.pixel_format = DRM_FORMAT_XRGB8888,'
    assert text.count(anchor)==1
    text=text.replace(anchor,'.pixel_format = LYA_DRM_FORMAT,')
    anchor='\tlog_value("DRM_DRIVER_MATCH", 1);'
    text=text.replace(anchor,anchor+'\n\tlog_value("DRM_PATTERN_FOURCC", LYA_DRM_FORMAT);')
    (OUT/'lya-drm-demo.c').write_text(text)
    host=fixture.read_text().replace('r->pixel_format == DRM_FORMAT_XRGB8888',
                                    'r->pixel_format == LYA_DRM_FORMAT')
    host=host.replace('row[200] == 0xffff0000 && row[700] == 0xff00ff00 && row[1200] == 0xff0000ff',
                      'row[200] == EXPECT_RED && row[700] == EXPECT_GREEN && row[1200] == EXPECT_BLUE')
    host=host.replace('row[presented * 240 + 10] == 0xffffffff',
                      'row[presented * 240 + 10] == EXPECT_WHITE')
    (OUT/'host-test.c').write_text(host)
    baseline=ROOT/'reports/kernel-ack-display-demo-build.json'
    spec=json.loads(baseline.read_text());index=ROOT/spec['header_index']['path']
    assert sha(index)==spec['header_index']['sha256']
    headers=BASE/'display-port/uapi/include'
    for name,digest in json.loads(index.read_text()).items():assert sha(headers/name)==digest,name
    compiler=BASE/'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    assert sha(compiler)==spec['compiler_sha256']
    variants={'xrgb':(0,0,[0xffff0000,0xff00ff00,0xff0000ff,0xffffffff]),
              'argb':(0,0,[0xffff0000,0xff00ff00,0xff0000ff,0xffffffff]),
              'xbgr':(1,0,[0xff0000ff,0xff00ff00,0xffff0000,0xffffffff]),
              'abgr':(1,1,[0x000000ff,0x0000ff00,0x00ff0000,0x00ffffff])}
    results={}
    for name,(swap,zero,colors) in variants.items():
        flags=[f'-DLYA_DRM_FORMAT=DRM_FORMAT_{name.upper()}8888',
               f'-DLYA_DRM_SWAP_RB={swap}',f'-DLYA_DRM_ZERO_ALPHA={zero}']
        binary=OUT/('lya-drm-'+name)
        command=[str(compiler),'--target=aarch64-linux-gnu','-std=gnu11','-O2',
                 '-Wall','-Wextra','-Werror','-ffreestanding','-fno-builtin',
                 '-fno-stack-protector','-nostdlib','-static','-fuse-ld=lld',
                 '-Wl,--build-id=none,-e,_start,-z,noexecstack,-z,max-page-size=4096',
                 '-I'+str(headers),*flags,str(OUT/'lya-drm-demo.c'),'-o',str(binary)]
        subprocess.run(command,check=True)
        with binary.open('rb') as stream:
            elf=ELFFile(stream)
            assert elf['e_machine']=='EM_AARCH64' and elf.elfclass==64
            assert not any(p['p_type']=='PT_INTERP' for p in elf.iter_segments())
            assert not any(s['sh_type'] in ['SHT_DYNAMIC','SHT_RELA','SHT_REL'] for s in elf.iter_sections())
            assert not any(p['p_type']=='PT_GNU_STACK' and p['p_flags']&1 for p in elf.iter_segments())
        executable=OUT/('host-'+name)
        subprocess.run(['cc','-std=gnu11','-O1','-Wall','-Wextra','-Werror','-fno-builtin',
                        '-ffreestanding','-fsanitize=address,undefined','-fno-pie','-no-pie',
                        '-I'+str(headers),*flags,
                        *[f'-DEXPECT_{label}={value}U' for label,value in zip(
                            ['RED','GREEN','BLUE','WHITE'],colors)],
                        str(OUT/'host-test.c'),'-o',str(executable)],check=True)
        p=subprocess.run([str(executable)],capture_output=True,text=True,
                         env={**os.environ,'ASAN_OPTIONS':'detect_leaks=0'})
        (OUT/(name+'-host.log')).write_text(p.stdout+p.stderr)
        assert p.returncode==0 and 'DRM_DEMO_HOST_TEST_PASS' in p.stdout,(name,p.stderr)
        results[name]={'path':str(binary.relative_to(ROOT)),'sha256':sha(binary),
                       'bytes':binary.stat().st_size,'compile_command':command,
                       'host_cases':int(p.stdout.split()[1]),'host_result':p.stdout.strip(),
                       'source_alpha_zero':bool(zero)}
        print(name,p.stdout.strip(),flush=True)
    inputs=[Path(__file__),source,fixture,baseline,index]
    report=dict(status='four_arm64_drm_formats_probes_built_host_tested',variants=results,
                generated_source_sha256=sha(OUT/'lya-drm-demo.c'),
                generated_fixture_sha256=sha(OUT/'host-test.c'),
                hardware_tested=False,inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                limits=['Mock syscalls verify probe pixels, guard and all failure positions; no actual DRM device opened.',
                        'Each ARM64 binary requires --show and exact lya-boot-display driver.',
                        'Actual kernel format conversion and panel scanout require hardware verification.'])
    (ROOT/'reports/kernel-ack-drm-formats-probes-build.json').write_text(json.dumps(report,indent=2)+'\n')


if __name__=='__main__':main()
