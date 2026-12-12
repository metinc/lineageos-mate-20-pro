#!/usr/bin/env python3
"""Build/sign only the one-shot CLAT checksum test module against a completed kernel.

No configuration, kernel image build, installation, phone access or signing
policy changes. Kbuild uses the existing output and exact Huawei toolchain /
RANDSTRUCT parameters. Every generated module file stays in the separate run.
"""
from __future__ import annotations

import argparse
import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
NAME = 'lya_clat_checksum_test'
MAGIC = b'~Module signature appended~\n'


def sha(path: Path) -> str:
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def output(argv: list[str]) -> str:
    return subprocess.check_output(argv, text=True, stderr=subprocess.PIPE)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def plugin_flags(path: Path) -> list[str]:
    command = path.read_text().splitlines()[0]
    return sorted(re.findall(r'-fplugin(?:-arg-[^=\s]+)?=[^\s;]+|'
                             r'-fplugin-arg-[^\s;]+|'
                             r'-D(?:RANDSTRUCT|STRUCTLEAK)_PLUGIN', command))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-alias', type=Path, default=Path('/tmp/lyatext'))
    parser.add_argument('--build-dir', type=Path,
                        default=ROOT/'work/kernel-screen-log/out')
    parser.add_argument('--work-dir', type=Path,
                        default=ROOT/'work/kernel-clat-checksum-test')
    parser.add_argument('--report', type=Path,
                        default=ROOT/'reports/clat-checksum-module.json')
    args = parser.parse_args()
    args.work_dir = args.work_dir.resolve()
    args.report = args.report.resolve()
    build = args.build_dir.resolve()
    source = args.source_alias.resolve()
    require(source == (ROOT/'work/kernel-screen-log/kernel/source').resolve(),
            'Source alias does not identify the reviewed active source')
    require(build == (ROOT/'work/kernel-screen-log/out').resolve(),
            'Use the completed active kernel output')
    require(ROOT/'work' in args.work_dir.resolve().parents,
            'Own module outputs must remain inside project work/')
    args.work_dir.mkdir(parents=True, exist_ok=True)
    lock = (args.work_dir/'build.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    run = args.work_dir/'runs'/stamp
    module_dir = run/'module'
    module_dir.mkdir(parents=True)
    signed = run/(NAME+'.ko')
    report = {'status': 'started', 'run': str(run), 'phone_operations': 0,
              'module_load_tested': False, 'kernel_configuration_changed': False,
              'expected_cases': {'helpers': 82, 'program_4_9': 38, 'program_4_14': 76},
              'expected_program_counters': {'program_4_9': {'packets': 38, 'bytes': 8838, 'per_layout_packets': 19, 'per_layout_bytes': 4419}, 'program_4_14': {'packets': 76, 'bytes': 17676, 'per_layout_packets': 38, 'per_layout_bytes': 8838}},
              'mode_parameter': 'program_mode', 'module_name': NAME,
              'load_parameter': 'prog_fd',
              'program_parameters': ['raw_fd', 'ether_fd', 'test_ifindex=4242', 'allow_fragments=0/1'],
              'counter_parameters': ['observed_packets', 'observed_bytes', 'raw_packets', 'raw_bytes', 'ether_packets', 'ether_bytes'],
              'success_parameter': f'/sys/module/{NAME}/parameters/passed_tests',
              'source': str(source), 'build_dir': str(build), 'commands': []}

    def save() -> None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(report, indent=2)+'\n'
        (run/'report.json').write_text(payload)
        args.report.write_text(payload)

    try:
        config = (build/'.config').read_text()
        for item in ['CONFIG_MODULES=y', 'CONFIG_MODULE_UNLOAD=y',
                     'CONFIG_MODULE_SIG=y', 'CONFIG_MODULE_SIG_FORCE=y',
                     'CONFIG_MODULE_SIG_SHA512=y', 'CONFIG_MODVERSIONS=y',
                     'CONFIG_GCC_PLUGIN_RANDSTRUCT=y',
                     'CONFIG_GCC_PLUGIN_RANDSTRUCT_OPERATIONS=y',
                     'CONFIG_GCC_PLUGIN_STRUCTLEAK=y']:
            require(item in config.splitlines(), f'Required retained option absent: {item}')
        key_match = re.search(r'^CONFIG_MODULE_SIG_KEY="([^"]+)"$', config, re.M)
        require(key_match is not None, 'No existing module signing key configured')
        key = Path(key_match[1])
        certificate = ROOT/'artifacts/kernel-diag-20261108/module-signing.crt'
        require(key == ROOT/'work/kernel-experimental/keys/module-signing.pem',
                'Unexpected signing-key path')
        require(key.is_file(), 'Existing private module key is unavailable')
        require(b'PRIVATE KEY' not in certificate.read_bytes(), 'Certificate must be public')
        der = subprocess.check_output(['openssl', 'x509', '-in', str(certificate),
                                       '-outform', 'DER'])
        image = build/'arch/arm64/boot/Image'
        require(der in image.read_bytes(), 'Certificate absent from completed kernel image')
        report['certificate_sha256'] = hashlib.sha256(der).hexdigest()
        protected = [build/'.config', build/'Module.symvers', image,
                     build/'include/generated/autoconf.h',
                     build/'include/generated/utsrelease.h',
                     source/'randomize_layout_seed', source/'Makefile',
                     source/'include/linux/bpf.h', source/'include/linux/skbuff.h',
                     source/'include/linux/filter.h', source/'kernel/bpf/verifier.c',
                     source/'net/core/filter.c', build/'net/core/.filter.o.cmd']
        before = {str(p): sha(p) for p in protected}
        report['kernel_inputs_before'] = before
        exports = {}
        for line in (build/'Module.symvers').read_text().splitlines():
            crc, name, provider, *_ = line.split()
            exports[name] = (int(crc, 16), provider)
        for name in ['bpf_prog_get_type', 'bpf_prog_put', '__bpf_call_base', 'skb_clone',
                     'skb_copy_bits', 'skb_add_rx_frag', '__alloc_skb', 'kfree_skb']:
            require(name in exports, f'Required pre-existing export missing: {name}')
        shutil.copy2(ROOT/'tests/kernel'/f'{NAME}.c', module_dir/f'{NAME}.c')
        shutil.copy2(ROOT/'tests/kernel/Makefile.clat_checksum', module_dir/'Makefile')
        report['test_source_sha256'] = sha(module_dir/f'{NAME}.c')
        report['makefile_sha256'] = sha(module_dir/'Makefile')
        report['builder_sha256'] = sha(Path(__file__))
        toolchain = ROOT/'work/kernel-experimental/toolchain-review/bin'
        argv = ['make', '-C', str(build), '-I'+str(args.source_alias), '-f',
                str(args.source_alias/'Makefile'), 'KBUILD_SRC='+str(args.source_alias),
                'ARCH=arm64', 'TARGET_BOARD_PLATFORM=kirin980',
                'TARGET_BUILD_VARIANT=user', 'choose_variant_modem=user',
                'CROSS_COMPILE='+str(toolchain/'aarch64-linux-gnu-'),
                'PYTHON2='+str(toolchain/'python2'), 'M='+str(module_dir), '-j2', 'modules']
        report['commands'].append(argv)
        report['build_log'] = str(run/'build.log')
        save()
        with (run/'build.log').open('w') as log:
            completed = subprocess.run(argv, stdout=log, stderr=subprocess.STDOUT)
        report['build_exit_code'] = completed.returncode
        require(completed.returncode == 0, f'Module build failed; inspect {run / "build.log"}')
        report['compiler_warnings'] = [line for line in (run/'build.log').read_text().splitlines()
                                       if 'warning:' in line]
        require(not report['compiler_warnings'], 'New test module must build without warnings')
        require({str(p): sha(p) for p in protected} == before,
                'A protected kernel input/output changed during the external module build')
        require(plugin_flags(module_dir/f'.{NAME}.o.cmd') ==
                plugin_flags(build/'net/core/.filter.o.cmd'),
                'Module and kernel compiler-plugin parameters differ')
        report['matching_compiler_plugin_flags'] = plugin_flags(module_dir/f'.{NAME}.o.cmd')
        unsigned = module_dir/(NAME+'.ko')
        data = unsigned.read_bytes()
        require(data[:6] == b'\x7fELF\x02\x01' and
                struct.unpack_from('<HH', data, 16) == (1, 183),
                'Expected AArch64 ELF64 relocatable module')
        versions = {}
        for line in output(['modprobe', '--show-modversions', str(unsigned)]).splitlines():
            crc, name = line.split()
            require(name not in versions, f'Duplicate symbol version: {name}')
            versions[name] = int(crc, 16)
        required = set()
        for line in output(['readelf', '--wide', '--symbols', str(unsigned)]).splitlines():
            fields = line.split()
            if len(fields) == 8 and fields[6] == 'UND' and fields[4] == 'GLOBAL':
                required.add(fields[7])
        require('module_layout' in versions, 'Module layout CRC missing')
        require(not (required - versions.keys()), 'Unversioned global module imports')
        require(all(n in exports and exports[n][0] == c for n, c in versions.items()),
                'Missing kernel export or mismatched import CRC')
        report['import_crcs'] = {n: f'0x{c:08x}' for n, c in sorted(versions.items())}
        report['vermagic'] = output(['modinfo', '-F', 'vermagic', str(unsigned)]).strip()
        release = re.search(r'"([^"]+)"', (build/'include/generated/utsrelease.h').read_text())[1]
        require(report['vermagic'].split()[0] == release, 'Kernel release differs')
        require(output(['modinfo', '-F', 'license', str(unsigned)]).strip() == 'GPL',
                'GPL export access requires the reviewed GPL module')
        shutil.copy2(unsigned, signed)
        sign_command = [str(build/'scripts/sign-file'), 'sha512', str(key),
                        str(certificate), str(signed)]
        report['commands'].append(sign_command)
        subprocess.run(sign_command, check=True)
        data = signed.read_bytes()
        require(data.endswith(MAGIC), 'Missing appended signature')
        algo, hash_id, ident, signer, key_id, padding, length = struct.unpack('>BBBBB3sI', data[-40:-28])
        require((algo, hash_id, ident, signer, key_id, padding) == (0, 0, 2, 0, 0, b'\0\0\0')
                and 0 < length < len(data)-40, 'Unexpected PKCS#7 signature trailer')
        content, signature = run/'signed-content.bin', run/'signature.der'
        content.write_bytes(data[:-40-length])
        signature.write_bytes(data[-40-length:-40])
        require(content.read_bytes() == unsigned.read_bytes(), 'Signing changed module content')
        verify = ['openssl', 'cms', '-verify', '-binary', '-inform', 'DER', '-in', str(signature),
                  '-content', str(content), '-nointern', '-certfile', str(certificate),
                  '-noverify', '-out', '/dev/null']
        report['commands'].append(verify)
        checked = subprocess.run(verify, capture_output=True, text=True)
        report['signature_check'] = checked.stderr.strip()
        require(checked.returncode == 0, 'Detached module signature verification failed')
        require({str(p): sha(p) for p in protected} == before, 'Kernel inputs changed')
        report.update(status='signed_module_checks_passed', signed_module=str(signed),
                      module_sha256=sha(signed), module_bytes=signed.stat().st_size,
                      signature_verified=True, certificate_in_kernel_image=True,
                      protected_kernel_inputs_unchanged=True,
                      limitations=['Local compiler/import/signature checks only; module has not been loaded.',
                                   'Page fragments, clones and frag_list are real owned skb state. No network registration, traffic, GSO segmentation or NIC offload is performed.',
                                   'Program mode requires reviewed CLAT bytecode and one caller-owned unpinned HASH map with fixed addresses, ifindex4242 and oif0; caller must not update it concurrently. The module gates helper calls and map geometry, checks oif0 before every run and never dispatches TC actions.',
                                   'Expected incorrect arithmetic mutations are rejected against known checksum results in helper mode; successful corrected helper calls do not themselves prove compiled CLAT coverage.',
                                   'Allocation-failure injection is not enabled by this test.'])
        save()
        print(json.dumps({k: report[k] for k in ['status', 'signed_module', 'module_sha256',
                                                'expected_cases', 'success_parameter']}, indent=2))
        return 0
    except Exception as exc:
        report.update(status='failed', error=str(exc))
        if 'before' in locals():
            report['protected_kernel_inputs_unchanged'] = all(
                p.is_file() and sha(p) == before[str(p)] for p in protected)
        save()
        print(str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
