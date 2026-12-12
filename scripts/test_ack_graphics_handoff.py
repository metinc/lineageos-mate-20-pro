#!/usr/bin/env python3
"""Compile the prepared handoff gates and reject every bad loop/hash input."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--spec', type=Path, required=True)
    parser.add_argument('--report', type=Path, default=ROOT / 'reports/kernel-ack-graphics-handoff-host.json')
    args = parser.parse_args()
    spec = json.loads(args.spec.read_text())
    helpers = ROOT / spec['helpers']
    out = helpers.parent.parent / 'graphics-handoff-tests'
    out.mkdir(exist_ok=True)
    source = out / 'test.cpp'
    checks = ',\n'.join('{' + json.dumps(p) + ',' + json.dumps(h) + '}' for p, h in spec['checks'].items())
    source.write_text('''#include <cassert>
#include <map>
#include <string>
#include <cstdio>
static std::map<std::string,std::string> live, hashes;
static bool handoff_read_equals(const char* p,const char* v) {
 auto i=live.find(p); return i!=live.end() && i->second==v;
}
static bool handoff_hash(const char* p,const char* v) {
 auto i=hashes.find(p); return i!=hashes.end() && i->second==v;
}
''' + helpers.read_text() + '\nint main() {\n'
        + 'hashes={' + checks + '};\n'
        + 'const auto good_hashes=hashes;\n'
        + ''.join(f'live["/sys/class/block/loop{n}/{field}"]={json.dumps(value)};\n'
                  for n, name, key in [(0, 'system.img', 'system_image'), (1, 'vendor.img', 'vendor_image')]
                  for field, value in [('ro', '1'), ('size', str(spec[key]['bytes'] // 512)),
                                       ('loop/backing_file', '/mnt/lya-a17-stage/unencrypted/lya-ack/' + name)])
        + '''assert(handoff_graphics_loops(false));
assert(!handoff_graphics_loops(true));
unsigned cases=2;
const auto attached=live;
for(const auto& entry:attached) {
 live.erase(entry.first); assert(!handoff_graphics_loops(false)); cases++;
 live=attached; live[entry.first]="wrong"; assert(!handoff_graphics_loops(false)); cases++;
 live=attached;
}
live["/sys/class/block/loop0/loop/backing_file"]="/unencrypted/lya-ack/system.img";
live["/sys/class/block/loop1/loop/backing_file"]="/unencrypted/lya-ack/vendor.img";
assert(handoff_graphics_loops(true)); assert(!handoff_graphics_loops(false)); cases+=2;
const auto detached=live;
for(const auto& entry:detached) {
 live[entry.first]="wrong"; assert(!handoff_graphics_loops(true)); cases++;
 live=detached;
}
assert(handoff_graphics_images()); cases++;
for(const auto& entry:good_hashes) {
 hashes.erase(entry.first); assert(!handoff_graphics_images()); cases++;
 hashes=good_hashes; hashes[entry.first]="wrong"; assert(!handoff_graphics_images()); cases++;
 hashes=good_hashes;
}
printf("ACK_GRAPHICS_HANDOFF_CASES %u\\n",cases);
}
''')
    binary = out / 'test'
    build = subprocess.run(['c++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-O2', str(source), '-o', str(binary)], capture_output=True, text=True)
    assert build.returncode == 0, build.stderr
    run = subprocess.run([str(binary)], capture_output=True, text=True)
    (out / 'result.log').write_text(run.stdout + run.stderr)
    assert run.returncode == 0, run.stdout + run.stderr
    count = int(run.stdout.split()[-1])
    assert count == 23 + 2 * len(spec['checks'])
    inputs = [Path(__file__), args.spec.resolve(), helpers, source, binary, out / 'result.log']
    report = {'status': 'prepared_graphics_loop_and_image_gates_host_cases_passed', 'cases': count,
              'hash_controls': len(spec['checks']), 'hardware_tested': False,
              'inputs': {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}}
    report_path = args.report.resolve()
    assert report_path.is_relative_to(ROOT / 'reports')
    report_path.write_text(json.dumps(report, indent=2) + '\n')
    print(run.stdout.strip())


if __name__ == '__main__':
    main()
