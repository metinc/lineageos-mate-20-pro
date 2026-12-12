// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>

#define LOOKUP_NO_SYMLINKS 1
#define O_RDONLY 0
#define O_LARGEFILE 1
#define LOADM_FILE_NAME_LEN 256
#define ERR_PTR(error) ((void *)(intptr_t)(error))
#define PTR_ERR(ptr) ((intptr_t)(ptr))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)

enum SVC_SECBOOT_IMG_TYPE { MODEM, DSP, MODEM_DTB, MODEM_COLD_PATCH, DSP_COLD_PATCH, OPTIONAL };
struct image_type_name {
    enum SVC_SECBOOT_IMG_TYPE etype;
    const char *dir, *name;
};
struct inode { mode_t i_mode; loff_t size; };
struct dentry { struct inode *inode; };
struct path { struct dentry *dentry; };
struct file { struct inode *inode; };
static struct inode inode = { S_IFREG | 0444, 128 };
static struct dentry dent = { &inode };
static struct file backing = { &inode };
static int path_refs, file_refs, lookups, reads, opened;
static int lookup_error, open_error, read_error, short_read;

static int kern_path(const char *name, unsigned int flags, struct path *path)
{
    assert(flags == LOOKUP_NO_SYMLINKS && !path_refs);
    assert(!strcmp(name, "/firmware/sec_test.bin") || !strcmp(name, "/firmware/test.bin"));
    lookups++;
    if (strstr(name, "/sec_") && lookup_error)
        return lookup_error;
    path->dentry = &dent;
    path_refs++;
    return 0;
}
static struct inode *d_inode(struct dentry *dentry) { return dentry->inode; }
static struct inode *file_inode(struct file *file) { return file->inode; }
static loff_t i_size_read(struct inode *entry) { return entry->size; }
static const void *current_cred(void) { return NULL; }
static struct file *dentry_open(const struct path *path, int flags, const void *cred)
{
    assert(path_refs == 1 && path->dentry == &dent && !file_refs);
    assert(flags == (O_RDONLY | O_LARGEFILE) && !cred && S_ISREG(inode.i_mode));
    opened++;
    if (open_error)
        return ERR_PTR(open_error);
    file_refs++;
    return &backing;
}
static void path_put(const struct path *path)
{
    assert(path->dentry == &dent && path_refs == 1);
    path_refs--;
}
static void fput(struct file *file)
{
    assert(file == &backing && file_refs == 1 && !path_refs);
    file_refs--;
}
static ssize_t kernel_read(struct file *file, char *buffer, size_t length, loff_t *offset)
{
    assert(!path_refs && file_refs == 1 && file == &backing);
    assert(*offset == 7 && length == 5);
    reads++;
    if (read_error)
        return read_error;
    memset(buffer, 'f', length - short_read);
    return length - short_read;
}

#include "loader-files.inc"

int main(void)
{
    const char *signed_path = "/firmware/sec_test.bin";
    struct image_type_name image = { DSP, "/firmware/", "test.bin" };
    char pathname[LOADM_FILE_NAME_LEN];
    bool signed_image = false;
    assert(get_file_name(pathname, &image, &signed_image) == 0);
    assert(signed_image && !strcmp(pathname, signed_path));
    lookup_error = -ENOENT;
    for (int type = MODEM; type < OPTIONAL; type++) {
        image.etype = type;
        int before = lookups;
        assert(get_file_name(pathname, &image, &signed_image) == -ENOENT);
        assert(lookups == before + 1);
    }
    image.etype = OPTIONAL;
    assert(get_file_name(pathname, &image, &signed_image) == 0);
    assert(!signed_image && !strcmp(pathname, "/firmware/test.bin"));
    lookup_error = -ELOOP;
    assert(get_file_name(pathname, &image, &signed_image) == -ELOOP);
    lookup_error = 0;
    open_error = -EACCES;
    assert(get_file_name(pathname, &image, &signed_image) == -EACCES);
    open_error = 0;
    int before = opened;
    inode.i_mode = S_IFCHR | 0600;
    assert(get_file_size(signed_path) == -EINVAL && opened == before);
    inode.i_mode = S_IFREG | 0444;
    inode.size = (loff_t)INT_MAX + 1;
    assert(get_file_size(signed_path) == -EFBIG);
    inode.size = -1;
    assert(get_file_size(signed_path) == -EIO);
    inode.size = 128;
    assert(get_file_size(signed_path) == 128);
    char long_name[LOADM_FILE_NAME_LEN + 1];
    memset(long_name, 'a', sizeof(long_name) - 1);
    long_name[sizeof(long_name) - 1] = '\0';
    image.name = long_name;
    assert(get_file_name(pathname, &image, &signed_image) == -ENAMETOOLONG);
    char buffer[5] = {};
    assert(read_file(signed_path, 7, 0, buffer) == -EINVAL);
    assert(read_file(signed_path, 7, (unsigned int)INT_MAX + 1, buffer) == -EINVAL);
    assert(reads == 0);
    assert(read_file(signed_path, 7, 5, buffer) == 5 && !memcmp(buffer, "fffff", 5));
    short_read = 1;
    assert(read_file(signed_path, 7, 5, buffer) == -EIO);
    read_error = -ENOSPC;
    assert(read_file(signed_path, 7, 5, buffer) == -ENOSPC);
    assert(reads == 3 && !path_refs && !file_refs);
    puts("Signed image selection and direct VFS read checks passed");
}
