#!/usr/bin/env python3
"""Compare complete Clang record-layout observations before/after packing changes.

Existing unrelated semantic errors may prevent object compilation. Keep those
errors and partial observations explicit; this is not a successful modem build.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import difflib
import hashlib
import json
from pathlib import Path
import re
import subprocess
from build_ack_modem_rnic_check import ROOT, sha


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--patch', type=Path, action='append', help='packing patch to observe; repeat for cumulative coverage')
    args = parser.parse_args()
    before, after, out = args.before.resolve(), args.after.resolve(), args.output.resolve()
    if not out.is_relative_to(ROOT / 'work'):
        parser.error('outputs must remain in work/')
    patches = [p.resolve() for p in args.patch] if args.patch else [
        ROOT / 'patches/ack-modem/0008-balance-protocol-header-packing.patch']
    patch_hashes = {str(p.relative_to(ROOT)): sha(p) for p in patches}
    headers = list(dict.fromkeys(h for p in patches for h in re.findall(
        r'^\+\+\+ b/(.*)$', p.read_text(encoding='latin1'), re.M)))
    if not headers or any(not name.endswith('.h') or '..' in Path(name).parts for name in headers):
        raise SystemExit('Requires a canonical header-only patch')
    commands = {str(b): json.loads((b / 'commands.json').read_text()) for b in (before, after)}
    old_rows = {r['source']: r for r in commands[str(before)] if r['source'].startswith('drivers/')}
    new_rows = {r['source']: r for r in commands[str(after)] if r['source'].startswith('drivers/')}
    if old_rows.keys() != new_rows.keys():
        raise SystemExit('Object selection changed')
    for name in old_rows:
        a = [s.replace(str(before / 'source'), '<source>') for s in old_rows[name]['argv'][:-4]]
        b = [s.replace(str(after / 'source'), '<source>') for s in new_rows[name]['argv'][:-4]]
        if a != b or sha(before / 'source' / name) != sha(after / 'source' / name):
            raise SystemExit('Compile inputs changed beyond header staging: ' + name)
    out.mkdir(parents=True, exist_ok=False)

    def observe(build, row, directory):
        source_root = build / 'source'
        cmd = row['argv'][:-4] + ['-ferror-limit=0', '-Wno-error=pragma-pack', '-H',
            '-Xclang', '-fdump-record-layouts-complete', '-fsyntax-only', row['argv'][-1]]
        with (directory / 'layouts.txt').open('w') as stdout, (directory / 'diagnostics.txt').open('w') as stderr:
            run = subprocess.run(cmd, cwd=ROOT / 'work/lya-wifi-private-build',
                                 stdout=stdout, stderr=stderr, timeout=60)
        raw = (directory / 'layouts.txt').read_text(errors='replace')
        normalized = raw.replace(str(source_root), '<source>')
        diagnostics = (directory / 'diagnostics.txt').read_text(errors='replace')
        seen = {str(Path(p).resolve().relative_to(source_root)) for p in re.findall(
            r'^\.+ (' + re.escape(str(source_root)) + r'/[^\n]+)', diagnostics, re.M)} & set(headers)
        header_errors = []
        for line in diagnostics.splitlines():
            match = re.match(r'(.+?):\d+:\d+: (?:fatal )?error:', line)
            if match:
                path = Path(match[1]).resolve()
                if path.is_relative_to(source_root) and str(path.relative_to(source_root)) in headers:
                    header_errors.append(line.replace(str(source_root), '<source>'))
        return normalized, {'exit_code': run.returncode, 'records': raw.count('*** Dumping AST Record Layout'),
            'normalized_layout_sha256': hashlib.sha256(normalized.encode()).hexdigest(),
            'layouts_sha256': sha(directory / 'layouts.txt'),
            'diagnostics_sha256': sha(directory / 'diagnostics.txt'), 'seen_headers': sorted(seen),
            'header_errors': header_errors, 'fatal': 'fatal error:' in diagnostics,
            'semantic_error_count': diagnostics.count('error:')}

    def check(item):
        index, name = item
        directory = out / str(index)
        directory.mkdir()
        data, observations = [], []
        for label, build, rows in (('before', before, old_rows), ('after', after, new_rows)):
            target = directory / label
            target.mkdir()
            text, observation = observe(build, rows[name], target)
            data.append(text)
            observations.append(observation)
        same = data[0] == data[1]
        if not same:
            (directory / 'layout.diff').write_text(''.join(difflib.unified_diff(
                data[0].splitlines(True), data[1].splitlines(True))))
        return {'source': name, 'same': same, 'observations': observations,
                'partial': any(x['fatal'] or x['exit_code'] not in (0, 1) or x['header_errors'] for x in observations),
                'directory': str(directory.relative_to(ROOT))}

    with ThreadPoolExecutor(max_workers=24) as pool:
        results = list(pool.map(check, enumerate(old_rows)))
    full = out / 'results.json'
    full.write_text(json.dumps(results, indent=2) + '\n')
    differences = [r['source'] for r in results if not r['same']]
    partial = [r['source'] for r in results if r['partial']]
    seen = set().union(*(set(o['seen_headers']) for r in results for o in r['observations']))
    complete_seen = set().union(*(set(o['seen_headers']) for r in results if not r['partial']
                                 for o in r['observations']))
    missing = sorted(set(headers) - seen)
    if any(sha(p) != patch_hashes[str(p.relative_to(ROOT))] for p in patches):
        raise SystemExit('Packing patches changed during observation')
    report = {'status': 'record_layout_observations_differ' if differences else
              'record_layout_observations_match_with_gaps' if partial or missing else 'record_layout_observations_match',
        'before_build': str(before.relative_to(ROOT)), 'after_build': str(after.relative_to(ROOT)),
        'before_commands_sha256': sha(before / 'commands.json'), 'after_commands_sha256': sha(after / 'commands.json'),
        'verifier_sha256': sha(Path(__file__)),
        'patches': patch_hashes, 'headers': {h: {'before_sha256': sha(before / 'source' / h),
            'after_sha256': sha(after / 'source' / h)} for h in headers},
        'translation_units': len(results), 'record_observations_before': sum(r['observations'][0]['records'] for r in results),
        'record_observations_after': sum(r['observations'][1]['records'] for r in results),
        'different_units': differences, 'partial_units': partial, 'unobserved_headers': missing,
        'headers_without_complete_unit_observation': sorted(set(headers) - complete_seen),
        'results': str(full.relative_to(ROOT)), 'results_sha256': sha(full),
        'normalization': 'Only the staging root in source locations is normalized; types, fields, offsets, lines, sizes and alignments remain exact.',
        'limitations': ['Existing semantic errors remain visible; record observation does not imply a successful object or modem build.',
                       'Fatal errors, crashes or selected-header errors make an observation partial and are listed explicitly.',
                       'pragma-pack errors are downgraded only in this observation tool, never in the production compile check.',
                       'Selected Kirin980 configuration only; no complete modem link, firmware exchange or cellular device acceptance.']}
    args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(report['status'], 'units', len(results), 'different', len(differences), 'partial', len(partial), 'unobserved headers', len(missing))
    if differences or partial or missing:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
