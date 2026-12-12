#!/usr/bin/env python3
"""Exercise the actual setup branch and upstream FDT-copy helpers with a RAM model."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / 'work/kernel-ack-6.18/ufs-kernel'
OUT = ROOT / 'work/kernel-ack-6.18/ufs-port/dt-lifetime-tests'


def function(text, signature):
    start = text.index(signature)
    brace = text.index('{', start)
    depth = 1
    end = brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[start:end]


def main():
    setup = SOURCE / 'arch/arm64/kernel/setup.c'
    fdt = SOURCE / 'drivers/of/fdt.c'
    text = setup.read_text()
    start = text.index('\tif (acpi_disabled)', text.index('acpi_boot_table_init();'))
    branch = text[start:text.index('\n\tbootmem_init();', start)]
    assert 'unflatten_and_copy_device_tree();' in branch
    helpers = '\n'.join(function(fdt.read_text(), name) for name in [
        'static void *__init copy_device_tree(',
        'void __init unflatten_and_copy_device_tree('])
    program = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define __init
#define FDT_V17_SIZE 40
#define roundup_pow_of_two(x) 64
#define IS_ENABLED(x) (x)
static bool CONFIG_HUAWEI_LYA_DIAG, acpi_disabled;
static unsigned char original[64];
static void *initial_boot_params, *allocated;
static const char *live_name;
static unsigned int copies, unflattens;
static int fdt_totalsize(void *p) { assert(p == original); return sizeof(original); }
static void *early_init_dt_alloc_memory_arch(size_t n, size_t alignment) {
    assert(n == sizeof(original) && alignment == 64);
    copies++; allocated = malloc(n); assert(allocated); return allocated;
}
static void unflatten_device_tree(void) {
    unflattens++; live_name = (const char *)initial_boot_params + 16;
}
'''
    program += helpers + '\nstatic void setup_branch(void) {\n' + branch + '\n}\n'
    program += r'''
static void reset(void) {
    free(allocated); allocated = NULL;
    memset(original, 0, sizeof(original)); memcpy(original + 16, "ldo23", 6);
    initial_boot_params = original; live_name = NULL; copies = unflattens = 0;
}
int main(void) {
    /* Reproduce why direct unflattening fails when its init backing is freed. */
    reset(); unflatten_device_tree(); memset(original, 0xcc, sizeof(original));
    assert(memcmp(live_name, "ldo23", 6) != 0);
    reset(); CONFIG_HUAWEI_LYA_DIAG = true; acpi_disabled = true; setup_branch();
    assert(copies == 1 && unflattens == 1 && initial_boot_params != original);
    memset(original, 0xcc, sizeof(original)); assert(!strcmp(live_name, "ldo23"));
    reset(); CONFIG_HUAWEI_LYA_DIAG = false; acpi_disabled = true; setup_branch();
    assert(!copies && unflattens == 1 && initial_boot_params == original);
    assert(!strcmp(live_name, "ldo23")); /* Firmware backing is not init memory. */
    reset(); CONFIG_HUAWEI_LYA_DIAG = true; acpi_disabled = false; setup_branch();
    assert(!copies && !unflattens);
    reset(); puts("BUILTIN_DT_LIFETIME_PASS old failure reproduced; copy survives init poison; firmware/ACPI paths preserved");
}
'''
    OUT.mkdir(parents=True, exist_ok=True)
    test = OUT / 'test.c'
    test.write_text(program)
    exe = OUT / 'test'
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-fsanitize=address,undefined', str(test), '-o', str(exe)], check=True)
    result = subprocess.check_output([str(exe)], text=True,
                                     env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})
    inputs = [setup, fdt, Path(__file__),
              ROOT / 'device/huawei/lya/ack/ufs/0002-copy-built-in-device-tree.patch']
    report = dict(status='actual_setup_and_copy_helpers_host_test_passed', stdout=result,
                  inputs={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in inputs}, hardware_retest_passed=False,
                  limits=['FDT allocation/unflattening are modeled; actual setup branch and copy helpers are extracted.',
                          'The corrected kernel still requires a hardware boot and post-init property checks.'])
    (ROOT / 'reports/kernel-ack-built-in-dt-lifetime-tests.json').write_text(json.dumps(report, indent=2) + '\n')
    print(result, end='')


if __name__ == '__main__':
    main()
