#!/usr/bin/env python3
"""Build an Android ADB AF_KEY probe; diagnostic adbd's filter rejects AF_KEY."""
import hashlib
import json
from pathlib import Path
import subprocess
from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def main():
    out = ROOT / 'work/ack-net-key-probe'
    out.mkdir(exist_ok=True)
    source = ROOT / 'scripts/tests/ack-net-key-probe.S'
    compiler = ROOT / 'work/android/prebuilts/clang/host/linux-x86/clang-r584948b/bin/clang'
    binary = out / 'net-key-probe'
    command = [str(compiler), '--target=aarch64-linux-android', '-nostdlib',
               '-static', '-fuse-ld=lld', '-Wl,-e,_start,--build-id=none',
               str(source), '-o', str(binary)]
    p = subprocess.run(command, capture_output=True, text=True)
    (out / 'build.log').write_text(p.stdout + p.stderr)
    assert p.returncode == 0, p.stderr
    with binary.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf.elfclass == 64 and elf['e_machine'] == 'EM_AARCH64'
        assert not any(s['p_type'] == 'PT_INTERP' for s in elf.iter_segments())
    report = {'status': 'af_key_open_close_probe_built_not_device_tested',
              'binary': {'path': str(binary.relative_to(ROOT)), 'sha256': sha(binary)},
              'operation': 'UID0/argc1 gate, socket(AF_KEY, SOCK_RAW|SOCK_CLOEXEC, PF_KEY_V2), close',
              'key_messages_sent': False,
              'runtime_requirement': 'Android ADB after PID1 handoff; native diagnostic adbd deliberately permits only AF_UNIX sockets',
              'success_stdout': 'AF_KEY_RCU_SOCKET_CLOSE_OK\n',
              'failure_exit': 'kernel errno (e.g. 97 for EAFNOSUPPORT); 125 for rejected invocation',
              'inputs': {str(p.relative_to(ROOT)): sha(p) for p in (Path(__file__), source, compiler)}}
    (ROOT / 'reports/kernel-ack-net-key-probe-build.json').write_text(json.dumps(report, indent=2) + '\n')
    print('ACK_NET_KEY_PROBE_BUILT', report['binary'])


if __name__ == '__main__':
    main()
