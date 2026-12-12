#!/usr/bin/env python3
"""Run actual PI mapper and diagnostic helper with compiled table geometry."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from sync_ack_build import ROOT, WORK
from ack_geometry import add_target_argument, read_geometry, target_build, target_report, target_work, target_source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_target_argument(parser)
    args = parser.parse_args()
    src = target_source(args.target) / 'arch/arm64/kernel/pi'
    work = target_work('idmap-host-tests', args.target)
    work.mkdir(parents=True, exist_ok=True)
    code = (src / 'map_range.c').read_text()
    for line in ['#include <linux/types.h>', '#include <linux/sizes.h>',
                 '#include <asm/memory.h>', '#include <asm/pgalloc.h>',
                 '#include <asm/pgtable.h>', '#include "pi.h"']:
        code = code.replace(line, '/* types supplied by the host model */')
    (work / 'map-under-test.c').write_text(code)
    test = ROOT / 'scripts/tests/ack-idmap-test.c'
    out = target_build(args.target)
    geometry = read_geometry(out, args.target)
    binary = work / 'test'
    command = ['cc', '-std=c11', '-O1', '-g', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', '-fno-pie', '-no-pie',
                    '-I', str(work), '-I', str(src), str(test), '-o', str(binary),
                    '-DIDMAP_ROOT_LEVEL='+str(geometry['identity_root_level'])]
    subprocess.run(command, check=True)
    result = subprocess.check_output([str(binary)], text=True)
    symbols = {p[2]: int(p[0],16) for line in (out/'System.map').read_text().splitlines()
               if len(p := line.split()) == 3}
    physical = lambda name: symbols[name] - symbols['_text'] + 0x80000
    layout = {'TEST_TEXT': physical('_stext'), 'TEST_INITDATA': physical('__initdata_begin'),
              'TEST_END': physical('_end'), 'TEST_TABLE_PAGES':
              (symbols['__pi_init_idmap_pg_end']-symbols['__pi_init_idmap_pg_dir'])//4096}
    assert 0 < layout['TEST_TEXT'] < layout['TEST_INITDATA'] < layout['TEST_END'] < 0x10000000
    subprocess.run(command + [f'-D{name}={value}' for name,value in layout.items()],check=True)
    exact = subprocess.check_output([str(binary)],text=True)
    report = {'status': 'passed_sanitized_page_table_model', 'result': result.strip(),
              'target': args.target,
              'geometry': geometry,
              'exact_image_layout': layout, 'exact_layout_result': exact.strip(),
              'image_sha256': hashlib.sha256((out/'Image').read_bytes()).hexdigest(),
              'source_hashes': {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
                                [src/'map_range.c', src/'lya-idmap.h', test,
                                 ROOT/'scripts/ack_geometry.py', Path(__file__)]},
              'limitations': ['4 KiB descriptor model with compiled 39/48-bit geometry; does not execute MMU or firmware.']}
    target_report('idmap-host-tests', args.target).write_text(json.dumps(report,indent=2)+'\n')
    print(result,end='')
    print('EXACT_IMAGE_LAYOUT_PASS',layout)


if __name__ == '__main__':
    main()
