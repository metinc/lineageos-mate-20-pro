#!/usr/bin/env python3
"""Compile the unchanged USB audit driver against bounded host MMIO/DT mocks.

This checks read addresses, guard failures, malformed DT resources, allocation
errors and disappearing clocks without accessing a device. It is not an ACK
build or proof that a physical register is accessible; source review and the
separate kernel build remain necessary.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile


MOCK_HEADER = r"""
#ifndef LYA_AUDIT_MOCK_H
#define LYA_AUDIT_MOCK_H
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <errno.h>
typedef uint32_t u32;
typedef uint16_t u16;
typedef uint64_t resource_size_t;
#define __iomem
#define BIT(n) (1U << (n))
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define IORESOURCE_MEM 0x200
#define ERR_PTR(n) ((void *)(intptr_t)(n))
#define PTR_ERR(p) ((intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define MODULE_DEVICE_TABLE(a, b)
#define MODULE_DESCRIPTION(s)
#define MODULE_LICENSE(s)
#define module_platform_driver(d) \
    static void *const registered_driver __attribute__((used)) = &(d)
struct resource { resource_size_t start, end; unsigned flags; };
struct device_node {
    struct resource res;
    bool present, malformed, big_endian, width_present, width_bad;
    u32 width;
    int address_error, references;
};
struct device { struct device_node *of_node; };
struct platform_device { struct device dev; };
struct of_device_id { const char *compatible; };
struct platform_driver {
    int (*probe)(struct platform_device *);
    struct { const char *name; const struct of_device_id *of_match_table; } driver;
};
static const uint64_t physical[4] = {
    0xfff35000ULL, 0xfff0a000ULL, 0xe8a09000ULL, 0xff200000ULL
};
static const char *properties[4] = {
    "hisilicon,pericrg-syscon", "hisilicon,sctrl-syscon",
    "hisilicon,pctrl-syscon", "hisilicon,usb-misc-syscon"
};
static const unsigned allowed[4][12] = {
    { 0x008, 0x00c, 0x048, 0x04c, 0x098, 0x0ac, 0x14c, 0x404 },
    { 0x008, 0x1b8, 0x1bc, 0x264, 0x43c, 0x600, 0x604, 0x608, 0x60c, 0x618 },
    { 0x010, 0x064 },
    { 0x000, 0x004, 0x050, 0x054, 0x05c, 0x07c, 0x0a0, 0x200, 0x210, 0x214, 0x240 }
};
static const unsigned allowed_count[4] = { 8, 10, 2, 11 };
static struct device_node root, nodes[4];
static uint32_t mmio[4][1024], before[4][1024];
static bool machine_ok;
static int map_failure;
static unsigned map_calls, read_calls, misc_reads, change_after;
static unsigned read_region[128], read_offset[128];

