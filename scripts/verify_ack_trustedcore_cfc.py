#!/usr/bin/env python3
"""Compare ported CFC IO to original Huawei code and inject bounded faults."""
import hashlib
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'work/kernel-ack-6.18/tee-port/cfc-tests'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def extract_function(text, name):
    matches = list(re.finditer(r'\bstatic\s+(?:inline\s+)?(?:int|void)\s+'+name+r'\s*\(', text))
    assert len(matches) == 1
    start = matches[0].start()
    opening = text.index('{', start)
    end, depth = opening + 1, 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    original = ROOT / 'work/kernel/source-restored/drivers/hisi/tzdriver/cfc_coresight.c'
    assert sha(original) == '410412ddc01a6ccb91532c1c525783fa08f7b58e568e4af1f93bd8209748c0e2'
    text = original.read_text()
    definitions = '\n'.join(line for line in text.splitlines() if line.startswith('#define '))
    coresight = ROOT / 'work/kernel/source-restored/include/linux/coresight.h'
    unlock = re.findall(r'^#define\s+CORESIGHT_UNLOCK\s+.*$', coresight.read_text(), re.M)
    assert len(unlock) == 1
    functions = ['CS_UNLOCK', 'CS_LOCK', 'cfc_coresight_timeout', 'cfc_coresight_funnel_prepare',
                 'cfc_coresight_etf_prepare', 'cfc_coresight_etf_flush',
                 'cfc_coresight_etm_prepare', 'cfc_coresight_etm_flush']
    legacy = OUT / 'legacy-cfc.h'
    legacy.write_text(definitions+'\n'+unlock[0]+'\n'+
                      '\n'.join(extract_function(text, name) for name in functions)+'\n')
    shim = OUT / 'include/linux/types.h'
    shim.parent.mkdir(parents=True, exist_ok=True)
    shim.write_text('#include <stdbool.h>\n#include <stdint.h>\ntypedef uint32_t u32; typedef uint64_t u64;\n')
    port = ROOT / 'device/huawei/lya/ack/tee/lya-trustedcore-cfc-core.h'
    test = ROOT / 'scripts/tests/ack-trustedcore-cfc-test.c'
    binary = OUT / 'test'
    command = ['cc', '-std=gnu11', '-O1', '-g', '-Wall', '-Wextra', '-Werror', '-Wno-unused-parameter',
               '-fsanitize=address,undefined', '-fno-pie', '-no-pie',
               '-I'+str(OUT / 'include'), '-I'+str(OUT), '-I'+str(port.parent),
               str(test), '-o', str(binary)]
    subprocess.run(command, check=True)
    result = subprocess.run([str(binary)], text=True, capture_output=True, check=True)
    (OUT / 'host.log').write_text(result.stdout+result.stderr)
    assert result.stdout.strip() == 'TRUSTEDCORE_CFC_PASS reference_traces=24 timeout_cases=5 invalid_cases=10'
    assert not result.stderr
    report = dict(status='cfc_mmio_sequences_match_original_and_faults_propagate_sanitized_host',
                  reference_trace_cases=24, timeout_cases=5, invalid_input_cases=10,
                  compared='Complete read/write32/write64/barrier sequence and final register model state.',
                  extracted_functions=functions, command=command, host_returncode=result.returncode,
                  inputs={str(p.relative_to(ROOT)):sha(p) for p in (Path(__file__),original,coresight,port,test,legacy,shim)},
                  hardware_tested=False,
                  limits=['Host register model is not a Kirin ETM/TMC simulation or hardware proof.',
                          'Timeouts and unavailable clocks must still be tested on ACK hardware.',
                          'The Linux-managed path intentionally excludes the TEE-used terminal TMC.',
                          'Original success paths are compared directly; failure paths deliberately propagate errors and poison further operations.',
                          'No firmware registration, CFC graph, marker/seqlock protocol, full TEE driver or Keymaster validation.'])
    (ROOT / 'reports/kernel-ack-trustedcore-cfc-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(result.stdout,end='')


if __name__ == '__main__':
    main()
