#!/usr/bin/env python3
"""Check Git-tracked working files for local identities and firmware payloads."""

import base64
import os
import re
import subprocess
from pathlib import Path

from lya_local import NATIVE_SERIAL, REFERENCE_SERIAL, ROOT, SETTINGS


DEVICE_SERIAL = re.compile(rb'\bLHS[0-9A-Z]{13}\b', re.IGNORECASE)
SUBSCRIBER_ID = re.compile(
    rb'\b(?:imei(?:[_ -]?[12])?|meid|imsi|iccid|udid|android[_ -]?id)'
    rb'["\x27]?[\t ]*[:=][\t ]*["\x27]?[A-F0-9]{14,40}\b', re.IGNORECASE)
WIFI_MAC = re.compile(rb'(?<![a-f0-9:])(?:[a-f0-9]{2}:){5}[a-f0-9]{2}(?![a-f0-9:])', re.IGNORECASE)
PRIVATE_LAN = re.compile(rb'\b(?:192\.168|172\.(?:1[6-9]|2[0-9]|3[01]))\.\d{1,3}\.\d{1,3}\b')
WINDOWS_ARCHIVE = re.compile(rb'/mnt/[0-9a-f]{16}/Users/[^/\n]+/Projects/empty', re.IGNORECASE)
UPSTREAM_IP_EXAMPLE = Path('patches/kernel-features/0006-bpf-add-lpm-trie-with-full-map-update-fix.patch')
PUBLIC_MAC_CONSTANTS = {b'00:00:00:00:00:00', b'ff:ff:ff:ff:ff:ff'}
LOCAL_PAYLOADS = {'.apk', '.apks', '.app', '.bin', '.der', '.elf', '.img', '.ko',
                  '.mbn', '.pcap', '.pcapng', '.pem', '.sec', '.so', '.zip'}


def private_text_patterns():
    paths = [str(Path.home())] if Path.home().parent == Path('/home') else []
    paths.extend(SETTINGS[key] for key in ('LYA_ARCHIVE_ROOT', 'LYA_ARCHIVE_DEST') if key in SETTINGS)
    patterns = [re.compile(re.escape(p.encode()) + rb'(?=/|[\s"\x27]|$)', re.IGNORECASE) for p in paths]
    ssid = SETTINGS.get('LYA_PRIVATE_SSID')
    if ssid:
        patterns.append(re.compile(rb'\b' + re.escape(ssid.encode()) + rb'\b', re.IGNORECASE))
    return patterns


def tracked_issues():
    paths = subprocess.check_output(['git', 'ls-files', '-z'], cwd=ROOT).split(b'\0')
    private_text = private_text_patterns()
    configured = {REFERENCE_SERIAL, NATIVE_SERIAL} - {
        'LYA-REFERENCE', 'LYA-ACK-DIAG', 'YOUR_LYA_SERIAL', 'YOUR_LYA_SERIAL-ACK',
    }
    serials = set()
    for value in configured:
        encoded = value.encode()
        serials.update((encoded, encoded.hex().encode(), base64.b64encode(encoded)))
    for raw_path in filter(None, paths):
        name = Path(os.fsdecode(raw_path))
        path = ROOT / name
        data = os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
        content = raw_path + b'\n' + data
        categories = []
        if name.suffix.lower() in LOCAL_PAYLOADS or b'\0' in data:
            categories.append('local payload')
        if DEVICE_SERIAL.search(content) or any(value in content for value in serials):
            categories.append('handset serial')
        if SUBSCRIBER_ID.search(content):
            categories.append('device or subscriber identifier')
        if WINDOWS_ARCHIVE.search(content) or any(pattern.search(content) for pattern in private_text):
            categories.append('local name or path')
        if (name != UPSTREAM_IP_EXAMPLE and PRIVATE_LAN.search(content)) or any(
                value.lower() not in PUBLIC_MAC_CONSTANTS for value in WIFI_MAC.findall(content)):
            categories.append('local network address')
        if categories:
            yield name, categories


def main():
    issues = list(tracked_issues())
    for path, categories in issues:
        print(f'{path} ({", ".join(categories)})')
    if issues:
        print(f'{len(issues)} tracked files need review.')
        return 1
    print('No known local identities or firmware payloads in the tracked tree.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
