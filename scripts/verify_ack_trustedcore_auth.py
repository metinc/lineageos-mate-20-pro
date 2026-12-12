#!/usr/bin/env python3
"""Validate ported wire CRC/scrambling against Huawei code and zlib fixtures."""
import hashlib
import json
from pathlib import Path
import random
import struct
import subprocess
import zlib

from elftools.elf.elffile import ELFFile
from ack_geometry import target_build, target_source
from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import PINNED, VENDOR, structure


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def function(text, name):
    start = text.index('static ', text.index('/*scrambling operation and pid*/'))
    # Restrict to the two wire primitives; do not replace session lookup or
    # timestamp authorization with a permissive host stub.
    start = text.index('static ', start if name == 'scrambling_operation' else text.index('static int32_t verify_cmdbuff'))
    opening = text.index('{', start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    result = text[start:end]
    assert name + '(' in result
    return result


def main():
    out = WORK / 'tee-port/auth'
    out.mkdir(parents=True, exist_ok=True)
    source = VENDOR / 'security_auth_enhance.c'
    assert sha(source) == '70c08470fa38a91c156350c31b906fe9712243ee34b3d4e86af58dbe068cc67d'
    for name, digest in PINNED.items():
        assert sha(VENDOR / name) == digest
    text = source.read_text(encoding='latin1')
    original = (VENDOR / 'teek_ns_client.h').read_text(encoding='latin1')
    command = structure(original, r'(typedef struct\s+tag_TC_NS_SMC_CMD\s*\{.*?\}\s*__attribute__\(\(__packed__\)\)\s*TC_NS_SMC_CMD;)')
    legacy = '''#define CONFIG_TEE_SMP 1
#define CONFIG_TEE_CFC_ABI 1
#define SECURITY_AUTH_ENHANCE 1
#define CHKSUM_LENGTH (sizeof(TC_NS_SMC_CMD) - sizeof(uint32_t))
#define TEEC_ERROR_BAD_PARAMETERS 0xffff0006u
#define TEEC_ERROR_GENERIC 0xffff0000u
#define TEEC_SUCCESS 0
#define tloge(...) ((void)0)
#define crc32 crc32_le
'''
    legacy += command + '\n' + function(text, 'scrambling_operation') + '\n' + function(text, 'verify_cmdbuff') + '\n'
    (out / 'legacy-auth.h').write_text(legacy)
    shim = out / 'include/linux/crc32.h'
    shim.parent.mkdir(parents=True, exist_ok=True)
    shim.write_text('#include <stddef.h>\n#include <stdint.h>\nuint32_t crc32_le(uint32_t, const void *, size_t);\n')
    rng = random.Random(0x4C5941544545)  # Deterministic synthetic fixtures only.
    keys = [0, 1, 0xDEADBEEF, 0xFFFFFFFF]
    data = bytearray(struct.pack('<I', 256))
    for i in range(256):
        plain = bytearray(rng.randbytes(105))
        checksum_key, operation_key = keys[i % 4], keys[(i // 4) % 4]
        lo, hi = [(0, 0), (1, 0), (0, 1), (0x12345678, 0xABCDEF01),
                  (operation_key, operation_key)][i % 5]
        struct.pack_into('<II', plain, 24, lo, hi)
        crc = zlib.crc32(plain[:101], 0xFFFFFFFF) ^ 0xFFFFFFFF
        expected = bytearray(plain)
        struct.pack_into('<I', expected, 101, crc ^ checksum_key)
        for offset in ([24, 28] if lo or hi else []) + [80, 96]:
            value = struct.unpack_from('<I', expected, offset)[0]
            struct.pack_into('<I', expected, offset, value ^ operation_key)
        data += struct.pack('<III', checksum_key, operation_key, crc) + plain + expected
    fixtures = out / 'fixtures.bin'
    fixtures.write_bytes(data)
    header = ROOT / 'device/huawei/lya/ack/tee/lya-trustedcore-auth.h'
    test = ROOT / 'scripts/tests/ack-trustedcore-auth-test.c'
    binary = out / 'auth-test'
    cmd = ['cc', '-std=c11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
           '-fsanitize=address,undefined', '-fno-pie', '-no-pie',
           '-I'+str(out / 'include'), '-I'+str(out), '-I'+str(header.parent),
           str(test), '-o', str(binary)]
    subprocess.run(cmd, check=True)
    result = subprocess.run([str(binary), str(fixtures)], text=True, capture_output=True, check=True)
    (out / 'host.log').write_text(result.stdout + result.stderr)
    assert result.stdout.strip() == 'TRUSTEDCORE_AUTH_PASS fixtures=256 corruptions=6720 wrong_keys=256'
    assert not result.stderr

    # Also compile the real port with ACK's types and crc32_le declaration.
    build_source = target_source('lya_android_init')
    config = target_build('lya_android_init').parent / 'lya_android_init_config/out_dir'
    compiler = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    probe = out / 'kernel-probe.c'
    probe.write_text('''#include "lya-trustedcore-auth.h"
int prepare_probe(struct lya_tc_command *c, __u32 a, __u32 b)
{ return lya_tc_prepare_invoke_wire(c, a, b); }
bool verify_probe(const struct lya_tc_command *c, __u32 a)
{ return lya_tc_verify_invoke_wire(c, a); }
''')
    includes = [config / 'include', build_source / 'include', build_source / 'arch/arm64/include',
                config / 'arch/arm64/include/generated', build_source / 'include/uapi',
                config / 'include/generated/uapi', build_source / 'arch/arm64/include/uapi',
                config / 'arch/arm64/include/generated/uapi', header.parent]
    native = subprocess.run([str(compiler), '--target=aarch64-linux-gnu', '-std=gnu11',
                             '-D__KERNEL__', '-D__LINUX_ARM_ARCH__=8', '-include', 'linux/kconfig.h',
                             *['-I'+str(p) for p in includes], '-c', str(probe), '-o', str(out / 'kernel-probe.o')],
                            text=True, capture_output=True)
    (out / 'kernel-compile.log').write_text(native.stdout + native.stderr)
    assert native.returncode == 0, native.stderr
    with (out / 'kernel-probe.o').open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_machine'] == 'EM_AARCH64'
        unresolved = {s.name for s in elf.get_section_by_name('.symtab').iter_symbols()
                      if s.name and s['st_shndx'] == 'SHN_UNDEF'}
        assert unresolved == {'crc32_le'}, unresolved
    inputs = [Path(__file__), source, VENDOR / 'teek_ns_client.h', header,
              header.parent / 'lya-trustedcore-abi.h', test, fixtures, out / 'legacy-auth.h',
              out / 'include/linux/crc32.h', config / '.config',
              build_source / 'include/linux/crc32.h', compiler, out / 'kernel-probe.o',
              ROOT / 'reports/kernel-ack-trustedcore-abi-tests.json']
    report = dict(status='wire_crc_and_scrambling_port_passed_host_sanitizers_and_arm64_compile',
                  fixtures=256, rejected_single_bit_corruptions=6720, rejected_wrong_checksum_keys=256,
                  sanitized_host_returncode=result.returncode, arm64_compile_returncode=native.returncode,
                  inputs={str(p.relative_to(ROOT)): sha(p) for p in inputs},
                  hardware_tested=False, firmware_calls_made=False,
                  limits=['Only the wire CRC and operation/PID scrambling primitives are ported.',
                          'Session discovery, token/timestamp validation, crypto exchange, CFC, shared queues and TEE agents remain unimplemented.',
                          'Host CRC uses an independent scalar backend checked against synthetic zlib fixtures; native compilation uses ACK crc32_le.',
                          'No full kernel integration, firmware interoperability, Keymaster or Android boot claim.'])
    (ROOT / 'reports/kernel-ack-trustedcore-auth-tests.json').write_text(json.dumps(report, indent=2)+'\n')
    print(result.stdout, end='')
    print('ARM64_KERNEL_HEADERS_COMPILE_PASS')


if __name__ == '__main__':
    main()
