#!/usr/bin/env python3
"""Check that staged HI1103 vendor sources match a clean regeneration."""
import fcntl
import hashlib
import tempfile
from pathlib import Path

import prepare_ack_hi1105_port as prepare

ROOT = Path(__file__).resolve().parents[1]
STAGED = ROOT / 'work/lya-hi1103-kbuild/hi1105'


def digest(path):
    return hashlib.sha256(path.read_bytes()).digest()


def audit_sources():
    if not STAGED.is_dir():
        raise SystemExit('HI1103 Kbuild sources are not staged')
    with tempfile.TemporaryDirectory(prefix='lya-wifi-staging-') as directory:
        prepare.TARGET = Path(directory) / 'vendor'
        prepare.main()
        checked = 0
        differences = []
        for source in sorted(prepare.TARGET.rglob('*')):
            if not source.is_file():
                continue
            relative = source.relative_to(prepare.TARGET)
            # These top-level files are not copied by Kbuild staging.
            if relative.as_posix() in {'Makefile', 'Kconfig'}:
                continue
            target = STAGED / relative
            if not target.is_file() or digest(source) != digest(target):
                differences.append(relative.as_posix())
            checked += 1
        for target in sorted(STAGED.rglob('*')):
            if target.is_file() and target.suffix in {'.c', '.h', '.S'}:
                relative = target.relative_to(STAGED)
                if not (prepare.TARGET / relative).is_file():
                    differences.append('unexpected ' + relative.as_posix())
        if differences:
            raise SystemExit('Staged source differs: ' + ', '.join(differences))
        print(f'WIFI_STAGING_MATCH: {checked} files')


def main():
    # Builds hold an exclusive lock; never compare while they mutate inputs.
    with (ROOT / 'work/sync.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit('A build or sync is running; retry the audit later')
        audit_sources()


if __name__ == '__main__':
    main()