static unsigned resource_type(const struct resource *r) { return r->flags; }
static resource_size_t resource_size(const struct resource *r) {
    return r->end - r->start + 1;
}
static bool of_machine_is_compatible(const char *s) {
    assert(!strcmp(s, "huawei,lya"));
    return machine_ok;
}
static const void *of_find_property(struct device_node *np, const char *p, void *n) {
    (void)n;
    if (np == &root) {
        for (unsigned i = 0; i < 4; i++)
            if (!strcmp(p, properties[i])) return nodes[i].present ? &nodes[i] : NULL;
        abort();
    }
    if (!strcmp(p, "reg-io-width")) return np->width_present ? np : NULL;
    abort();
}
static struct device_node *of_parse_phandle(struct device_node *np, const char *p, int index) {
    assert(np == &root && index == 0);
    for (unsigned i = 0; i < 4; i++) if (!strcmp(p, properties[i])) {
        if (!nodes[i].present || nodes[i].malformed) return NULL;
        nodes[i].references++;
        return &nodes[i];
    }
    abort();
}
static int of_address_to_resource(struct device_node *np, int index, struct resource *r) {
    assert(index == 0);
    *r = np->res;
    return np->address_error;
}
static bool of_property_read_bool(struct device_node *np, const char *p) {
    assert(!strcmp(p, "big-endian"));
    return np->big_endian;
}
static int of_property_read_u32(struct device_node *np, const char *p, u32 *v) {
    assert(!strcmp(p, "reg-io-width"));
    *v = np->width;
    return np->width_bad ? -EINVAL : 0;
}
static void of_node_put(struct device_node *np) {
    assert(np && np->references == 1);
    np->references--;
}
static void *devm_ioremap(struct device *dev, resource_size_t base, resource_size_t size) {
    (void)dev;
    assert(size == 4096);
    for (unsigned i = 0; i < 4; i++) if (base == physical[i]) {
        map_calls++;
        return (int)i == map_failure ? NULL : mmio[i];
    }
    abort();
}
static u32 readl(const void *p) {
    uintptr_t address = (uintptr_t)p;
    for (unsigned region = 0; region < 4; region++) {
        uintptr_t base = (uintptr_t)mmio[region];
        if (address < base || address >= base + sizeof(mmio[region])) continue;
        unsigned offset = address - base;
        bool found = false;
        for (unsigned i = 0; i < allowed_count[region]; i++)
            found |= offset == allowed[region][i];
        assert(found && !(offset & 3) && read_calls < ARRAY_SIZE(read_region));
        if (region == 3) {
            assert(read_calls >= 3);
            assert(read_region[read_calls - 3] == 0 && read_offset[read_calls - 3] == 0x00c);
            assert(read_region[read_calls - 2] == 0 && read_offset[read_calls - 2] == 0x04c);
            assert(read_region[read_calls - 1] == 0 && read_offset[read_calls - 1] == 0x098);
            assert(mmio[0][3] & (1U << 25));
            assert((mmio[0][19] & 3) == 3);
            assert(!(mmio[0][38] & 0xc0));
            assert(offset == allowed[3][misc_reads]);
            misc_reads++;
        }
        read_region[read_calls] = region;
        read_offset[read_calls++] = offset;
        u32 value = mmio[region][offset / 4];
        if (region == 3 && change_after && misc_reads == change_after)
            mmio[0][38] |= 0x80; /* Simulated firmware resetting misc. */
        return value;
    }
    abort();
}
static void dev_info(struct device *dev, const char *format, ...) {
    char message[256];
    va_list ap;
    (void)dev;
    va_start(ap, format);
    assert(vsnprintf(message, sizeof(message), format, ap) < (int)sizeof(message));
    va_end(ap);
    assert(!strncmp(message, "LYA_USB_STATE ", 14));
}
static int dev_err_probe(struct device *dev, int error, const char *message) {
    (void)dev; (void)message;
    return error;
}
#endif
"""

TEST_BODY = r"""
static void setup(unsigned mask, uint32_t seed) {
    memset(nodes, 0, sizeof(nodes));
    for (unsigned i = 0; i < 4; i++) {
        nodes[i].present = true;
        nodes[i].res = (struct resource){ physical[i], physical[i] + 4095, IORESOURCE_MEM };
        nodes[i].width = 4;
        for (unsigned j = 0; j < 1024; j++) {
            seed = seed * 1664525U + 1013904223U;
            mmio[i][j] = seed;
        }
    }
    mmio[0][3] = (mmio[0][3] & ~(1U << 25)) | ((mask & 1) ? (1U << 25) : 0);
    mmio[0][19] = (mmio[0][19] & ~3U) | ((mask & 2) ? 1 : 0) | ((mask & 4) ? 2 : 0);
    mmio[0][38] = (mmio[0][38] & ~0xc0U) | ((mask & 8) ? 0x40 : 0) | ((mask & 16) ? 0x80 : 0);
    memcpy(before, mmio, sizeof(mmio));
    machine_ok = true;
    map_failure = -1;
    map_calls = read_calls = misc_reads = change_after = 0;
}
static void check_probe(int expected, unsigned expected_misc) {
    struct platform_device pdev = { .dev = { .of_node = &root } };
    assert(lya_usb_state_audit_probe(&pdev) == expected);
    assert(misc_reads == expected_misc);
    for (unsigned i = 0; i < 4; i++) assert(!nodes[i].references);
    if (!change_after) assert(!memcmp(before, mmio, sizeof(mmio)));
    if (expected) assert(read_calls == 0);
}
int main(void) {
    unsigned guard_cases = 0, probe_cases = 0;
    for (unsigned noise = 0; noise < 257; noise++) for (unsigned mask = 0; mask < 32; mask++) {
        struct lya_usb_audit_access state;
        setup(mask, 0x1279a5c3 + noise);
        assert(lya_usb_audit_misc_accessible(mmio[0], &state) == (mask == 7));
        assert(read_calls == 3 && !misc_reads);
        assert(state.perstat0 == mmio[0][3] && state.perstat4 == mmio[0][19]);
        assert(state.perrststat4 == mmio[0][38]);
        assert(!memcmp(before, mmio, sizeof(mmio)));
        guard_cases++;
    }
    for (unsigned mask = 0; mask < 32; mask++) {
        setup(mask, 0xf4829b4a);
        check_probe(0, mask == 7 ? 11 : 0);
        probe_cases++;
    }
    for (unsigned i = 0; i < 4; i++) {
        setup(7, 0); nodes[i].present = false;
        check_probe(i == 3 ? 0 : -EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].malformed = true;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].address_error = -ENXIO;
        check_probe(-ENXIO, 0); probe_cases++;
        setup(7, 0); nodes[i].res.start += 4; nodes[i].res.end += 4;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].res.end--;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].res.end++;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].res.flags = 0x100;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].big_endian = true;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].width_present = true; nodes[i].width = 2;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].width_present = true; nodes[i].width_bad = true;
        check_probe(-EINVAL, 0); probe_cases++;
        setup(7, 0); nodes[i].width_present = true;
        check_probe(0, 11); probe_cases++;
        setup(7, 0); map_failure = i;
        check_probe(-ENOMEM, 0); probe_cases++;
    }
    for (unsigned n = 1; n < 11; n++) {
        setup(7, 0); change_after = n;
        check_probe(0, n); probe_cases++;
        before[0][38] |= 0x80; /* Only our injected reset may change. */
        assert(!memcmp(before, mmio, sizeof(mmio)));
    }
    setup(7, 0); machine_ok = false;
    check_probe(-ENODEV, 0); assert(map_calls == 0); probe_cases++;
    printf("{\"guard_cases\":%u,\"full_driver_probe_cases\":%u}\n", guard_cases, probe_cases);
    return 0;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", default="cc")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    source = Path(__file__).resolve().with_name("lya-usb-clocks.c")
    text = source.read_text()
    code = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    forbidden = re.compile(
        r"\b(?:write[lwbq]|__raw_write[lwbq]|iowrite\w*|memcpy_toio|"
        r"regmap_write|regmap_update_bits|clk_get|devm_clk_get|"
        r"clk_prepare_enable|regulator_get|regulator_enable|"
        r"reset_control_deassert|syscon_node_to_regmap|"
        r"syscon_regmap_lookup_by_phandle|asm|__asm__)\s*\("
    )
    if forbidden.search(code):
        raise RuntimeError("Unexpected mutating/provider/assembly operation")
    with tempfile.TemporaryDirectory(prefix="lya-usb-audit-") as directory:
        temp = Path(directory)
        linux = temp / "linux"
        linux.mkdir()
        (linux / "mock-common.h").write_text(MOCK_HEADER)
        for header in re.findall(r"#include <linux/([^>]+)>", text):
            target = linux / header
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text('#include "mock-common.h"\n')
        fixture = temp / "test.c"
        fixture.write_text('#include ' + json.dumps(str(source)) + '\n' + TEST_BODY)
        binary = temp / "test"
        subprocess.run(
            [args.cc, "-std=gnu11", "-Wall", "-Wextra", "-Werror", "-I", str(temp),
             str(fixture), "-o", str(binary)], check=True
        )
        result = subprocess.run([str(binary)], capture_output=True, text=True, check=True)
    counts = json.loads(result.stdout)
    report = {
        "status": "passed_full_source_mock_audit",
        "driver_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "test_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        **counts,
        "exact_mmio_read_allowlist_checked": True,
        "each_misc_access_immediately_preceded_by_guard_reads": True,
        "mmio_unchanged_except_explicit_test_injection": True,
        "mapping_and_reference_failure_paths_checked": True,
        "scope": "Unmodified full driver compiled against host mocks; not a kernel build or hardware result.",
    }
    output = json.dumps(report, indent=2) + "\n"
    if args.report:
        args.report.write_text(output)
    print(output, end="")


if __name__ == "__main__":
    main()
