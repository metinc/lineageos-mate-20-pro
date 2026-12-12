/* Offline SELinux-only relabel/check. Never mounts or follows image symlinks. */
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <ext2fs/ext2fs.h>
#include <selinux/label.h>
#include <selinux/selinux.h>

static ext2_filsys fs;
static struct selabel_handle *labels;
static int apply;
static unsigned long checked, changed;

static void fail(const char *what, const char *path, long error) {
    fprintf(stderr, "%s: %s (%ld)\n", what, path, error);
    exit(1);
}
static void check(errcode_t error, const char *what, const char *path) {
    if (error) fail(what, path, error);
}
static void attr(struct ext2_xattr_handle *h, const char *key, void **value, size_t *size) {
    errcode_t e = ext2fs_xattr_get(h, key, value, size);
    if (e == EXT2_ET_EA_KEY_NOT_FOUND) { *value = NULL; *size = 0; }
    else check(e, "xattr_get", key);
}
static int same(const void *a, size_t na, const void *b, size_t nb) {
    return na == nb && (!na || memcmp(a, b, na) == 0);
}
static void visit(ext2_ino_t ino, const char *path) {
    struct ext2_inode before, after;
    struct ext2_xattr_handle *h;
    char *expected = NULL;
    void *old = NULL, *cap = NULL, *cap_after = NULL, *actual = NULL;
    size_t old_n = 0, cap_n = 0, cap_after_n = 0, actual_n = 0;
    check(ext2fs_read_inode(fs, ino, &before), "read_inode", path);
    if (selabel_lookup_raw(labels, &expected, path, before.i_mode))
        fail("missing file context", path, errno);
    check(ext2fs_xattrs_open(fs, ino, &h), "xattrs_open", path);
    check(ext2fs_xattrs_read(h), "xattrs_read", path);
    attr(h, "security.selinux", &old, &old_n);
    attr(h, "security.capability", &cap, &cap_n);
    int different = !same(old, old_n, expected, strlen(expected) + 1);
    if (different && !apply) fail("label mismatch", path, ino);
    if (different) {
        check(ext2fs_xattr_set(h, "security.selinux", expected, strlen(expected) + 1), "xattr_set", path);
        check(ext2fs_xattrs_write(h), "xattrs_write", path);
        changed++;
    }
    check(ext2fs_xattrs_close(&h), "xattrs_close", path);
    check(ext2fs_read_inode(fs, ino, &after), "readback_inode", path);
    /* Xattr blocks/pointers may change. Identity, access and file data must not. */
    if (before.i_mode != after.i_mode || before.i_uid != after.i_uid ||
        before.i_gid != after.i_gid || before.osd2.linux2.l_i_uid_high != after.osd2.linux2.l_i_uid_high ||
        before.osd2.linux2.l_i_gid_high != after.osd2.linux2.l_i_gid_high ||
        before.i_size != after.i_size || before.i_size_high != after.i_size_high ||
        before.i_mtime != after.i_mtime || before.i_flags != after.i_flags ||
        memcmp(before.i_block, after.i_block, sizeof before.i_block))
        fail("non-label inode metadata changed", path, ino);
    check(ext2fs_xattrs_open(fs, ino, &h), "readback_open", path);
    check(ext2fs_xattrs_read(h), "readback_read", path);
    attr(h, "security.selinux", &actual, &actual_n);
    attr(h, "security.capability", &cap_after, &cap_after_n);
    if (!same(actual, actual_n, expected, strlen(expected) + 1) ||
        !same(cap, cap_n, cap_after, cap_after_n)) fail("xattr readback mismatch", path, ino);
    check(ext2fs_xattrs_close(&h), "readback_close", path);
    printf("%u\t%o\t%u\t%u\t%s\t%s\t", ino, before.i_mode,
           inode_uid(before), inode_gid(before), path, expected);
    for (size_t i = 0; i < cap_n; i++) printf("%02x", ((unsigned char *)cap)[i]);
    putchar('\n');
    checked++;
    free(old); free(cap); free(cap_after); free(actual); freecon(expected);
}
static int walk(ext2_ino_t dir, int flags, struct ext2_dir_entry *de,
                int offset, int blocksize, char *buf, void *context) {
    (void)dir; (void)flags; (void)offset; (void)blocksize; (void)buf;
    const char *parent = context;
    int n = ext2fs_dirent_name_len(de);
    if (!de->inode || (n == 1 && de->name[0] == '.') ||
        (n == 2 && !memcmp(de->name, "..", 2))) return 0;
    char *path = NULL;
    if (asprintf(&path, "%s/%.*s", parent, n, de->name) < 0) exit(1);
    if (strchr(path, '\t') || strchr(path, '\n')) fail("unsupported filename", path, 0);
    visit(de->inode, path);
    struct ext2_inode inode;
    check(ext2fs_read_inode(fs, de->inode, &inode), "directory inode", path);
    if (S_ISDIR(inode.i_mode))
        check(ext2fs_dir_iterate2(fs, de->inode, 0, NULL, walk, path), "directory walk", path);
    free(path);
    return 0;
}
int main(int argc, char **argv) {
    if (argc != 4 || (strcmp(argv[1], "--apply") && strcmp(argv[1], "--check"))) {
        fprintf(stderr, "usage: %s --apply|--check IMAGE FILE_CONTEXTS\n", argv[0]); return 2;
    }
    apply = !strcmp(argv[1], "--apply");
    struct selinux_opt option = { SELABEL_OPT_PATH, argv[3] };
    labels = selabel_open(SELABEL_CTX_FILE, &option, 1);
    if (!labels) fail("selabel_open", argv[3], errno);
    check(ext2fs_open(argv[2], EXT2_FLAG_64BITS | (apply ? EXT2_FLAG_RW : 0), 0, 0,
                      unix_io_manager, &fs), "ext2fs_open", argv[2]);
    visit(EXT2_ROOT_INO, "/");
    check(ext2fs_dir_iterate2(fs, EXT2_ROOT_INO, 0, NULL, walk, ""), "root walk", "/");
    check(ext2fs_close(fs), "ext2fs_close", argv[2]);
    selabel_close(labels);
    fprintf(stderr, "ACK_EXT4_LABELS checked=%lu changed=%lu mode=%s\n", checked, changed, argv[1]);
    return 0;
}
