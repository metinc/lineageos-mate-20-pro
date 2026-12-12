#!/usr/bin/env python3
"""Build admission-only verifier probes in a separate, immutable run directory."""
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
sha = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    run = ROOT/'work/kernel-bpf-atomic-align/admission-probe'/stamp
    run.mkdir(parents=True)
    source = ROOT/'tests/kernel/bpf_atomic_alignment_probe.c'
    library_source = ROOT/'tests/kernel/bpf_xadd_probe.c'
    spec = importlib.util.spec_from_file_location('extract', ROOT/'patches/kernel-features/verify_bpf_adjust_room.py')
    extract = importlib.util.module_from_spec(spec); spec.loader.exec_module(extract)
    text = library_source.read_text().split('static void serial(')[0]
    for function in ['now_ns', 'brief_wait', 'imm64', 'load_program', 'map_op', 'fill_map', 'run_program', 'check_value']:
        block = extract.function(text, function)
        assert text.count(block) == 1
        text = text.replace(block, '')
    text = text.replace('child_count, programs_loaded, serial_cases', 'child_count')
    for line in ['static unsigned long invocations;\n',
                 'static __u8 initial[MAP_BYTES], expected[MAP_BYTES], actual[MAP_BYTES];\n',
                 'static __u8 packet[64], packet_out[96];\n']:
        assert text.count(line) == 1
        text = text.replace(line, '')
    assert '__NR_bpf,10' not in text and 'run_program' not in text
    library = run/'bpf_xadd_probe_library.c'; library.write_text(text)
    frozen = run/source.name; frozen.write_bytes(source.read_bytes())
    previous = json.loads((ROOT/'reports/xadd-probe-build.json').read_text())
    variants = {}
    for name, old in previous['variants'].items():
        binary = run/('atomic-align-'+name+'-arm64')
        argv = old['argv'][:-3]+['-I'+str(run), '-ffunction-sections', '-fdata-sections',
                               '-Wl,--gc-sections', str(frozen), '-o', str(binary)]
        subprocess.run(argv, check=True)
        variants[name] = {'path': str(binary.relative_to(ROOT)), 'binary_sha256': sha(binary),
                          'expect_jit': old['expect_jit'], 'expect_harden': old['expect_harden'], 'argv': argv}
    expected = []
    for size in [4, 8]:
        for base in [0, 1, 3, 4, 8, 16, 40, 64]:
            for off in [-8, -4, -1, 0, 1, 3, 4, 7, 8]:
                if 0 <= base+off and base+off+size <= 128:
                    expected.append(('map-atomic', (base+off) % size == 0))
        expected.extend(('map-atomic', off % size == 0) for off in range(8))
        expected += [('ordinary-adjusted-map', True), ('map-atomic', False), ('map-atomic', False)]
        for shifted in [False, True]:
            expected += [('variable-aligned-map-conservative' if shifted else 'variable-map-atomic', False),
                         ('ordinary-variable-map', True)]
        for off in range(8):
            expected += [('packet-atomic', False), ('ordinary-packet', True)]
        expected += [('packet-atomic', False)]
        for derived in [False, True]:
            expected += [('stack-atomic', True), ('stack-atomic', False), ('stack-atomic', False)]
    expected += [('reserved-atomic-fields', False)]*3
    report = {'status': 'cross_compiled_not_executed', 'source': str(source.relative_to(ROOT)),
              'source_sha256': sha(source), 'frozen_source': str(frozen.relative_to(ROOT)),
              'library_source': str(library_source.relative_to(ROOT)), 'library_source_sha256': sha(library_source),
              'generated_library': str(library.relative_to(ROOT)), 'generated_library_sha256': sha(library),
              'variants': variants, 'expected_cases': expected, 'total': len(expected),
              'accepted': sum(ok for name, ok in expected), 'rejected': sum(not ok for name, ok in expected),
              'scope': 'Only own map creation and program load/metadata/close; no TEST_RUN function in the generated library, no attachment or traffic.'}
    payload = json.dumps(report, indent=2)+'\n'
    (run/'report.json').write_text(payload)
    (ROOT/'reports/kernel-bpf-atomic-align-admission-probe.json').write_text(payload)
    print({key: report[key] for key in ['status', 'total', 'accepted', 'rejected']})


if __name__ == '__main__':
    main()
