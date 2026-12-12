// SPDX-License-Identifier: Apache-2.0
// Included after handoff_read_equals. Only the containing userdata partition
// and its parent disk may be writable; all other UFS nodes must remain RO.+#include <dirent.h>
static bool lya_persistent_data_ready(bool detached) {
    if (!handoff_read_equals("/sys/class/block/sdd/ro", "0") ||
        !handoff_read_equals("/sys/class/block/sdd67/ro", "0") ||
        !handoff_read_equals("/sys/class/block/sdd67/partition", "67") ||
        !handoff_read_equals("/sys/class/block/loop2/ro", "0") ||
        !handoff_read_equals("/sys/class/block/loop2/size", "8388608") ||
        !handoff_read_equals("/sys/class/block/loop2/loop/backing_file",
            detached ? "/unencrypted/lya-ack/userdata.img" :
            "/mnt/lya-a17-stage/unencrypted/lya-ack/userdata.img")) return false;
    DIR* dir = opendir("/sys/class/block");
    if (!dir) return false;
    bool valid = true;
    unsigned checked = 0;
    while (dirent* entry = readdir(dir)) {
        const char* name = entry->d_name;
        if (strncmp(name, "sd", 2) || !strcmp(name, "sdd") || !strcmp(name, "sdd67")) continue;
        char path[320];
        int n = snprintf(path, sizeof(path), "/sys/class/block/%s/ro", name);
        if (n < 0 || static_cast<size_t>(n) >= sizeof(path) ||
            !handoff_read_equals(path, "1")) { valid = false; break; }
        ++checked;
    }
    closedir(dir);
    return valid && checked >= 2;
}
