"""Read ignored per-checkout settings without executing shell code."""

import os
import re
import shlex
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOCAL_ENV = ROOT / 'config/local.env'


def read_settings():
    settings = {}
    if LOCAL_ENV.is_file():
        for line in LOCAL_ENV.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            name, separator, value = line.partition('=')
            words = shlex.split(value, comments=True) if separator else []
            if not re.fullmatch(r'LYA_[A-Z0-9_]+', name) or len(words) != 1:
                raise ValueError(f'Invalid assignment in {LOCAL_ENV.name}: {name!r}')
            settings[name] = words[0]
    return settings


SETTINGS = read_settings()


def setting(name, default):
    return os.environ.get(name) or SETTINGS.get(name, default)


def serial(name, default):
    value = setting(name, default)
    if not re.fullmatch(r'[A-Za-z0-9._-]+', value):
        raise ValueError(f'{name} must be a USB serial without whitespace')
    return value


REFERENCE_SERIAL = serial('LYA_REFERENCE_SERIAL', 'LYA-REFERENCE')
NATIVE_SERIAL = serial('LYA_NATIVE_SERIAL',
                       f'{REFERENCE_SERIAL}-ACK' if REFERENCE_SERIAL != 'LYA-REFERENCE' else 'LYA-ACK-DIAG')
USB_REFERENCE_ADB = setting('LYA_USB_REFERENCE_ADB', REFERENCE_SERIAL)
BPF_ADB = setting('LYA_BPF_ADB', REFERENCE_SERIAL)
ARCHIVE_ROOT = Path(setting('LYA_ARCHIVE_ROOT', str(ROOT / 'work/local-archive'))).expanduser()
