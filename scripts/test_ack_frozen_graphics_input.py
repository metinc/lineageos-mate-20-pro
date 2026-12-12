#!/usr/bin/env python3
"""Ensure a frozen vendor substitute is accepted only with matching evidence."""
import hashlib
from pathlib import Path
import tempfile
import ack_graphics_handoff as g

with tempfile.TemporaryDirectory(prefix='lya-frozen-') as tmp:
    g.ROOT = Path(tmp)
    path = 'work/out-gapps/target/product/lya_ack/vendor/lib/a.so'
    orig = g.ROOT / path
    frozen = g.ROOT / 'work/ack-graphics-vendor-v11/root/lib/a.so'
    orig.parent.mkdir(parents=True)
    frozen.parent.mkdir(parents=True)
    orig.write_bytes(b'new build')
    frozen.write_bytes(b'verified image file')
    digest = hashlib.sha256(frozen.read_bytes()).hexdigest()
    vendor = {'files': {'vendor/lib/a.so': {'sha256': digest}}}
    assert g.verified_input(path, digest, vendor) == frozen
    for bad_path, bad_digest, bad_vendor in [
        (path, digest, None),
        (path, '0' * 64, vendor),
        ('reports/vendor.json', digest, vendor),
        ('work/out-gapps/target/product/lya_ack/vendor/../lib/a.so', digest, vendor),
        (path, digest, {'files': {}}),
    ]:
        try:
            g.verified_input(bad_path, bad_digest, bad_vendor)
        except AssertionError:
            continue
        raise AssertionError(f'unverified substitute accepted: {bad_path}')
    frozen.write_bytes(b'wrong data')
    try:
        g.verified_input(path, digest, vendor)
    except AssertionError:
        pass
    else:
        raise AssertionError('corrupted frozen copy accepted')
    orig.write_bytes(b'verified image file')
    assert g.verified_input(path, digest, None) == orig
print('Frozen graphics inputs: exact image match and rejection cases passed')
