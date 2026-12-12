#!/usr/bin/env python3
"""Compare the port's wire types to unchanged Huawei definitions on ARM64.

Compiles with the actual ACK build's generated headers and reads constant
layout tables from ELF. No TEE call, private mailbox read, phone write or
claim of a working TEE driver is involved.
"""
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess

from elftools.elf.elffile import ELFFile
from ack_geometry import target_build, target_source
from sync_ack_build import ROOT, WORK


VENDOR = ROOT / 'work/kernel/source-restored/drivers/hisi/tzdriver'
OUT = WORK / 'tee-port/abi'
HEADER = ROOT / 'device/huawei/lya/ack/tee/lya-trustedcore-abi.h'
PINNED = {
    'teek_ns_client.h': '42c66d200c586f21b04d1b8814da5daf88c464cb8a9bd38ae0d99d9fa770cdeb',
    'smc_smp.c': 'b2cb98aa2beb90fc3ece3e912b4dc1ba56897323b658bed0967845210b101aad',
    'teek_client_type.h': '3fe2094cc4258229663b33cc2a88c5280032d6e1dca816c03a1e9292f34fe75f',
}


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def structure(text, pattern):
    matches = re.findall(pattern, text, re.S | re.M)
    assert len(matches) == 1
    return matches[0]


