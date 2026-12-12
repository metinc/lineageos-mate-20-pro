#!/usr/bin/env python3
"""Check transitive vendor ELF labels for libraries loaded into core processes."""
import argparse
import ctypes
import io
import json
from pathlib import Path
from elftools.elf.elffile import ELFFile

ROOT=Path(__file__).resolve().parents[1]
ALLOWED={'same_process_hal_file','vndk_sp_file','vendor_public_lib_file'}


def audit(read,exists,label):
    checked={};violations={};cache={}
    for lib in ['lib','lib64']:
        for entry in ['hw/mapper.minigbm.so','hw/vulkan.pastel.so',
                      'egl/libEGL_mesa.so','egl/libGLESv1_CM_mesa.so',
                      'egl/libGLESv2_mesa.so']:
            pending=['/'+lib+'/'+entry];seen=set()
            if not exists(pending[0]) and entry.startswith('egl/'):
                continue
            assert exists(pending[0]),pending[0]
            while pending:
                path=pending.pop()
                if path in seen:continue
                seen.add(path)
                context=label(path);kind=context.split(':')[2]
                checked['/vendor'+path]=context
                if kind not in ALLOWED:violations['/vendor'+path]=context
                if path not in cache:
                    elf=ELFFile(io.BytesIO(read(path)))
                    assert elf.elfclass==(64 if lib=='lib64' else 32),path
                    cache[path]=[t.needed for t in elf.get_section_by_name('.dynamic').iter_tags()
                                 if t.entry.d_tag=='DT_NEEDED']
                for needed in cache[path]:
                    assert '/' not in needed,needed
                    candidate='/'+lib+'/'+needed
                    if exists(candidate):pending.append(candidate)
    return {'checked':checked,'violations':violations}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vendor-root',type=Path,required=True)
    parser.add_argument('--contexts',type=Path,required=True)
    args=parser.parse_args()
    lib=ctypes.CDLL(str(ROOT/'work/out-gapps/host/linux-x86/lib64/libselinux.so'),use_errno=True)
    class Option(ctypes.Structure):
        _fields_=[('type',ctypes.c_int),('value',ctypes.c_char_p)]
    lib.selabel_open.argtypes=[ctypes.c_uint,ctypes.POINTER(Option),ctypes.c_uint];lib.selabel_open.restype=ctypes.c_void_p
    lib.selabel_lookup_raw.argtypes=[ctypes.c_void_p,ctypes.POINTER(ctypes.c_char_p),ctypes.c_char_p,ctypes.c_int]
    lib.freecon.argtypes=[ctypes.c_void_p];lib.selabel_close.argtypes=[ctypes.c_void_p]
    handle=lib.selabel_open(0,ctypes.byref(Option(3,str(args.contexts.resolve()).encode())),1)
    assert handle,ctypes.get_errno()
    def label(path):
        value=ctypes.c_char_p()
        assert lib.selabel_lookup_raw(handle,ctypes.byref(value),('/vendor'+path).encode(),0o100644)==0,path
        result=value.value.decode();lib.freecon(ctypes.cast(value,ctypes.c_void_p));return result
    try:
        result=audit(lambda p:(args.vendor_root/p.lstrip('/')).read_bytes(),
                     lambda p:(args.vendor_root/p.lstrip('/')).is_file(),label)
    finally:lib.selabel_close(handle)
    print(json.dumps(result,indent=2))
    assert not result['violations'],result['violations']
    print('ACK_SPHAL_DEPENDENCY_LABELS_VERIFIED',len(result['checked']))


if __name__=='__main__':main()
