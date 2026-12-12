#!/usr/bin/env python3
"""Export a source-only public tree from a committed project revision."""
import argparse
import re
import subprocess
import tarfile
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
SOURCE_PATHS = ('README.md', 'AGENTS.md', '.gitignore', '.gitattributes', 'config',
                'device', 'docs', 'manifests', 'patches', 'scripts', 'tests',
                'reports/hi1103-reference-firmware.json', 'reports/huawei-lya-l29-firmware-urls.csv')
OMIT = {'config/archive.json'}
PRIVATE_FILE_TYPES = {
    '.apk', '.apks', '.cap', '.der', '.img', '.jks', '.key', '.keystore',
    '.p12', '.pcap', '.pcapng', '.pem', '.pk8', '.so', '.zip',
}
KEY_HEADER = re.compile(rb'^-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----\s*$', re.M)
REDACTIONS = (
    (re.compile(r'/mnt/[0-9A-F]{16}/Users/[^/\n]+/Projects/empty'), '/path/to/local/archive'),
    (re.compile(r'/run/media/[^/\s]+/[^/\s]+/mate-20-pro'), '/path/to/local/mate-20-pro-archive'),
    (re.compile(r'/home/[A-Za-z0-9_.-]+(?=/|[\s\x22\x27]|$)'), '/home/lya-builder'),
    (re.compile(r'\bLHS[0-9A-Z]{13}\b', re.IGNORECASE), 'YOUR_LYA_SERIAL'),
    (re.compile(r'\b(?:192\.168|172\.(?:1[6-9]|2[0-9]|3[01]))\.\d{1,3}\.\d{1,3}(?=:\d+\b)'), '192.0.2.17'),
)


def export(revision, output):
    if output.exists():
        raise ValueError(f'Choose a new export directory: {output}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix='.public-repo-', dir=output.parent) as tmp:
        snapshot = Path(tmp) / 'source'
        snapshot.mkdir()
        count = 0
        with subprocess.Popen(['git', 'archive', '--format=tar', revision, '--', *SOURCE_PATHS],
                              cwd=ROOT, stdout=subprocess.PIPE) as archive:
            try:
                with tarfile.open(fileobj=archive.stdout, mode='r|') as entries:
                    for member in entries:
                        name = PurePosixPath(member.name)
                        if name.is_absolute() or {'..', '.git'} & set(name.parts):
                            raise ValueError(f'Unsafe tracked archive path: {name}')
                        if member.isdir() or str(name) in OMIT:
                            continue
                        if not member.isfile() or name.suffix.lower() in PRIVATE_FILE_TYPES:
                            raise ValueError(f'Review the non-source entry before exporting: {name}')
                        data = entries.extractfile(member).read()
                        if KEY_HEADER.search(data) or b'\x00' in data:
                            raise ValueError(f'Review the binary or private data before exporting: {name}')
                        contents = data.decode('utf-8', errors='surrogateescape')
                        for pattern, replacement in REDACTIONS:
                            contents = pattern.sub(replacement, contents)
                        dest = snapshot / name
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        dest.write_bytes(contents.encode('utf-8', errors='surrogateescape'))
                        dest.chmod(member.mode & 0o777)
                        count += 1
            except Exception:
                archive.terminate()
                raise
            if archive.wait():
                raise ValueError(f'Could not read the committed tree {revision}')
        snapshot.rename(output)
    print(f'Exported {count} source and configuration files to {output}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revision', default='HEAD')
    parser.add_argument('--output', type=Path, default=ROOT / 'work/public-repo')
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / 'work') or output == ROOT / 'work':
        parser.error('Choose an output directory below work/')
    try:
        # Resolve the reference before passing it on to git archive.
        revision = subprocess.check_output(['git', 'rev-parse', '--verify', '--end-of-options',
                                            f'{args.revision}^{{commit}}'], cwd=ROOT, text=True).strip()
        export(revision, output)
    except (OSError, ValueError, tarfile.TarError, subprocess.CalledProcessError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
