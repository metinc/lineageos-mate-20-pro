#!/usr/bin/env python3
"""Execute actual patched ACK extent mapping against the captured Huawei policy."""
import ctypes
import ctypes.util
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
from prepare_ack_erofs_overlay import prepare, BASE, ROOT, PATCH, HEADER, FILES
from verify_lya_erofs_huawei_vle import IMAGE_SHA, FILE_SHA, NID, SIZE

WORK = BASE/'erofs-port/host-tests'
FIXTURE = ROOT/'scripts/tests/ack-erofs-huawei-vle.c'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def function(text, name):
    match = re.search(r'static int\s+'+name+r'\s*\(',text)
    assert match, name
    start = text.index('{',match.start())
    depth = 1
    end = start+1
    while depth:
        depth += (text[end]=='{')-(text[end]=='}')
        end += 1
    return text[match.start():end]+'\n'


def main():
    WORK.mkdir(parents=True,exist_ok=True)
    overlays, inputs = prepare()
    source = overlays['fs/erofs/zmap.c'].decode()
    names = ['z_erofs_load_full_lcluster','z_erofs_load_lcluster_from_disk',
             'z_erofs_extent_lookback','z_erofs_get_extent_compressedlen',
             'z_erofs_get_extent_decompressedlen','z_erofs_map_blocks_fo']
    code = '\n'.join(function(source,n) for n in names)
    (WORK/'mapping-under-test.c').write_text(code)
    recorder = re.search(r'struct z_erofs_maprecorder \{.*?\n\};',source,re.S)
    assert recorder
    (WORK/'recorder.h').write_text(recorder.group()+'\n')
    shutil.copyfile(HEADER,WORK/'huawei-vle.h')
    disk = (BASE/'common/fs/erofs/erofs_fs.h').read_text()
    internal = (BASE/'common/fs/erofs/internal.h').read_text()
    enums = []
    for marker,text in [('EROFS_INODE_COMPRESSED_FULL',disk),('Z_EROFS_COMPRESSION_LZ4',disk),
                        ('Z_EROFS_LCLUSTER_TYPE_PLAIN',disk),('Z_EROFS_COMPRESSION_SHIFTED',internal)]:
        matches=[e for e in re.findall(r'enum\s*(?:\w+\s*)?\{[^}]+\};',text,re.S) if marker in e]
        assert len(matches)==1,marker
        enums += matches
    macros={m.group(1):m.group(0) for m in re.finditer(r'^#define\s+(\w+)(?:[^\n]*\\\n)*[^\n]*',disk+'\n'+internal,re.M)}
    needed=set(re.findall(r'\b(?:Z_EROFS_\w+|EROFS_(?:MAP|GET_BLOCKS)_\w+)\b',code+FIXTURE.read_text()))
    selected={}
    while needed:
        name=needed.pop()
        if name not in macros or name in selected:continue
        selected[name]=macros[name]
        needed.update(re.findall(r'\b(?:Z_EROFS_\w+|__?EROFS_MAP_\w+|EROFS_MAP_\w+)\b',macros[name]))
    (WORK/'constants.h').write_text('#define ALIGN(v,a) (((v)+(a)-1)&~((a)-1))\nstruct z_erofs_map_header { unsigned char bytes[8]; };\n'+'\n'.join(enums)+'\n'+'\n'.join(selected.values())+'\n')
    image=BASE/'erofs-policy/vendor-reference.img';assert sha(image)==IMAGE_SHA
    command=['cc','-std=c11','-O1','-g','-Wall','-Wextra','-Werror','-fsanitize=address,undefined',
             '-fno-pie','-no-pie','-I'+str(WORK),str(FIXTURE),'-o',str(WORK/'test')]
    subprocess.run(command,check=True)
    library=ctypes.CDLL(ctypes.util.find_library('lz4'))
    decompress=library.LZ4_decompress_safe_partial
    decompress.argtypes=[ctypes.c_void_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int,ctypes.c_int]
    decompress.restype=ctypes.c_int
    golden_files=[];results=[]
    cases=[(NID,SIZE,FILE_SHA,'plat_pub_versioned'),
           (5188315,442154,'92b2b25a4b266f3ab248290d4077da6dee5e3cca0c0959e360c62011ab0e9391','vendor_sepolicy')]
    for nid,size,expected,label in cases:
        with image.open('rb') as stream:
            stream.seek(1024);sb=stream.read(128);meta=struct.unpack_from('<I',sb,40)[0]
            pos=meta*4096+nid*32;stream.seek(pos);raw_inode=stream.read(32)
            fmt,xattrs=struct.unpack_from('<HH',raw_inode)
            assert fmt==2 and struct.unpack_from('<I',raw_inode,8)[0]==size
            xs=0 if not xattrs else 12+(xattrs-1)*4
            index_offset=((pos+32+xs+7)//8)*8+16
            stream.seek(index_offset);data=stream.read(((size+4095)//4096)*8)
        index_file=WORK/(label+'-indexes.bin');index_file.write_bytes(data)
        map_file=WORK/(label+'-mapped-extents.txt')
        result=subprocess.check_output([str(WORK/'test'),str(index_file),str(map_file),str(size)],text=True)
        print(result,end='');results.append(result)
        output=bytearray();extents=0
        with image.open('rb') as stream:
            for line in map_file.read_text().splitlines():
                la,length,pa,plen=map(int,line.split());assert la==len(output) and plen==4096
                stream.seek(pa);src=ctypes.create_string_buffer(stream.read(plen));dst=ctypes.create_string_buffer(length)
                assert decompress(src,dst,plen,length,length)==length
                output+=dst.raw;extents+=1
        assert len(output)==size and hashlib.sha256(output).hexdigest()==expected
        (WORK/(label+'-mapped.cil')).write_bytes(output)
        golden_files.append({'nid':nid,'size':size,'sha256':expected,'extents':extents,'name':label})
    result=''.join(results)
    input_paths=[Path(__file__),FIXTURE,*inputs,*[BASE/'common'/n for n in FILES],BASE/'common/fs/erofs/erofs_fs.h',
                 ROOT/'reports/kernel-ack-erofs-huawei-vle-offline.json',BASE/'erofs-policy/reference-policy-inodes.txt',
                 BASE/'erofs-policy/reference-policy-files.txt']
    report={'status':'passed_actual_ack_huawei_vle_mapping_sanitized', 'hardware_tested':False,
            'inputs':{str(p.relative_to(ROOT)):sha(p) for p in input_paths},
            'tested_patched_core_sha256':{n:hashlib.sha256(data).hexdigest() for n,data in overlays.items()},
            'command':command,'result':result,'packed_field_cases':1048576,'golden_byte_mappings':SIZE,
            'golden_extents':sum(f['extents'] for f in golden_files),'golden_output_sha256':FILE_SHA,'image_sha256':IMAGE_SHA,
            'golden_files':golden_files,'total_golden_byte_mappings':sum(f['size'] for f in golden_files),
            'extracted_functions':names,'limits':['Full-index legacy mapping and data reconstruction; not device I/O, mount lifecycle or compact-index emulation.',
                                                'LZ4 decoding uses host liblz4 after the actual kernel mapper selects extents.']}
    (ROOT/'reports/kernel-ack-erofs-huawei-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print('ACK_HUAWEI_VLE_GOLDEN_FILE_VERIFIED',FILE_SHA)


if __name__=='__main__':
    main()
