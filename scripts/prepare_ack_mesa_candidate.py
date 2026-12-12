#!/usr/bin/env python3
"""Stage Mesa EGL/GLES build outputs; do not install them on a device."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / 'work/ack-mesa-host'
OUT = WORK / 'candidate'
REPORT = ROOT / 'reports/ack-mesa-panfrost-host.json'
MESA_REV = '875160ed32cc5bc32777fa04870a0a57ed38c987'
ARTIFACTS = {
    'src/egl/libEGL.so': ('egl/libEGL_mesa.so', 'libEGL_mesa.so'),
    'src/mesa/glapi/es1api/libGLESv1_CM.so': ('egl/libGLESv1_CM_mesa.so', 'libGLESv1_CM_mesa.so'),
    'src/mesa/glapi/es2api/libGLESv2.so': ('egl/libGLESv2_mesa.so', 'libGLESv2_mesa.so'),
    'src/gallium/targets/dri/libgallium_dri.so': ('libgallium_dri.so', 'libgallium_dri.so'),
}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def info(path):
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        dynamic = elf.get_section_by_name('.dynamic')
        tags = list(dynamic.iter_tags())
        needed = [t.needed for t in tags if t.entry.d_tag == 'DT_NEEDED']
        names = [t.soname for t in tags if t.entry.d_tag == 'DT_SONAME']
        assert not any(t.entry.d_tag in ('DT_RPATH', 'DT_RUNPATH') for t in tags), path
        assert all('/' not in value for value in needed), path
        return {'bits': elf.elfclass, 'machine': elf['e_machine'],
                'needed': needed, 'soname': names[0], 'sha256': sha(path)}


def main():
    mesa = ROOT / 'work/android/external/mesa3d'
    assert subprocess.check_output(['git', '-C', str(mesa), 'rev-parse', 'HEAD'], text=True).strip() == MESA_REV
    assert not OUT.exists(), f'inspect existing candidate before replacing {OUT}'
    manifest = {}
    for bits, build, libdir, machine in [
            (64, 'build-android-arm64-v2', 'lib64', 'EM_AARCH64'),
            (32, 'build-android-arm32', 'lib', 'EM_ARM')]:
        for source, (dest, soname) in ARTIFACTS.items():
            src = WORK / build / source
            dst = OUT / libdir / dest
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            subprocess.run(['patchelf', '--remove-rpath', '--set-soname', soname, str(dst)], check=True)
            meta = info(dst)
            assert meta['bits'] == bits and meta['machine'] == machine and meta['soname'] == soname
            if dest.endswith('libgallium_dri.so'):
                assert 'libdrm.so' in meta['needed']
            else:
                assert 'libgallium_dri.so' in meta['needed']
            meta['source_sha256'] = sha(src)
            manifest[str(dst.relative_to(ROOT))] = meta
    provenance = {
        'mesa_commit': MESA_REV,
        'libdrm_commit': subprocess.check_output(['git', '-C', str(ROOT/'work/android/external/libdrm'),
                                                   'rev-parse', 'HEAD'], text=True).strip(),
        'llvm_compat_patch_sha256': sha(ROOT/'patches/mesa-android/0001-llvm23-triple-lookup.patch'),
        'host_translator_package_sha256': sha(WORK/'packages/spirv-llvm-translator.pkg.tar.zst'),
        'host_libclc_package_sha256': sha(WORK/'packages/libclc.pkg.tar.zst'),
    }
    assert provenance['host_translator_package_sha256'] == 'a3e838d4a916dbd19432409dd6c3887ca7e6683178d0f7837fbceb3d7890f797'
    assert provenance['host_libclc_package_sha256'] == 'edb172c5f5d1b556da8883991b05e543fd146ae50932c72f9f27454906f292fb'
    REPORT.write_text(json.dumps({
        'status': 'mesa_panfrost_cross_built_staged_not_device_tested',
        'provenance': provenance,
        'host_link_stubs_installed': False,
        'android_namespace_and_symbols_verified': False,
        'hardware_tested': False,
        'mapper_compatibility_verified': False,
        'artifacts': manifest,
    }, indent=2) + '\n')
    print('Staged', len(manifest), 'Mesa libraries; device integration is not verified')


if __name__ == '__main__':
    main()