def table(path, name):
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_machine'] == 'EM_AARCH64' and elf.little_endian
        symbols = elf.get_section_by_name('.symtab').get_symbol_by_name(name)
        assert len(symbols) == 1
        symbol = symbols[0]
        section = elf.get_section(symbol['st_shndx'])
        start = symbol['st_value'] - section['sh_addr']
        raw = section.data()[start:start + symbol['st_size']]
        assert len(raw) % 8 == 0
        return [int.from_bytes(raw[i:i+8], 'little') for i in range(0, len(raw), 8)]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for name, digest in PINNED.items():
        assert sha(VENDOR / name) == digest, 'Huawei input changed: ' + name
    original = (VENDOR / 'teek_ns_client.h').read_text(encoding='latin1')
    smp = (VENDOR / 'smc_smp.c').read_text(encoding='latin1')
    command = structure(original, r'(typedef struct\s+tag_TC_NS_SMC_CMD\s*\{.*?\}\s*__attribute__\(\(__packed__\)\)\s*TC_NS_SMC_CMD;)')
    queue = structure(smp, r'(typedef struct __attribute__ \(\(__packed__\)\) TC_NS_SMC_QUEUE \{.*?\} TC_NS_SMC_QUEUE;)')
    assert re.search(r'^#define MAX_SMC_CMD 19$', smp, re.M)
    assert 'CONFIG_TEE_SMP := y' in (VENDOR / 'Makefile').read_text()
    assert '#define SECURITY_AUTH_ENHANCE' in (VENDOR / 'teek_client_type.h').read_text(encoding='latin1')
    reference = WORK / 'tee-port/reference.config'
    ref_lines = reference.read_text().splitlines()
    assert 'CONFIG_TZDRIVER=y' in ref_lines and 'CONFIG_TEE_CFC_ABI=y' in ref_lines
    vendor_kernel = VENDOR.parents[2]
    bitmap_source = vendor_kernel / 'include/linux/bitops.h'
    bits = bitmap_source.read_text()
    bitmap_macros = '\n'.join(structure(bits, r'(^#define '+name+r'[^\n]*$)')
                              for name in ('BITS_PER_BYTE', 'BITS_TO_LONGS'))
    # The kernel type header provides DECLARE_BITMAP. Only the old sizing
    # macros are extracted; including bitops would pull unrelated generated
    # CPU-capability headers into this declaration-only translation unit.
    bitmap_macros += '\n#define DIV_ROUND_UP __KERNEL_DIV_ROUND_UP\n'

    fields = re.findall(r'(?:unsigned int|bool)\s+(\w+)\s*;', command)
    port = structure(HEADER.read_text(), r'struct lya_tc_command \{(.*?)\} __attribute__\(\(packed\)\);')
    assert fields == re.findall(r'__u(?:32|8)\s+(\w+)\s*;', port)
    conditional = {'ca_pid': 'CONFIG_TEE_SMP', 'real_pid': 'CONFIG_TEE_CFC_ABI'}
    conditional.update({name: 'SECURITY_AUTH_ENHANCE' for name in
                        ('token_phys', 'token_h_phys', 'pid', 'params_phys',
                         'params_h_phys', 'eventindex', 'chksum')})
    queue_fields = ['in_bitmap', 'doing_bitmap', 'out_bitmap', 'smc_lock',
                    'last_in', 'in', 'last_out', 'out']

    def layout(type_name, *, legacy=False):
        lines = [f'sizeof({type_name}), __alignof__({type_name}),']
        for name in fields:
            expr = f'__builtin_offsetof({type_name}, {name}),'
            if legacy and name in conditional:
                expr = f'#ifdef {conditional[name]}\n{expr}\n#else\n~0ULL,\n#endif'
            lines.append(expr)
        qt = 'TC_NS_SMC_QUEUE' if legacy else 'struct lya_tc_queue'
        lines += [f'sizeof({qt}), __alignof__({qt}),']
        lines += [f'__builtin_offsetof({qt}, {n}),' for n in queue_fields]
        return '\n'.join(lines)

    config = target_build('lya_android_init').parent / 'lya_android_init_config/out_dir'
    source = target_source('lya_android_init')
    compiler = WORK / 'prebuilts/clang/host/linux-x86/clang-r584948c/bin/clang'
    includes = [config / 'include', source / 'include',
                source / 'arch/arm64/include', config / 'arch/arm64/include/generated',
                source / 'include/uapi', config / 'include/generated/uapi',
                source / 'arch/arm64/include/uapi', config / 'arch/arm64/include/generated/uapi',
                HEADER.parent]
    profiles = []
    for smp_on, auth_on, cfc_on in itertools.product((False, True), repeat=3):
        name = f'smp{int(smp_on)}-auth{int(auth_on)}-cfc{int(cfc_on)}'
        flags = dict(zip(('CONFIG_TEE_SMP', 'SECURITY_AUTH_ENHANCE', 'CONFIG_TEE_CFC_ABI'),
                         (smp_on, auth_on, cfc_on)))
        text = '#include <linux/types.h>\n#include <uapi/linux/kernel.h>\n#include "lya-trustedcore-abi.h"\n'
        text += bitmap_macros + '\n'
        text += '\n'.join(f'#undef {n}\n' + (f'#define {n} 1' if value else '') for n, value in flags.items())
        text += '\n#define MAX_SMC_CMD 19\ntypedef uint32_t smc_buf_lock_t;\n'
        text += command + '\n' + queue + '\n'
        text += 'const unsigned long long legacy_layout[] = {\n' + layout('TC_NS_SMC_CMD', legacy=True) + '\n};\n'
        text += 'const unsigned long long port_layout[] = {\n' + layout('struct lya_tc_command') + '\n};\n'
        cfile, obj = OUT / (name + '.c'), OUT / (name + '.o')
        cfile.write_text(text)
        cmd = [str(compiler), '--target=aarch64-linux-gnu', '-std=gnu11', '-D__KERNEL__',
               '-D__LINUX_ARM_ARCH__=8', '-include', 'linux/kconfig.h',
               *['-I'+str(p) for p in includes], '-c', str(cfile), '-o', str(obj)]
        result = subprocess.run(cmd, text=True, capture_output=True)
        (OUT / (name + '.compile.log')).write_text(result.stdout + result.stderr)
        assert result.returncode == 0, result.stderr
        old, new = table(obj, 'legacy_layout'), table(obj, 'port_layout')
        selected = smp_on and auth_on and cfc_on
        assert (old == new) == selected, (name, old, new)
        profiles.append(dict(name=name, selected_reference_profile=selected,
                             layouts_equal=old == new, original_layout=old,
                             port_layout=new, object_sha256=sha(obj)))
        print('PASS', name, 'matches' if selected else 'ABI mismatch detected', flush=True)

    inputs = [HEADER, Path(__file__), reference, WORK / 'tee-port/reference-state.txt',
              VENDOR / 'Makefile', *(VENDOR / name for name in PINNED), bitmap_source,
              source / 'include/linux/types.h', source / 'include/uapi/linux/kernel.h',
              config / '.config', compiler]
    report = dict(status='arm64_original_trustedcore_wire_layout_verified_not_a_driver',
                  fields=fields, queue_fields=queue_fields, profiles=profiles,
                  inputs={str(p.relative_to(ROOT)): sha(p) for p in inputs},
                  hardware_tested=False, firmware_calls_made=False,
                  limits=['Layout agreement does not implement transport, authentication, agents, TEE initialization or Keymaster.',
                          'This is the ARM64 shared command queue, not a verified 32-bit client ioctl ABI.',
                          'The generated compile fixtures contain type declarations and offsets only, no session keys.'])
    (ROOT / 'reports/kernel-ack-trustedcore-abi-tests.json').write_text(json.dumps(report, indent=2)+'\n')


if __name__ == '__main__':
    main()
