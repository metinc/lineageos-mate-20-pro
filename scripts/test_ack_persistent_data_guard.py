#!/usr/bin/env python3
"""Execute the actual native handoff guard against positive/negative sysfs states."""
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = r'''
#include <dirent.h>
#include <cstring>
#include <cstdio>
#include <map>
#include <string>
#include <cassert>
static std::map<std::string, std::string> files;
static int cursor;
static bool handoff_read_equals(const char* p, const char* v) {
    auto it = files.find(p); return it != files.end() && it->second == v;
}
static DIR* mock_opendir(const char*) { cursor = 0; return reinterpret_cast<DIR*>(1); }
static dirent* mock_readdir(DIR*) {
    static const char* names[] = {"sdd", "sdd40", "sdd42", "sdd67", "sda", "loop2"};
    static dirent entry;
    if (cursor == 6) return nullptr;
    strcpy(entry.d_name, names[cursor++]); return &entry;
}
static int mock_closedir(DIR*) { return 0; }
#define opendir mock_opendir
#define readdir mock_readdir
#define closedir mock_closedir
#include "persistent-data.h"
int main() {
    files = {{"/sys/class/block/sdd/ro", "0"}, {"/sys/class/block/sdd67/ro", "0"},
        {"/sys/class/block/sdd67/partition", "67"}, {"/sys/class/block/loop2/ro", "0"},
        {"/sys/class/block/loop2/size", "8388608"},
        {"/sys/class/block/loop2/loop/backing_file", "/mnt/lya-a17-stage/unencrypted/lya-ack/userdata.img"},
        {"/sys/class/block/sdd40/ro", "1"}, {"/sys/class/block/sdd42/ro", "1"},
        {"/sys/class/block/sda/ro", "1"}};
    auto baseline = files;
    assert(lya_persistent_data_ready(false));
    assert(!lya_persistent_data_ready(true));
    for (auto item : baseline) {
        files = baseline; files.erase(item.first);
        assert(!lya_persistent_data_ready(false));
        files = baseline; files[item.first] = "WRONG";
        assert(!lya_persistent_data_ready(false));
    }
    files = baseline;
    files["/sys/class/block/loop2/loop/backing_file"] = "/unencrypted/lya-ack/userdata.img";
    assert(lya_persistent_data_ready(true));
    assert(!lya_persistent_data_ready(false));
    puts("PASS persistent-data guard: valid attached/detached and 20 rejected states");
}
'''

with tempfile.TemporaryDirectory(prefix='lya-data-guard-') as directory:
    out = Path(directory)
    (out / 'test.cpp').write_text(SOURCE)
    subprocess.run(['c++', '-std=c++17', '-Wall', '-Wextra', '-Werror',
        '-I', str(ROOT / 'device/huawei/lya/ack/android-init'),
        str(out / 'test.cpp'), '-o', str(out / 'test')], check=True)
    subprocess.run([str(out / 'test')], check=True)
