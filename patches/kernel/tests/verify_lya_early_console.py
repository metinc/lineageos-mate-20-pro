#!/usr/bin/env python3
"""Compile the actual diagnostic DT guard/ring writer against host stubs.

Exercises the captured DT, rejects changed layouts, and checks native ramoops
recovery order and page boundaries. Does not emulate ARM memory ordering/boot.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--source', type=Path, required=True)
p.add_argument('--dtb', type=Path, required=True)
p.add_argument('--report', type=Path, required=True)
a = p.parse_args()
s = (a.source / 'arch/arm64/kernel/lya_early_console.c').read_text()
s = s[s.index('#define LYA_CONSOLE_PHYS'):s.index('/* Not CON_BOOT:')]
prefix = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdbool.h>
#include <libfdt.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
typedef fdt32_t __be32;
#define __iomem
#define __init
#define be32_to_cpu fdt32_to_cpu
#define min_t(t,a,b) ((t)(a) < (t)(b) ? (t)(a) : (t)(b))
#define wmb() do {} while (0)
#define dsb(x) do {} while (0)
struct console {};
#define CONFIG_HUAWEI_LYA_EARLY_RAM_SERIAL "LYA-REFERENCE"
static const void *initial_boot_params;
static char boot_command_line[128] = "androidboot.serialno=LYA-REFERENCE ";
static const void *of_get_flat_dt_prop(unsigned long n, const char *name, int *len)
{ return fdt_getprop(initial_boot_params, n, name, len); }
static void writeb(uint8_t v, void *p) { memcpy(p, &v, 1); }
static void writel(uint32_t v, void *p) { memcpy(p, &v, 4); }
'''
suffix = r'''
static unsigned int checks;
static void reject(void *dt, int node, const char *prop, unsigned index, u32 value)
{
    int len;
    const fdt32_t *v = fdt_getprop(dt, node, prop, &len);
    fdt32_t copy[8];
    assert(v && len <= sizeof(copy) && index * 4 < len);
    memcpy(copy, v, len);
    copy[index] = cpu_to_fdt32(value);
    assert(fdt_setprop_inplace(dt, node, prop, copy, len) == 0);
    assert(!lya_layout_matches()); checks++;
}
int main(int argc, char **argv)
{
    assert(argc == 2);
    FILE *f = fopen(argv[1], "rb"); assert(f);
    fseek(f, 0, SEEK_END); long length = ftell(f); rewind(f);
    assert(length > 0 && length < 2*1024*1024);
    void *orig = malloc(length), *dt = malloc(length);
    assert(orig && dt && fread(orig, 1, length, f) == length); fclose(f);
    memcpy(dt, orig, length); initial_boot_params = dt;
    assert(lya_layout_matches()); checks++;
    strcpy(boot_command_line, "androidboot.serialno=WRONG ");
    assert(!lya_layout_matches()); checks++;
    strcpy(boot_command_line, "androidboot.serialno=LYA-REFERENCE ");
    int node = fdt_path_offset(dt, "/ramoops");
    const char *props[] = {"record-size", "console-size", "ftrace-size", "pmsg-size", "ecc-size", "memory-region"};
    for (unsigned i=0; i<sizeof(props)/sizeof(props[0]); i++) {
        memcpy(dt, orig, length);
        reject(dt, node, props[i], 0, 0x12345678);
    }
    memcpy(dt, orig, length);
    int len;
    const fdt32_t *ph = fdt_getprop(dt, node, "memory-region", &len);
    int region = fdt_node_offset_by_phandle(dt, fdt32_to_cpu(*ph));
    for (unsigned i=0; i<4; i++) {
        memcpy(dt, orig, length); reject(dt, region, "reg", i, 0x12345678);
    }
    int parent = fdt_path_offset(dt, "/reserved-memory");
    memcpy(dt, orig, length); reject(dt, parent, "#address-cells", 0, 1);
    memcpy(dt, orig, length); reject(dt, parent, "#size-cells", 0, 1);
    /* Missing and truncated properties must fail closed. */
    memcpy(dt, orig, length); assert(!fdt_nop_property(dt, node, "ecc-size"));
    assert(!lya_layout_matches()); checks++;
    memcpy(dt, orig, length); fdt32_t val=0;
    assert(!fdt_setprop(dt, node, "console-size", &val, sizeof(val)));
    assert(!lya_layout_matches()); checks++;

    u8 page[4096+32], expected[LYA_CAPACITY], actual[LYA_CAPACITY], input[16384];
    memset(page, 0xa5, sizeof(page)); lya_base=page+16;
    writel(LYA_RAM_SIG, lya_base); lya_start=lya_size=0;
    unsigned size=0, seed=173, rounds=2000;
    const unsigned edges[]={0,1,4083,4084,4085,16384,0};
    for (unsigned r=0; r<rounds; r++) {
        seed=seed*1664525+1013904223;
        unsigned n=r<7 ? edges[r] : seed%sizeof(input);
        for (unsigned j=0; j<n; j++) input[j]=(u8)(r*17+j*29);
        unsigned keep=n<LYA_CAPACITY ? n : LYA_CAPACITY;
        unsigned old=size<LYA_CAPACITY-keep ? size : LYA_CAPACITY-keep;
        memmove(expected, expected+size-old, old);
        memcpy(expected+old, input+n-keep, keep); size=old+keep;
        lya_write(NULL, (const char *)input, n);
        u32 sig, start, stored;
        memcpy(&sig, lya_base, 4); memcpy(&start, lya_base+4, 4); memcpy(&stored, lya_base+8, 4);
        assert(sig==LYA_RAM_SIG && stored==size && start<=stored && start<LYA_CAPACITY);
        /* Same recovery order as persistent_ram_save_old in this kernel. */
        memcpy(actual, lya_base+12+start, stored-start);
        memcpy(actual+stored-start, lya_base+12, start);
        assert(!memcmp(actual, expected, size));
        for (unsigned j=0;j<16;j++) assert(page[j]==0xa5 && page[4112+j]==0xa5);
    }
    printf("{\"dt_guard_cases\":%u,\"ring_writes\":%u,\"status\":\"passed\"}\n", checks, rounds);
    free(orig);free(dt);return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-early-console-') as d:
    d = Path(d)
    (d / 'test.c').write_text(prefix + s + suffix)
    subprocess.run(['cc', '-O2', '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                    str(d/'test.c'), '-lfdt', '-o', str(d/'test')], check=True)
    # LeakSanitizer cannot inspect processes inside the ptrace-based sandbox.
    # Keep address/undefined-behavior checks; all harness allocations are freed.
    out = subprocess.check_output([str(d/'test'), str(a.dtb.resolve())], text=True,
                                  env={**os.environ, 'ASAN_OPTIONS': 'detect_leaks=0'})
    report = json.loads(out)
    report.update(source=str(a.source), dtb=str(a.dtb),
                  limitations='Host stubs; ARM ordering, fixmap lifetime and phone boot require device verification')
    a.report.write_text(json.dumps(report, indent=2)+'\n')
    print(json.dumps(report, indent=2))
