#!/usr/bin/env python3
"""Check the real PI mapper plus boot-table helper against linked image layout."""
import argparse
import hashlib
import json
import subprocess
from sync_ack_build import ROOT, WORK
from ack_geometry import add_target_argument, read_geometry, target_build, target_report, target_work, target_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_target_argument(parser)
    args = parser.parse_args()
    src = target_source(args.target)/'arch/arm64/kernel/pi'
    out = target_build(args.target)
    geometry = read_geometry(out, args.target)
    work = target_work('boot-map-host-tests', args.target)
    work.mkdir(parents=True, exist_ok=True)
    model = ROOT/'scripts/tests/ack-idmap-test.c'
    (work/'model.h').write_text(model.read_text().split('#include "map-under-test.c"')[0])
    code = (src/'map_range.c').read_text()
    for line in ['#include <linux/types.h>', '#include <linux/sizes.h>',
                 '#include <asm/memory.h>', '#include <asm/pgalloc.h>',
                 '#include <asm/pgtable.h>', '#include "pi.h"']:
        code = code.replace(line, '/* types supplied by host model */')
    (work/'map-under-test.c').write_text(code)
    syms = {p[2]:int(p[0],16) for line in (out/'System.map').read_text().splitlines()
            if len(p:=line.split())==3}
    phys = lambda n: syms[n]-syms['_text']+0x80000
    assert syms['_text'] == geometry['kimage_vaddr']
    names = {'TEST_START':'_text','TEST_TEXT':'_stext','TEST_RODATA':'__start_rodata',
             'TEST_INITTEXT':'__inittext_begin','TEST_INITDATA':'__initdata_begin',
             'TEST_DATA':'_data','TEST_END':'_end'}
    assert syms['_etext']==syms['__start_rodata']
    assert syms['__inittext_end']==syms['__initdata_begin']
    assert syms['__initdata_end']==syms['_data']
    layout = {name:phys(sym) for name,sym in names.items()}
    layout['TEST_TABLE_PAGES']=(syms['__pi_init_idmap_pg_end']-syms['__pi_init_idmap_pg_dir'])//4096
    layout.update(IDMAP_ROOT_LEVEL=geometry['identity_root_level'],
                  CONFIG_PGTABLE_LEVELS=4-geometry['kernel_root_level'],
                  KIMAGE_VADDR=geometry['kimage_vaddr'], PAGE_OFFSET=geometry['page_offset'])
    assert syms['__initdata_begin'] <= syms['__pi_lya_boot_pg_dir']
    assert syms['__pi_lya_boot_pg_dir']+16*4096 <= syms['__initdata_end'] <= syms['__bss_start']
    test = ROOT/'scripts/tests/ack-boot-map-test.c'
    binary = work/'test'
    subprocess.run(['cc','-std=c11','-O1','-g','-Wall','-Wextra','-Werror',
                    '-fsanitize=address,undefined','-fno-pie','-no-pie','-I',str(work),'-I',str(src),
                    *[f'-D{k}={v}UL' for k,v in layout.items()],str(test),'-o',str(binary)],check=True)
    result = subprocess.check_output([str(binary)],text=True)
    report = {'status':'passed_sanitized_provisional_table_model','result':result.strip(),
              'target':args.target,
              'geometry':geometry,
              'exact_image_layout':layout,'provisional_root_physical':hex(phys('__pi_lya_boot_pg_dir')),
              'allocation_pages':16,'outside_bss_clear_range':True,
              'image_sha256':hashlib.sha256((out/'Image').read_bytes()).hexdigest(),
              'source_hashes':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in [src/'map_range.c',src/'lya-boot-map.c',src/'lya-boot-map.h',
                                         test,model,ROOT/'scripts/verify_ack_boot_map.py',ROOT/'scripts/ack_geometry.py']},
              'limitations':['Host model uses the actual mapper/helper, but ARM64 execution and firmware require separate tests.']}
    target_report('boot-map-host-tests', args.target).write_text(json.dumps(report,indent=2)+'\n')
    print(result,end='')


if __name__=='__main__':
    main()
