#!/usr/bin/env python3
"""Compare CFC bootstrap bytes and sequence retries to pinned Huawei helpers.

All root material is deterministic synthetic test input. No phone or firmware
is contacted, and the production functions make no SMC call.
"""
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess
import zlib

from sync_ack_build import ROOT, WORK
from verify_ack_trustedcore_abi import PINNED, VENDOR, structure


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def function(text, name):
    match = re.search(r'^static[^\n]*\b'+name+r'\([^;]*?\)\s*\{', text, re.M)
    assert match, name
    opening = text.index('{',match.start())
    end,depth = opening+1,1
    while depth:
        depth += (text[end]=='{')-(text[end]=='}')
        end += 1
    return text[match.start():end]


def main():
    out = WORK / 'tee-port/bootstrap-tests'
    out.mkdir(parents=True,exist_ok=True)
    for name,digest in PINNED.items():
        assert sha(VENDOR/name)==digest, name
    original = VENDOR/'smc_smp.c'
    text = original.read_text()
    functions = ['smc_set_cfc_info','get_session_root_key','smc_get_cfc_info']
    bodies = [function(text,name) for name in functions]
    # The original typed u32 cast at packed queue offset2031 is unaligned C.
    # Normalize ONLY its host load to memcpy, preserving the ARM64 LE value;
    # production uses memcpy and retains full alignment sanitizer coverage.
    old = 'uint32_t cfc_flag = ((uint32_t *)(cmd_data->out))[0];'
    assert bodies[-1].count(old)==1
    bodies[-1] = bodies[-1].replace(old,'uint32_t cfc_flag; memcpy(&cfc_flag, cmd_data->out, sizeof(cfc_flag));')
    flag_enum = structure(text,r'(enum cfc_info_to_linux \{.*?\};)')
    types = (VENDOR/'teek_ns_client.h').read_text()
    crypto = structure(types,r'(struct session_crypto_info \{.*?\};)')
    sizes = '\n'.join(structure(types,r'(^#define '+name+r'[^\n]*$)') for name in ['CIPHER_KEY_BYTESIZE','IV_BYTESIZE'])
    (out/'legacy-bootstrap.h').write_text(sizes+'\n'+crypto+'\n'+flag_enum+'\n'+'\n'.join(bodies)+'\n')
    cfc = VENDOR/'cfc.h'
    assert sha(cfc)=='d5151a40663cedd6c5e947c57efda13341d53e5290ca995ec4dbc6609827a98f'
    (out/'legacy-cfc-wrapper.h').write_bytes(cfc.read_bytes())
    linux = out/'include/linux';linux.mkdir(parents=True,exist_ok=True)
    (linux/'types.h').write_text('#pragma once\n#include <stdint.h>\n#include <stdbool.h>\n'
                               'typedef uint8_t __u8; typedef uint32_t __u32; typedef uint64_t __u64;\n'
                               'typedef uint32_t u32; typedef uint64_t u64;\n')
    (linux/'errno.h').write_text('#include <asm-generic/errno.h>\n')
    (linux/'spinlock.h').write_text('/* Original wrapper uses the fixture IRQ/CPU guard. */\n')
    (linux/'crc32.h').write_text('#include <stdint.h>\n#include <stddef.h>\nuint32_t crc32_le(uint32_t,const void *,size_t);\n')
    (linux/'string.h').write_text('#include <string.h>\nvoid memzero_explicit(void *,size_t);\n')
    rng = random.Random(0x4c5941424f4f54)
    data = [rng.randbytes(48) for _ in range(64)]
    fixtures = 'static const struct { struct lya_tc_root_crypto root; uint32_t crc; } fixture_data[] = {\n'
    for raw in data:
        fields = [','.join(str(x) for x in raw[:32]),','.join(str(x) for x in raw[32:])]
        crc = zlib.crc32(raw,0xffffffff)^0xffffffff
        fixtures += '{{{'+fields[0]+'},{'+fields[1]+'}},'+str(crc)+'U},\n'
    fixtures += '};\n'
    (out/'bootstrap-fixtures.h').write_text(fixtures)
    tee = ROOT/'device/huawei/lya/ack/tee'
    results = {}
    for kind,expected in [
        ('bootstrap','TRUSTEDCORE_BOOTSTRAP_PASS fixtures=64 corruptions=26624 flags=192 invalid=20'),
        ('sequence','TRUSTEDCORE_SEQUENCE_PASS original_traces=48 fault_cases=7 invalid_cases=4'),
    ]:
        production = tee/('lya-trustedcore-bootstrap.c' if kind=='bootstrap' else 'lya-trustedcore-cfc-sequence.c')
        test = ROOT/('scripts/tests/ack-trustedcore-'+kind+'-test.c')
        binary = out/kind
        command = ['cc','-std=gnu11','-O1','-g','-Wall','-Wextra','-Werror',
                   '-fsanitize=address,undefined','-fno-pie','-no-pie',
                   '-I'+str(out/'include'),'-I'+str(out),'-I'+str(tee),str(test),str(production),'-o',str(binary)]
        subprocess.run(command,check=True)
        run = subprocess.run([str(binary)],capture_output=True,text=True,check=True,
                             env=dict(os.environ,ASAN_OPTIONS='detect_leaks=1'))
        (out/(kind+'.log')).write_text(run.stdout+run.stderr)
        assert run.stdout.strip()==expected,run.stdout
        assert not run.stderr,run.stderr
        results[kind] = dict(output=run.stdout.strip(),returncode=run.returncode)
    inputs = [Path(__file__),original,cfc,VENDOR/'teek_ns_client.h',
              *[tee/n for n in ('lya-trustedcore-bootstrap.c','lya-trustedcore-bootstrap.h','lya-trustedcore-abi.h',
                                 'lya-trustedcore-cfc-sequence.c','lya-trustedcore-cfc-sequence.h')],
              *[ROOT/('scripts/tests/ack-trustedcore-'+kind+'-test.c') for kind in ('bootstrap','sequence')],
              out/'legacy-bootstrap.h',out/'legacy-cfc-wrapper.h',out/'bootstrap-fixtures.h',
              ROOT/'reports/kernel-ack-trustedcore-abi-tests.json',
              *sorted(linux.iterdir())]
    report = dict(status='bootstrap_wire_and_cfc_sequence_passed_original_comparison_and_sanitizers',
                  results=results,synthetic_root_fixtures=64,rejected_single_bit_corruptions=26624,
                  rejected_disabled_or_unknown_cfc_flags=192,metadata_and_phase_invalid_cases=20,
                  original_active_cfc_sequence_traces=48,sequence_fault_cases=7,
                  sanitizers=['address','undefined','leak'],
                  original_host_normalization='Only the original unaligned u32 response-flag load is changed to memcpy for host execution.',
                  inputs={str(p.relative_to(ROOT)):sha(p) for p in inputs},
                  phone_contacted=False,firmware_calls_made=False,hardware_tested=False,
                  limits=['Bootstrap preparation and response parsing make no SMC/cache maintenance or physical registration.',
                          'The shared page must remain pinned after publication, including on failed or timed-out registration.',
                          'Reference requires explicit CFC-enabled flag; disabled/unknown replies fail closed instead of skipping markers.',
                          'Sequence execution requires future binding to the registered firmware seqlock and real client markers.',
                          'Retry budgets apply to all retries and return failure; original active success ordering is retained.',
                          'Actual clients/rules/DMSS/cache synchronization, ring transport, session crypto and Keymaster remain incomplete.'])
    (ROOT/'reports/kernel-ack-trustedcore-bootstrap-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_TRUSTEDCORE_BOOTSTRAP_AND_SEQUENCE_HOST_PASS')


if __name__=='__main__':
    main()
