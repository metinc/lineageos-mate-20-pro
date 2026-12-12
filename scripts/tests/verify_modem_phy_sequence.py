#!/usr/bin/env python3
"""Exercise the actual loader orchestration with fault-injected firmware calls.

This checks ordering/error handling, not TrustZone's closed-source verifier.
Compare the compiled firmware tables with the working stock module as well.
"""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / 'work/kernel-screen-log/kernel/source/drivers/hisi/modem/drv/loadm/load_image.c'
BEFORE = ROOT / 'work/kernel-modem-load/before-dsp/load_image.c'
STOCK = ROOT / 'work/kernel-boot-test/stock-modules/balong_modem.ko'

PREFIX = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint32_t u32;
enum {MODEM=0, DSP=1, DSP_COLD_PATCH=12, MODEM_COLD_PATCH=11, MODEM_CERT=13,
      DSP_PATCH=2, CCORE_PATCH=0};
static int load_proc_lock, g_cold_patch_info;
static int held, closed, dsp, dt, modem, cert, fail_image=-1, recorded=-1;
static int nv_error, dt_error, cert_error;
static void mutex_lock(int *p) {(void)p; assert(!held); held=1;}
static void mutex_unlock(int *p) {(void)p; assert(held); held=0;}
static int TEEK_init(void) {return 0;}
static void TEEK_uninit(void) {closed++;}
static int ccpu_reset(int image) {assert(image==MODEM);return 0;}
static int bsp_nvm_mreset_load(void) {return nv_error;}
static u32 bsp_get_slice_value(void) {return 1;}
static int bsp_nvem_cold_patch_read(int *p) {(void)p;return 0;}
static int bsp_nvem_cold_patch_write(int *p) {(void)p;return 0;}
#define memset_s(p,n,v,m) memset(p,v,m)
#define sec_print_err(...) ((void)0)
#define KERN_INFO ""
#define printk(...) ((void)0)
static void load_modem_cold_patch_image(int image) {
    assert(held); assert(image==DSP_COLD_PATCH || image==MODEM_COLD_PATCH);
}
static void update_modem_cold_patch_status(int patch) {
    assert(patch==DSP_PATCH || patch==CCORE_PATCH);
}
static void record_cold_patch_splicing_ret_val(int patch,int error) {
    assert(error==-77 || error==-235); recorded=patch;
}
static int load_image(int image,int addr,int size) {
    assert(held && addr==0 && size==0);
    if(image==DSP) {assert(!dt && !modem); dsp++;}
    else if(image==MODEM) {assert(dt==1); modem++; if(!dsp)return -235;}
    else if(image==MODEM_CERT) {cert++;if(cert_error)return cert_error;}
    else assert(0);
    return image==fail_image ? -77 : 0;
}
static int load_and_verify_dtb_data(void) {assert(!modem);dt++;return dt_error;}
'''
SUFFIX = r'''
int main(int argc,char **argv) {
    assert(argc==2);
    if(!strcmp(argv[1],"dsp-failure"))fail_image=DSP;
    if(!strcmp(argv[1],"modem-failure"))fail_image=MODEM;
    if(!strcmp(argv[1],"dt-failure"))dt_error=-88;
    if(!strcmp(argv[1],"nv-failure"))nv_error=-99;
    if(!strcmp(argv[1],"optional-cert"))cert_error=-1;
    int ret=bsp_load_modem_images();
    assert(!held && closed==1);
    if(!strcmp(argv[1],"before")) {assert(ret==-235 && !dsp && modem==1);}
    else if(fail_image==DSP) {assert(ret==-77 && dsp==1 && !dt && !modem && recorded==DSP_PATCH);}
    else if(fail_image==MODEM) {assert(ret==-77 && dsp==1 && dt==1 && modem==1 && recorded==CCORE_PATCH);}
    else if(dt_error) {assert(ret==-88 && dsp==1 && !modem && !cert);}
    else if(nv_error) {assert(ret==-99 && !dsp && !dt && !modem);}
    else {assert(!ret && dsp==1 && dt==1 && modem==1 && cert==1);}
    printf("%s passed\n",argv[1]);return 0;
}
'''


def tables(path):
    result = {}
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        symbols = elf.get_section_by_name('.symtab')
        for name in ('modem_images_root', 'modem_images_vendor'):
            symbol = symbols.get_symbol_by_name(name)[0]
            data = elf.get_section(symbol['st_shndx']).data()
            data = data[symbol['st_value']:symbol['st_value']+symbol['st_size']]
            rows = [struct.unpack_from('<III', data, i) for i in range(0, len(data), 32)]
            assert len({row[0] for row in rows}) == len(rows)
            result[name] = {row[0]: row[1:] for row in rows}
    return result


def main():
    tested = []
    with tempfile.TemporaryDirectory(prefix='modem-phy-test-') as directory:
        directory = Path(directory)
        for source, cases in [(BEFORE, ['before']), (SOURCE, ['success', 'dsp-failure',
                                'modem-failure', 'dt-failure', 'nv-failure', 'optional-cert'])]:
            text = source.read_text(encoding='latin1')
            start = text.index('int bsp_load_modem_images(void)')
            end = text.index('\n}\n', start)+3
            unit = directory / 'test.c'
            unit.write_text(PREFIX + text[start:end] + SUFFIX)
            binary = directory / 'test'
            subprocess.run(['cc', '-O1', '-g', '-fsanitize=address,undefined', '-fno-pie',
                            '-no-pie', str(unit), '-o', str(binary)], check=True)
            for case in cases:
                # This harness allocates no heap memory; LSan cannot run under
                # the workspace sandbox's ptrace. Keep ASan and UBSan enabled.
                run = subprocess.run([str(binary), case], text=True, capture_output=True,
                                     env={**os.environ, 'ASAN_OPTIONS':'detect_leaks=0'})
                assert run.returncode == 0, run.stdout+run.stderr
                tested.append({'case':case, 'result':run.stdout.strip()})
    candidates = list((ROOT/'work/kernel-modem-load/staging').rglob('balong_modem.ko'))
    assert len(candidates) == 1
    expected, actual = tables(STOCK), tables(candidates[0])
    assert expected == actual, (expected, actual)
    assert actual['modem_images_vendor'][1] == (0x29b00000, 0x800000)
    report = {'status':'firmware_sequence_and_table_checks_passed', 'tests':tested,
              'source_sha256':hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
              'stock_module_sha256':hashlib.sha256(STOCK.read_bytes()).hexdigest(),
              'candidate_module_sha256':hashlib.sha256(candidates[0].read_bytes()).hexdigest(),
              'firmware_tables_match_stock_by_image_id':True,
              'dsp_address':'0x29b00000', 'dsp_region_size':'0x800000',
              'limitations':['Calls into TrustZone are simulated; physical verification remains required.']}
    (ROOT/'reports/kernel-modem-phy-host-tests.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    main()
