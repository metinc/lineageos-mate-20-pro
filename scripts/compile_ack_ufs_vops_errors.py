#!/usr/bin/env python3
"""Compile complete ACK UFS core objects with the draft vops error correction."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
OUT = BASE / 'ufs-port/vops-error-test/full-core'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    common = BASE / 'common'
    pin = json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
    assert subprocess.check_output(['git', '-C', str(common), 'rev-parse', 'HEAD'], text=True).strip() == pin
    assert not subprocess.check_output(['git', '-C', str(common), 'status', '--porcelain'])
    adapter = json.loads((ROOT / 'reports/kernel-ack-ufs-adapter-compile.json').read_text())
    for key in ['header_archive', 'compiler', 'config']:
        assert sha(ROOT / adapter[key]['path']) == adapter[key]['sha256']
    assert adapter['ack_commit'] == pin
    # Reuse the reviewed ARM64/generated-GKI-header flags, never the old input/output.
    command = adapter['commands'][0]
    assert command[-4] == '-c' and command[-2] == '-o'
    flags = command[1:-4]
    for flag in ['-Wno-pointer-sign', '-Wno-sign-compare']:
        assert flag in (common / 'scripts/Makefile.extrawarn').read_text()
    flags += ['-Wno-pointer-sign', '-Wno-sign-compare', '-DKBUILD_BASENAME="ufshcd"',
              '-I' + str(common / 'drivers/ufs/core')]
    paths = ['drivers/ufs/core/ufshcd.c', 'include/ufs/ufshcd.h']
    patches = [ROOT / 'device/huawei/lya/ack/ufs' / name for name in
               ['0001-pre-link-error-opt-in.patch', '0003-hce-power-error-opt-in.patch']]
    outputs = {}
    commands = {}
    for name in ['baseline', 'patched']:
        directory = OUT / name
        for path in paths:
            dest = directory / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(common / path, dest)
        if name == 'patched':
            # Apply outside the parent Git worktree: git-format patches can
            # otherwise be silently skipped from an ignored subdirectory.
            with tempfile.TemporaryDirectory(prefix='lya-ufs-core-') as tmp:
                staging = Path(tmp)
                for path in paths:
                    dest = staging / path
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(common / path, dest)
                for patch in patches:
                    subprocess.run(['git', 'apply', str(patch)], cwd=staging, check=True)
                for path in paths:
                    shutil.copyfile(staging / path, directory / path)
            assert 'UFSHCD_QUIRK_PRE_LINK_ERRORS_FATAL' in (directory / paths[1]).read_text()
            assert 'UFSHCD_QUIRK_VOPS_ERRORS_FATAL' in (directory / paths[1]).read_text()
            assert 'UFSHCD_QUIRK_VOPS_ERRORS_FATAL' in (directory / paths[0]).read_text()
        output = directory / 'ufshcd.arm64.o'
        argv = [command[0], '-I' + str(directory / 'include'), *flags,
                '-c', str(directory / paths[0]), '-o', str(output)]
        result = subprocess.run(argv, capture_output=True, text=True)
        (directory / 'compile.log').write_text(result.stdout + result.stderr)
        if result.returncode:
            raise RuntimeError(result.stdout + result.stderr)
        outputs[str(output.relative_to(ROOT))] = sha(output)
        commands[name] = argv
    inputs = [Path(__file__), *patches, common / 'scripts/Makefile.extrawarn',
              *(common / path for path in paths)]
    report = dict(status='complete_ufshcd_arm64_objects_compiled_not_linked', ack_commit=pin,
                  inputs={str(p.relative_to(ROOT)): sha(p) for p in inputs},
                  outputs=outputs, commands=commands,
                  compiler=adapter['compiler'], config=adapter['config'],
                  header_archive=adapter['header_archive'],
                  limits=['Complete source translation units with real ACK headers; direct compilation, not Kbuild or kernel link.',
                          'GKI baseline generated configuration; not the USB diagnostic configuration.',
                          'Draft patches are not applied to the ready flash image or selected by a running variant.'])
    (ROOT / 'reports/kernel-ack-ufs-vops-error-compile.json').write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_UFS_VOPS_COMPLETE_CORE_OBJECTS_COMPILED baseline patched')


if __name__ == '__main__':
    main()
