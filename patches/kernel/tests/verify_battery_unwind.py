#!/usr/bin/env python3
"""Fault-inject the actual modern registration/unwind slices of Huawei BCI.

This host harness validates only error-path resource ownership, not hardware.
Run against the patched experimental source; no device or kernel changes.
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[3]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "work/kernel-experimental/kernel/source")
    parser.add_argument("--output", type=Path, default=ROOT / "work/kernel-experimental/battery-unwind-test")
    args = parser.parse_args()
    source = args.source / "drivers/power/hisi/hisi_bci_battery.c"
    text = source.read_text()
    registration = text.split("#else\n\tdi->bat = power_supply_register", 1)[1].split("#endif", 1)[0]
    registration = "\tdi->bat = power_supply_register" + registration
    unwind = text.split("#else\nbat_google_failed:", 1)[1].split("\nstatic int hisi_bci_battery_remove", 1)[0]
    unwind = "bat_google_failed:" + unwind.replace("#endif\n", "", 1)
    prefix = r"""
#include <assert.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
struct power_supply { int id; } supplies[6];
struct hisi_bci_device_info {
    struct power_supply *bat, *usb, *ac, *wireless, *bk_bat, *bat_google;
};
static struct hisi_bci_device_info *g_hisi_bci_dev;
static int google_battery_node, attempted, fail_at, live, unregistered;
static struct power_supply *register_next(void) {
    int n = attempted++;
    if (n == fail_at) return (struct power_supply *)(intptr_t)(-100 - n);
    assert(live == n);
    live++;
    return &supplies[n];
}
static void power_supply_unregister(struct power_supply *s) {
    assert(live > 0 && s == &supplies[live - 1]);
    --live;
    ++unregistered;
}
#define power_supply_register(...) register_next()
#define IS_ERR(p) ((intptr_t)(p) < 0)
#define PTR_ERR(p) ((int)(intptr_t)(p))
#define bci_debug(...) ((void)0)
#define wake_lock_destroy(...) ((void)0)
#define platform_set_drvdata(...) ((void)0)
#define kfree free
static int exercise(void) {
    struct hisi_bci_device_info *di = calloc(1, sizeof(*di));
    int ret = 0;
    assert(di);
    g_hisi_bci_dev = di;
"""
    success = r"""
    /* End of extracted registration: the real success path starts work later. */
    free(di);
    g_hisi_bci_dev = NULL;
    return 0;
"""
    main_c = r"""
int main(void) {
    int cases = 0;
    for (google_battery_node = 0; google_battery_node <= 1; google_battery_node++) {
        int count = 5 + google_battery_node;
        for (fail_at = 0; fail_at < count; fail_at++) {
            attempted = live = unregistered = 0;
            int result = exercise();
            assert(result == -100 - fail_at);
            assert(attempted == fail_at + 1);
            assert(unregistered == fail_at && live == 0);
            assert(g_hisi_bci_dev == NULL);
            cases++;
        }
        fail_at = -1;
        attempted = live = unregistered = 0;
        assert(exercise() == 0);
        assert(attempted == count && live == count && unregistered == 0);
        cases++;
    }
    printf("%d cases passed (11 registration failures, 2 successes)\n", cases);
    return 0;
}
"""
    args.output.mkdir(parents=True, exist_ok=True)
    harness = args.output / "battery-unwind.c"
    harness.write_text(prefix + registration + success + unwind + main_c)
    binary = args.output / "battery-unwind"
    command = ["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-O2", str(harness), "-o", str(binary)]
    subprocess.run(command, check=True)
    result = subprocess.run([str(binary)], check=True, capture_output=True, text=True)
    report = {"source": str(source.resolve()), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
              "harness_sha256": hashlib.sha256(harness.read_bytes()).hexdigest(), "compile_argv": command,
              "exit_code": result.returncode, "output": result.stdout.strip(), "phone_operations": 0,
              "hardware_validated": False}
    (args.output / "result.json").write_text(json.dumps(report, indent=2) + "\n")
    print(result.stdout.strip())


if __name__ == "__main__":
    main()
