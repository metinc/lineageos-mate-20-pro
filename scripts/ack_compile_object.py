"""Compile one diagnostic object with retained flags matching a pinned image.

Bazel moves and recycles sandbox_stash directories after subsequent builds.
Select by the complete config hash instead of reusing an old numbered path.
This does not modify kernel sources or link an image.
"""
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compile_object(source, output, kernel_directory, configuration=None, include_overrides=()):
    if configuration is None:
        prep = json.loads((ROOT / 'reports/kernel-ack-keymint-test-preparation.json').read_text())
        configuration = ROOT / prep['artifacts']['kernel.config']['path']
        assert sha(configuration) == prep['artifacts']['kernel.config']['sha256']
    expected = sha(configuration)
    matches = []
    # Unified development now uses retained Kbuild outputs rather than Bazel.
    unified = ROOT / 'work/lya-wifi-private-build'
    command = unified / 'drivers/ufs/host/.lya-ufs-platform.o.cmd'
    if command.is_file() and sha(unified / '.config') == expected:
        matches.append((command, unified))
    for command in (BASE / 'out/bazel/output_user_root').glob(
            '*/sandbox/sandbox_stash/KernelBuild/*/execroot/_main/out/android17-6.18/'
            'keymint-kernel/drivers/ufs/host/.lya-ufs-platform.o.cmd'):
        build = command.parents[3]
        if sha(build / '.config') == expected:
            matches.append((command, build))
    if len(matches) != 1:
        raise RuntimeError('Expected one retained build matching config ' + expected + ': ' + str(matches))
    cmdfile, build = matches[0]
    text = cmdfile.read_text()
    old = re.search(r'-I([^ ]+/keymint-kernel)/arch/arm64/include', text).group(1)
    kernel = BASE / 'keymint-kernel'
    args = shlex.split(text.splitlines()[0].split(':= ', 1)[1])
    args = [arg.replace(old, str(kernel)) for arg in args if not arg.startswith('-Wp,-MMD,')]
    name = source.stem.replace('-', '_')
    defines = {
        '-DKBUILD_MODFILE=': f'-DKBUILD_MODFILE="{kernel_directory}/{source.stem}"',
        '-DKBUILD_BASENAME=': f'-DKBUILD_BASENAME="{name}"',
        '-DKBUILD_MODNAME=': f'-DKBUILD_MODNAME="{name}"',
        '-D__KBUILD_MODNAME=': f'-D__KBUILD_MODNAME=kmod_{name}',
    }
    args = [next((v for k, v in defines.items() if arg.startswith(k)), arg) for arg in args]
    args[0] = str(BASE / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang')
    # New exported headers can be checked without mutating the live checkout.
    args[1:1] = ['-I' + str(Path(path).resolve()) for path in include_overrides]
    args[args.index('-o') + 1] = str(output)
    args[-1] = str(source)
    args.append('-I' + str(kernel / kernel_directory))
    proc = subprocess.run(args, cwd=build, text=True, capture_output=True)
    output.with_suffix('.compile.log').write_text(proc.stdout + proc.stderr)
    if proc.returncode:
        raise RuntimeError(proc.stdout + proc.stderr)
    return {'command': args, 'cwd': str(build), 'configuration_sha256': expected,
            'command_source_sha256': sha(cmdfile), 'source_sha256': sha(source),
            'object_sha256': sha(output)}
