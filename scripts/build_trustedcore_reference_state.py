#!/usr/bin/env python3
"""Build/sign a fixed read-only CFC metadata module for the reference kernel.

No phone access. Keep the existing kernel, module trust, configuration and
compiler-plugin settings intact. No module parameter accepts an address.
"""
import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import shutil
import struct
import subprocess

from build_skb_change_head_module import plugin_flags

ROOT = Path(__file__).resolve().parents[1]
NAME = 'lya_tc_reference_state'
BASE = ROOT / 'work/kernel-ack-6.18/tee-port/reference-reader'
BUILD = ROOT / 'work/kernel-reference-capture/out'
SOURCE = ROOT / 'work/kernel-reference-capture/kernel/source'
ALIAS = Path('/tmp/lyaref')


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(argv):
    return subprocess.check_output(argv, text=True, stderr=subprocess.PIPE)


def main():
    BASE.mkdir(parents=True, exist_ok=True)
    with (BASE / 'build.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        run = BASE / datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
        module = run / 'module'
        module.mkdir(parents=True)
        config = (BUILD / '.config').read_text().splitlines()
        assert sha(BUILD / '.config') == sha(ROOT / 'work/kernel-ack-6.18/tee-port/reference.config')
        for setting in ('CONFIG_MODULE_SIG_FORCE=y', 'CONFIG_MODVERSIONS=y',
                        'CONFIG_GCC_PLUGIN_RANDSTRUCT=y', 'CONFIG_GCC_PLUGIN_STRUCTLEAK=y'):
            assert setting in config, setting
        if not ALIAS.exists() and not ALIAS.is_symlink():
            ALIAS.symlink_to(SOURCE, target_is_directory=True)
        assert ALIAS.resolve() == SOURCE.resolve()
        key = ROOT / 'work/kernel-experimental/keys/module-signing.pem'
        certificate = ROOT / 'artifacts/kernel-diag-20261108/module-signing.crt'
        assert f'CONFIG_MODULE_SIG_KEY="{key}"' in config
        assert b'PRIVATE KEY' not in certificate.read_bytes()
        der = subprocess.check_output(['openssl', 'x509', '-in', str(certificate), '-outform', 'DER'])
        protected = [BUILD / '.config', BUILD / 'Module.symvers', BUILD / 'arch/arm64/boot/Image',
                     BUILD / 'include/generated/autoconf.h', BUILD / 'include/generated/utsrelease.h',
                     SOURCE / 'randomize_layout_seed', SOURCE / 'Makefile',
                     BUILD / 'kernel/.kallsyms.o.cmd']
        before = {str(p.relative_to(ROOT)): sha(p) for p in protected}
        assert der in (BUILD / 'arch/arm64/boot/Image').read_bytes()
        source_file = ROOT / 'device/huawei/lya/ack/tee/reference-state' / (NAME + '.c')
        shutil.copyfile(source_file, module / source_file.name)
        (module / 'Makefile').write_text('obj-m += '+NAME+'.o\n')
        toolchain = ROOT / 'work/kernel-experimental/toolchain-review/bin'
        cmd = ['make', '-C', str(BUILD), '-I'+str(ALIAS), '-f', str(ALIAS / 'Makefile'),
               'KBUILD_SRC='+str(ALIAS), 'ARCH=arm64', 'TARGET_BOARD_PLATFORM=kirin980',
               'TARGET_BUILD_VARIANT=user', 'choose_variant_modem=user',
               'CROSS_COMPILE='+str(toolchain / 'aarch64-linux-gnu-'),
               'PYTHON2='+str(toolchain / 'python2'), 'M='+str(module), '-j2', 'modules']
        with (run / 'build.log').open('w') as log:
            subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, check=True)
        assert {str(p.relative_to(ROOT)): sha(p) for p in protected} == before
        assert plugin_flags(module / ('.'+NAME+'.o.cmd')) == plugin_flags(BUILD / 'kernel/.kallsyms.o.cmd')
        unsigned = module / (NAME + '.ko')
        data = unsigned.read_bytes()
        assert data[:6] == b'\x7fELF\x02\x01' and struct.unpack_from('<HH', data, 16) == (1, 183)
        exports = {x[1]: int(x[0], 16) for line in (BUILD / 'Module.symvers').read_text().splitlines() if len(x := line.split()) >= 3}
        versions = {x[1]: int(x[0], 16) for line in read(['modprobe', '--show-modversions', str(unsigned)]).splitlines() if len(x := line.split()) == 2}
        assert {'module_layout', 'probe_kernel_read', 'kallsyms_lookup_name'} <= versions.keys()
        assert all(exports.get(n) == crc for n, crc in versions.items())
        required = set()
        for line in read(['readelf', '--wide', '--symbols', str(unsigned)]).splitlines():
            fields = line.split()
            if len(fields) == 8 and fields[6] == 'UND' and fields[4] == 'GLOBAL':
                required.add(fields[7])
        assert required <= versions.keys()
        assert read(['modinfo', '-F', 'license', str(unsigned)]).strip() == 'GPL'
        vermagic = read(['modinfo', '-F', 'vermagic', str(unsigned)]).strip()
        assert vermagic.split()[0] == '4.9.148-lya-diag-20261108+'
        signed = run / (NAME + '.ko')
        shutil.copyfile(unsigned, signed)
        subprocess.run([str(BUILD / 'scripts/sign-file'), 'sha512', str(key), str(certificate), str(signed)], check=True)
        data = signed.read_bytes()
        assert data.endswith(b'~Module signature appended~\n')
        a, h, ident, signer, key_id, padding, length = struct.unpack('>BBBBB3sI', data[-40:-28])
        assert (a, h, ident, signer, key_id, padding) == (0, 0, 2, 0, 0, b'\0\0\0')
        assert 0 < length < len(data)-40 and data[:-40-length] == unsigned.read_bytes()
        signature = run / 'signature.der'
        signature.write_bytes(data[-40-length:-40])
        checked = subprocess.run(['openssl', 'cms', '-verify', '-binary', '-inform', 'DER', '-in', str(signature),
                                  '-content', str(unsigned), '-nointern', '-certfile', str(certificate),
                                  '-noverify', '-out', '/dev/null'], text=True, capture_output=True, check=True)
        assert {str(p.relative_to(ROOT)): sha(p) for p in protected} == before
        report = dict(status='signed_reference_cfc_reader_host_verified_not_loaded',
                      source=str(source_file.relative_to(ROOT)), source_sha256=sha(source_file),
                      builder_sha256=sha(Path(__file__)), module=str(signed.relative_to(ROOT)),
                      module_sha256=sha(signed), module_bytes=signed.stat().st_size,
                      vermagic=vermagic, import_crcs={n:hex(c) for n,c in versions.items()},
                      certificate_sha256=hashlib.sha256(der).hexdigest(), signature_verified=True,
                      certificate_in_kernel=True, compiler_plugins_match=True,
                      protected_kernel_inputs=before, protected_kernel_inputs_unchanged=True,
                      build_log=str((run / 'build.log').relative_to(ROOT)),
                      signature_verification=checked.stderr.strip(), phone_operations=0,
                      limits=['Only fixed reference CFC boolean and code/rule region sizes are read.',
                              'No session keys, command queues or private memory buffers are read.',
                              'The boolean alone cannot distinguish a disabled CFC reply from an unrecognized firmware reply.'])
        (ROOT / 'reports/kernel-ack-trustedcore-reference-reader.json').write_text(json.dumps(report, indent=2)+'\n')
        print(json.dumps({k:report[k] for k in ('status','module','module_sha256','vermagic')}, indent=2))


if __name__ == '__main__':
    main()
