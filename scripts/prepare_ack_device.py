#!/usr/bin/env python3
"""Apply the pinned device series to a separate local ACK checkout."""
import hashlib
import json
import subprocess
from sync_ack_build import ROOT, WORK, git


def main():
    series = json.loads((ROOT / 'patches/kernel-ack/series.json').read_text())
    pin = json.loads((ROOT / 'config/kernel-ack.json').read_text())
    if series['base_commit'] != pin['commit']:
        raise RuntimeError('Device series and ACK pin disagree')
    source = WORK / 'lya-kernel'
    if not source.exists():
        subprocess.run(['git', 'clone', '--shared', '--no-checkout', str(WORK / 'common'), str(source)], check=True)
        subprocess.run(['git', '-C', str(source), 'checkout', '--detach', pin['commit']], check=True)
    if git(source, 'rev-parse', 'HEAD') != pin['commit']:
        raise RuntimeError('Wrong device checkout HEAD')
    for dest, original in series.get('copies', {}).items():
        content = (ROOT / original).read_bytes()
        if hashlib.sha256(content).hexdigest() != series['expected_files'][dest]:
            raise RuntimeError('Copied input checksum mismatch: ' + original)
        target = source / dest
        if target.exists() and target.read_bytes() != content:
            raise RuntimeError('Refusing to replace modified copied source: ' + dest)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
    for entry in series['patches']:
        patch = ROOT / entry['path']
        if hashlib.sha256(patch.read_bytes()).hexdigest() != entry['sha256']:
            raise RuntimeError('Patch checksum mismatch: ' + str(patch))
    def valid_outputs():
        return all((source / p).is_file() and hashlib.sha256((source / p).read_bytes()).hexdigest() == h
                   for p, h in series['expected_files'].items())
    if not valid_outputs():
        for entry in series['patches']:
            patch = str(ROOT / entry['path'])
            reverse = subprocess.run(['git', '-C', str(source), 'apply', '--reverse', '--check', patch], capture_output=True)
            if reverse.returncode == 0:
                continue
            subprocess.run(['git', '-C', str(source), 'apply', '--check', patch], check=True)
            subprocess.run(['git', '-C', str(source), 'apply', patch], check=True)
    if not valid_outputs():
        raise RuntimeError('Patched source differs from reviewed series')
    changed = set(git(source, 'diff', '--name-only').splitlines())
    changed.update(git(source, 'ls-files', '--others', '--exclude-standard').splitlines())
    generated = series.get('generated_files', {})
    for path, digest in generated.items():
        if (source / path).exists() and hashlib.sha256((source / path).read_bytes()).hexdigest() != digest:
            raise RuntimeError('Generated input checksum mismatch: ' + path)
    if not changed <= set(series['expected_files']) | set(generated):
        raise RuntimeError('Unexpected changes in device checkout: ' + repr(changed))
    if git(WORK / 'common', 'status', '--porcelain'):
        raise RuntimeError('Pristine baseline modified')
    print('ACK_DEVICE_SERIES_VERIFIED', len(changed), 'files; baseline pristine')


if __name__ == '__main__':
    main()
