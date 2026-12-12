#!/usr/bin/env python3
"""Exercise the two maintained DRM-name selectors against mock card nodes."""
import pathlib
import subprocess
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]


def function(path, signature):
    text = (ROOT / path).read_text()
    start = text.index(signature)
    brace = text.index('{', start)
    depth = 1
    pos = brace + 1
    while depth:
        depth += (text[pos] == '{') - (text[pos] == '}')
        pos += 1
    return text[start:pos]


allocator = function('work/android/external/minigbm/cros_gralloc/cros_gralloc_driver.cc',
                     'static struct driver *init_try_named_card(')
composer = function('work/android/external/drm_hwcomposer/drm/ResourceManager.cpp',
                    'static bool MatchesDrmDriver(')
prelude = r'''
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <map>
#include <set>
#include <cstdint>
struct drmVersion { const char *name; };
using drmVersionPtr = drmVersion *;
struct driver { int fd; };
static std::map<int, const char *> cards;
static std::set<int> open_fds;
static std::set<int> failed_create;
static int create_calls;
static int fake_open(const char *path, int) {
    int n = -1;
    if (sscanf(path, "/dev/dri/card%d", &n) != 1 || !cards.count(n)) return -1;
    open_fds.insert(n + 10); return n + 10;
}
static int fake_close(int fd) { assert(open_fds.erase(fd)); return 0; }
static drmVersionPtr drmGetVersion(int fd) {
    auto it = cards.find(fd - 10);
    if (it == cards.end() || !it->second) return nullptr;
    return new drmVersion{it->second};
}
static void drmFreeVersion(drmVersionPtr v) { delete v; }
static driver *drv_create(int fd, void *) {
    ++create_calls;
    if (failed_create.count(fd - 10)) return nullptr;
    return new driver{fd};
}
#define open fake_open
#define close fake_close
#define DRM_DIR_NAME "/dev/dri"
#define DRM_CARD_NODE_START 0
#define DRM_NUM_NODES 63
#define ALOGE(...) ((void)0)
'''
postlude = r'''
int main() {
    cards = {{0, "panfrost"}, {2, "lya-boot-display"}};
    assert(MatchesDrmDriver("/dev/dri/card0", ""));
    assert(!MatchesDrmDriver("/dev/dri/card0", "lya-boot-display"));
    assert(MatchesDrmDriver("/dev/dri/card2", "lya-boot-display"));
    assert(!MatchesDrmDriver("/dev/dri/card1", "lya-boot-display"));
    assert(open_fds.empty());
    driver *d = init_try_named_card("lya-boot-display");
    assert(d && d->fd == 12 && create_calls == 1);
    assert(open_fds == std::set<int>{12});
    fake_close(d->fd); delete d;
    failed_create.insert(2);
    assert(!init_try_named_card("lya-boot-display"));
    assert(open_fds.empty());
    assert(!init_try_named_card("missing"));
    assert(open_fds.empty());
    cards = {{0, nullptr}, {1, "panfrost"}, {4, "lya-boot-display"}};
    failed_create.clear();
    d = init_try_named_card("lya-boot-display");
    assert(d && d->fd == 14);
    fake_close(d->fd); delete d;
    assert(open_fds.empty());
    puts("DRM selector: exact driver, numbering gaps, failed allocation and fd cleanup passed");
}
'''
with tempfile.TemporaryDirectory(prefix='lya-drm-select-') as tmp:
    source = pathlib.Path(tmp) / 'test.cc'
    binary = pathlib.Path(tmp) / 'test'
    source.write_text(prelude + allocator + '\n' + composer + postlude)
    subprocess.run(['c++', '-std=c++17', '-Wall', '-Wextra', '-Werror', str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
