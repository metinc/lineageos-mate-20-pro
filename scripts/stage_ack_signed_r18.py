#!/usr/bin/env python3
"""Build the two-ABI R18 EGL payload from the verified LYA benchmark inputs."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory

from ack_signed_gpu import (ADAPTER, RENDERER, R18_BUFFER_IMPORTS, R18_RUNTIME,
                            PRIVATE_DEPS, PAYLOAD, SECURE_LIB, r18_hashes)
from build_ack_kbase_egl_probe import ANDROID, GAPPS, GAPPS_BUILD, SYSROOT, WORK, build_adapter, cxx_flags
from prepare_ack_kbase_android import sources
from ack_kbase_probe import sha
from stage_ack_trustedcore_prebuilts import stage, write


PINNED_RUNTIME = {
    'lib/libion.so': 'caae054fe4e8d069043eb4434ca36e6d3782eedb1a85b41c4ee6bace6700841c',
    'lib/libutilscallstack.so': '72d60d978df5cfde029e6b8850dc97cfa12eed303e05148c44ee18ca058818e1',
    'lib/libunwindstack.so': 'dba167df7fa047d4c1212e927333bef29672e63292fcdf9bf5785e1df78be1b2',
    'lib/liblzma.so': '5393ac692926030eee99f62964ea896fbf60ea9ce01f8bf7a2477e6805acdce1',
    'lib64/libion.so': '5199d73c35905e691a852c6d1dc44701315b6f15574496cf87c80b18a1eedb9a',
    'lib64/libutilscallstack.so': '4bdb2402e8b0f37511bd1e6695f8c05e5742ed6052ecb93b66184abe07c0d5f4',
    'lib64/libunwindstack.so': '50548a513905d546879cbe7a07d9697632cabda9c603de1775b33f3a0512a5bd',
    'lib64/liblzma.so': '7503397934eca61c81f7886fe60c3be48f707e055e46c92f1592357078462b91',
}


def build(output, *, android=ANDROID, android_out=None):
    system = GAPPS / 'system'
    sysroot = SYSROOT
    aidl_out = GAPPS_BUILD
    arm32_crt = [WORK / 'ack-mesa-host/crt32']
    if android_out is not None:
        system = android_out / 'target/product/lya/system'
        sysroot = android_out / 'soong/ndk/sysroot'
        aidl_out = android_out
        bionic = android_out / 'soong/.intermediates/bionic/libc'
        arm32_crt = [bionic / name / 'android_arm_armv8-a' for name in ('crtbegin_so', 'crtend_so')]
    libraries = sources(system)
    inputs = {name: sha(path) for name, path in libraries.items()}
    if any(inputs[name] != expected for name, expected in PINNED_RUNTIME.items()):
        raise ValueError('The retained Android libraries differ from the working R18 reference')
    output.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix='r18-stage-', dir=output.parent) as temp:
        staged = Path(temp) / 'payload'
        for abi, target, crt in (
                ('lib', 'armv7a-linux-androideabi31', arm32_crt),
                ('lib64', 'aarch64-linux-android35', [sysroot / 'usr/lib/aarch64-linux-android/31'])):
            egl = staged / abi / 'egl'
            egl.mkdir(parents=True)
            front, driver = egl / ADAPTER, egl / RENDERER
            flags = cxx_flags(target, android=android, sysroot=sysroot, android_out=aidl_out)
            build_adapter(front, driver, libraries[f'{abi}/libGLES_mali.so'],
                          [*flags, *(f'-B{path}/' for path in crt), f'-L{system / abi}'])
            # TrustedCore also has a libc_secshared.so. Give the EGL copy its
            # own SONAME so it binds to the matching EMUI 12 implementation.
            secure = egl / SECURE_LIB
            shutil.copyfile(libraries[f'{abi}/libc_secshared.so'], secure)
            subprocess.run(['patchelf', '--set-soname', SECURE_LIB, secure], check=True)
            subprocess.run(['patchelf', '--replace-needed', 'libc_secshared.so', SECURE_LIB, driver],
                           check=True)
            for name in PRIVATE_DEPS:
                shutil.copyfile(libraries[f'{abi}/{name}'], egl / name)
        report = {'inputs': inputs, 'files': {name: sha(staged / name) for name in sorted(PAYLOAD)}}
        (staged / 'manifest.json').write_text(json.dumps(report, indent=2) + '\n')
        staged.rename(output)
    print(f'Staged {len(PAYLOAD)} R18 EGL payload files in {output}')


def stage_product(runtime=R18_RUNTIME, android=ANDROID):
    expected = r18_hashes(runtime)
    files = sorted(Path(name).name for name in expected if name.startswith('lib/'))
    module_names = {name: 'lya_r18_' + name.removesuffix('.so') for name in files}
    destination = android / 'vendor/huawei/lya_r18_generated'
    destination.mkdir(parents=True, exist_ok=True)
    modules = ['soong_namespace {}\n']
    for name in files:
        dependencies = []
        for abi in ('lib', 'lib64'):
            path = runtime / abi / 'egl' / name
            elf = subprocess.check_output(['readelf', '-d', path], text=True)
            if re.findall(r'\(SONAME\).*\[(.*?)\]', elf) != [name]:
                raise ValueError(f'Unexpected R18 library SONAME: {path}')
            dependencies.append(re.findall(r'\(NEEDED\).*\[(.*?)\]', elf))
        if dependencies[0] != dependencies[1]:
            raise ValueError(f'R18 ABIs disagree on the dependencies of {name}')
        libraries = ', '.join(json.dumps(module_names.get(lib, lib.removesuffix('.so')))
                              for lib in dependencies[0])
        undefined = ''
        if name == RENDERER:
            for abi in ('lib', 'lib64'):
                symbols = subprocess.check_output(['readelf', '--dyn-syms', '--wide',
                                                   runtime / abi / 'egl' / name], text=True)
                if set(re.findall(r'\bUND\s+(\w+)@LIBNATIVEWINDOW\s', symbols)) != R18_BUFFER_IMPORTS:
                    raise ValueError(f'Unexpected R18 {abi} native window imports')
            # Soong uses an unversioned LLNDK stub. The signer checks the
            # real versioned system implementation shipped in the target.
            undefined = '    allow_undefined_symbols: true,\n'
        # These device-only libraries are paired with the LYA 4 KiB kernel.
        modules.append(f'''cc_prebuilt_library_shared {{
    name: "{module_names[name]}",
    stem: "{name.removesuffix('.so')}",
    vendor: true,
    compile_multilib: "both",
    relative_install_path: "egl",
    strip: {{ none: true }},
    ignore_max_page_size: true,
{undefined}    stl: "none",
    system_shared_libs: [],
    shared_libs: [{libraries}],
    multilib: {{
        lib32: {{ srcs: ["lib/egl/{name}"] }},
        lib64: {{ srcs: ["lib64/egl/{name}"] }},
    }},
}}
''')
    with TemporaryDirectory(prefix='.lya-r18-', dir=destination.parent) as temp:
        scratch = Path(temp)
        for name, digest in expected.items():
            stage(runtime / name, destination / name, digest, scratch)
        write(destination / 'Android.bp', '\n'.join(modules), scratch)
    print(f'Staged the two-ABI R18 Soong namespace in {destination}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=R18_RUNTIME)
    parser.add_argument('--android-source', type=Path, default=ANDROID)
    parser.add_argument('--android-out', type=Path, help='Android build output from the LineageOS LYA bootstrap product')
    parser.add_argument('--stage-product', action='store_true', help='Stage the verified default payload for Soong')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(WORK) or (output.exists() and not args.stage_product):
        parser.error('Choose a new output directory under work/')
    os.umask(0o077)
    if not output.exists():
        build(output, android=args.android_source.resolve(),
              android_out=args.android_out.resolve() if args.android_out else None)
    if args.stage_product:
        stage_product(output, args.android_source.resolve())


if __name__ == '__main__':
    main()
