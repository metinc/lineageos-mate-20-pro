#!/usr/bin/env python3
"""Resolve native VINTF service names through Android's real SELinux backend."""
import argparse
import ctypes
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def check(contexts, manifests):
    lib = ctypes.CDLL(str(ROOT / 'work/out-gapps/host/linux-x86/lib64/libselinux.so'), use_errno=True)
    class Option(ctypes.Structure):
        _fields_ = [('type', ctypes.c_int), ('value', ctypes.c_char_p)]
    lib.selabel_open.argtypes = [ctypes.c_uint, ctypes.POINTER(Option), ctypes.c_uint]
    lib.selabel_open.restype = ctypes.c_void_p
    lib.selabel_lookup_raw.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_char_p), ctypes.c_char_p, ctypes.c_int]
    lib.selabel_lookup_raw.restype = ctypes.c_int
    lib.freecon.argtypes = [ctypes.c_void_p]
    lib.selabel_close.argtypes = [ctypes.c_void_p]
    handle = lib.selabel_open(5, ctypes.byref(Option(3, str(contexts.resolve()).encode())), 1)
    assert handle, ('Unable to load service contexts', ctypes.get_errno())
    checked = []
    try:
        for manifest in sorted(manifests.glob('*.xml')):
            for hal in ET.parse(manifest).getroot().findall('hal'):
                if hal.get('format') != 'native':
                    continue
                name = hal.findtext('name')
                assert name == 'mapper', ('Add the expected public service type for this native HAL', name)
                for fqname in hal.findall('fqname'):
                    service = name + '/' + fqname.text.rsplit('/', 1)[1]
                    value = ctypes.c_char_p()
                    assert lib.selabel_lookup_raw(handle, ctypes.byref(value), service.encode(), 0) == 0, ('Missing native HAL service context', service)
                    actual = value.value.decode()
                    lib.freecon(ctypes.cast(value, ctypes.c_void_p))
                    assert actual == 'u:object_r:hal_graphics_mapper_service:s0', (service, actual)
                    checked.append(service)
    finally:
        lib.selabel_close(handle)
    assert checked, 'No native HAL was checked'
    return checked


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--contexts', type=Path, required=True)
    parser.add_argument('--manifests', type=Path, required=True)
    args = parser.parse_args()
    print('ACK_NATIVE_HAL_CONTEXTS_VERIFIED', check(args.contexts, args.manifests))


if __name__ == '__main__':
    main()
