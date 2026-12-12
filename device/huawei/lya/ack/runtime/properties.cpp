// SPDX-License-Identifier: Apache-2.0
// The storage implementation is compiled, unchanged, from this build's Bionic.
#include <stdio.h>
#include <string.h>
#include <sys/system_properties.h>
#include <unistd.h>
#include "system_properties/prop_area.h"

struct property { const char* name; const char* value; };
static const property properties[] = {
    {"ro.adb.secure", "1"}, {"ro.adb.secure.recovery", "1"},
    // Root privileges and RSA host authentication are independent adbd choices.
    {"ro.secure", "0"}, {"ro.debuggable", "1"}, {"service.adb.root", "1"},
    {"ro.boot.verifiedbootstate", "orange"},
    {"service.adb.tcp.port", "-1"}, {"persist.adb.tcp.port", "-1"},
    {"service.adb.listen_addrs", ""}, {"persist.adb.watchdog", "false"},
    {"persist.sys.test_harness", "false"}, {"ro.serialno", LYA_DIAGNOSTIC_SERIAL},
    {"ro.product.name", "lya_ack_diagnostic"}, {"ro.product.model", "Mate20Pro ACK diagnostic"},
    {"ro.product.device", "lya"}, {"ro.build.version.release", "ACK diagnostic"},
};

int lya_create_properties(const char* path) {
    if (getuid() || getgid()) return -1;
    bool xattr_failed = false;
    // ContextsPreSplit is a genuine read-only compatibility reader in Bionic.
    // The diagnostic kernel has no SELinux policy; no fake serialized contexts.
    prop_area* area = prop_area::map_prop_area_rw(path, nullptr, &xattr_failed);
    if (!area || xattr_failed) return -1;
    for (const auto& p : properties) {
        if (!area->add(p.name, strlen(p.name), p.value, strlen(p.value))) {
            prop_area::unmap_prop_area(&area);
            return -1;
        }
    }
    prop_area::unmap_prop_area(&area);
    return 0;
}

int lya_check_properties() {
    // These symbols resolve to the actual recovery libc, not our writer code.
    if (__system_properties_init()) return -1;
    for (const auto& p : properties) {
        char value[PROP_VALUE_MAX] = {};
        if (__system_property_get(p.name, value) != static_cast<int>(strlen(p.value)) ||
            strcmp(value, p.value) || !__system_property_find(p.name)) return -1;
    }
    return 0;
}

#ifdef LYA_PROPERTY_TEST
int main(int argc, char** argv) {
    if (argc == 3 && !strcmp(argv[1], "--create")) return lya_create_properties(argv[2]) ? 1 : 0;
    if (argc == 2 && !strcmp(argv[1], "--verify")) {
        if (lya_check_properties()) return 1;
        puts("LYA_PROPERTIES_ACTUAL_RECOVERY_LIBC_OK auth=1 recovery_auth=1 explicit_root=1");
        return 0;
    }
    return 2;
}
#endif
