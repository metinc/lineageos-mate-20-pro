#!/usr/bin/env python3
"""Compile the isolated RMI patch using the retained ACK build flags/headers.

This produces one ARM64 object only, without changing the frozen kernel source,
configuration, image, or prepared trial. It is not a kernel link/device test.
"""
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess

from ack_rmi_hwlock import prepare

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / 'work/kernel-ack-6.18'
WORK = ROOT / 'work/touch-battery-port/rmi-hwlock'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    pin = json.loads((ROOT / 'config/kernel-ack.json').read_text())['commit']
    original = subprocess.check_output(['git', '-C', str(BASE / 'common'), 'show',
                                        pin + ':drivers/input/rmi4/rmi_i2c.c'])
    WORK.mkdir(parents=True, exist_ok=True)
    patched = WORK / 'rmi_i2c.c'
    patched.write_bytes(prepare(original))
    paths = list((BASE / 'out/bazel/output_user_root').glob(
        '*/sandbox/sandbox_stash/KernelBuild/*/execroot/_main/out/android17-6.18/'
        'keymint-kernel/drivers/ufs/host/.lya-ufs-platform.o.cmd'))
    if len(paths) != 1:
        raise RuntimeError('Expected one retained kernel build; inspect before selecting: ' + str(paths))
    cmdfile = paths[0]
    output = cmdfile.parents[3]
    source = BASE / 'keymint-kernel'
    old = re.search(r'-I([^ ]+/keymint-kernel)/arch/arm64/include', cmdfile.read_text()).group(1)
    args = shlex.split(cmdfile.read_text().splitlines()[0].split(':= ', 1)[1])
    args = [part.replace(old, str(source)) for part in args if not part.startswith('-Wp,-MMD,')]
    defines = {
        '-DKBUILD_MODFILE=': '-DKBUILD_MODFILE="drivers/input/rmi4/rmi_i2c"',
        '-DKBUILD_BASENAME=': '-DKBUILD_BASENAME="rmi_i2c"',
        '-DKBUILD_MODNAME=': '-DKBUILD_MODNAME="rmi_i2c"',
        '-D__KBUILD_MODNAME=': '-D__KBUILD_MODNAME=kmod_rmi_i2c',
    }
    args = [next((value for prefix, value in defines.items() if part.startswith(prefix)), part)
            for part in args]
    args[0] = str(BASE / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang')
    obj = WORK / 'rmi_i2c.o'
    args[args.index('-o') + 1] = str(obj)
    args[-1] = str(patched)
    # RMI is not enabled in the frozen V32 config; enable its header declarations
    # for this translation unit only, retaining the actual ARM64 ABI/hardening.
    args.extend(['-I' + str(source / 'drivers/input/rmi4'),
                 '-DCONFIG_RMI4_CORE=1', '-DCONFIG_RMI4_I2C=1'])
    result = subprocess.run(args, cwd=output, text=True, capture_output=True)
    (WORK / 'kernel-compile.log').write_text(result.stdout + result.stderr)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    report = {
        'status': 'patched_rmi_transport_compiled_against_actual_ack_generated_headers',
        'ack_commit': pin, 'kernel_link_tested': False, 'hardware_tested': False,
        'command': args, 'cwd': str(output), 'source_sha256': sha(patched),
        'object_sha256': sha(obj), 'config_sha256': sha(output / '.config'),
        'source_command_path': str(cmdfile.relative_to(ROOT)),
        'source_command_sha256': sha(cmdfile),
        'inputs': {str(path.relative_to(ROOT)): sha(path) for path in
                   (Path(__file__).resolve(), ROOT / 'scripts/ack_rmi_hwlock.py')},
    }
    (ROOT / 'reports/kernel-ack-rmi-hwlock-compile.json').write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_RMI_HWLOCK_ARM64_OBJECT_COMPILED: full kernel link and hardware test pending')


if __name__ == '__main__':
    main()
