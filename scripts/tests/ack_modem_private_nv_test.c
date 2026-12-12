// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <endian.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>

#include "../../device/huawei/lya/ack/android-init/lya-modem-mount-paths.h"

typedef uint32_t u32;
typedef uint64_t u64;
typedef uint16_t u16;
typedef uint16_t __le16;
typedef uint8_t u8;
typedef int64_t loff_t;
#define NV_BACK_SEC_NAME "modemnvm_backup"
#define NV_DLOAD_SEC_NAME "modemnvm_update"
#define NV_DLOAD_CUST_SEC_NAME "modemnvm_cust"
#define NV_DEF_SEC_NAME "modemnvm_factory"
#define NV_COLD_SEC_NAME "modem_patch_nv"
#define NV_DATA_ROOT_PATH LYA_MODEM_NV_MOUNT
#define NV_PRIVATE_BACKUP_MARKER NV_DATA_ROOT_PATH "/back_flag.bin"
#define NV_PRIVATE_DEBUG_SWITCH NV_DATA_ROOT_PATH "/debug_switch.txt"
#define NV_PRIVATE_DDR_DUMP NV_DATA_ROOT_PATH "/ddr_nv.bin"
#define NV_PRIVATE_FILE_DUMP NV_DATA_ROOT_PATH "/nv_file.bin"
#define NV_PRIVATE_LOG NV_DATA_ROOT_PATH "/NvLog.txt"
#define BSP_CONFIG_PHONE_TYPE
#define CONFIG_COLD_PATCH
#undef static_assert
#define static_assert(expr) _Static_assert(expr, #expr)
#define SZ_16M (16 * 1024 * 1024)
#define SZ_4M (4 * 1024 * 1024)
#define ARRAY_SIZE(array) (sizeof(array) / sizeof(*(array)))
#define LOOKUP_NO_SYMLINKS 1
#define LOOKUP_NO_XDEV 2
#define LOOKUP_DIRECTORY 4
#define MNT_NODEV 1
#define MNT_NOSUID 2
#define MNT_NOEXEC 4
#define F2FS_SUPER_MAGIC 0xf2f52010
#define PAGE_SIZE 4096
#define scnprintf snprintf
#define GLOBAL_ROOT_UID 0
#define O_LARGEFILE 0
#define ERR_PTR(err) ((void *)(intptr_t)(err))
#define PTR_ERR(p) ((intptr_t)(p))
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define uid_eq(a,b) ((a) == (b))
#define IS_ENCRYPTED(inode) ((inode)->encrypted)
#define DEFINE_MUTEX(name) int name
#define smp_store_release(ptr, value) (*(ptr) = (value))
#define smp_load_acquire(ptr) (*(ptr))
#define le16_to_cpu(value) le16toh(value)

struct inode {
    mode_t i_mode;
    unsigned int i_uid, i_nlink;
    bool encrypted;
    loff_t size;
};
struct dentry { struct inode *inode; };
struct gendisk { const char *disk_name; };
struct block_device { struct gendisk *bd_disk; int partno; bool readonly; };
struct super_block { unsigned long s_magic; struct block_device *s_bdev; };
struct vfsmount {
    struct dentry *mnt_root;
    struct super_block *mnt_sb;
    unsigned int mnt_flags;
    bool readonly;
};
struct path { struct dentry *dentry; struct vfsmount *mnt; };
struct file { struct inode *inode; unsigned int index; bool opened; struct path f_path; };
struct mnt_idmap {};
struct qstr { const char *name; size_t len; };
#define QSTR_INIT(value, length) { value, length }
#define QSTR_LEN(value, length) (struct qstr)QSTR_INIT(value, length)
#define I_MUTEX_PARENT 1
struct renamedata {
    struct mnt_idmap *mnt_idmap;
    struct dentry *old_parent, *new_parent, *old_dentry, *new_dentry;
};
struct cold_patch_info_s { unsigned char bytes[88]; };
struct kernel_param {};
struct kernel_param_ops {
    int (*set)(const char *, const struct kernel_param *);
    int (*get)(char *, const struct kernel_param *);
};
#define module_param_cb(name, ops, arg, mode) \
    static const struct kernel_param_ops *name = ops
struct task { int pid; bool mm; unsigned int euid; };
static struct task init = { 1, true, 0 };
static struct task *current = &init;
static struct vfsmount mount, foreign;
static struct path stage_path, raw_path;
static struct inode tree_inode = { S_IFDIR | 0700, 0, 1, false, 0 };
static struct inode parent_inode = { S_IFDIR | 0700, 0, 1, false, 0 };
static struct inode working_inode = { S_IFREG | 0600, 0, 1, false, 32 };
static struct inode backup_inode = { S_IFREG | 0600, 0, 1, false, 32 };
static struct inode marker_inode = { S_IFREG | 0600, 0, 1, false, 0 };
static struct dentry tree_dentry = { &tree_inode }, parent_dentry = { &parent_inode };
static struct dentry working_dentry = { &working_inode };
static struct dentry backup_dentry = { &backup_inode }, missing_dentry;
static struct dentry marker_dentry = { &marker_inode };
static struct file working_file;
static int stage_lookup_error, raw_lookup_error, tree_lookup_error;
static int working_lookup_error, truncate_error, creates, truncates;
static bool foreign_working_mount;
static struct dentry *mounted_dentry;
static int parent_locked, mount_writers, victim_refs;
static int changes, dir_syncs, dir_sync_error, mutation_error, path_security_error;
static bool missing_backup, missing_primary, missing_mbn_dir;
static bool marker_missing = true;
static int marker_syncs, marker_sync_error, marker_creates, marker_create_error, marker_root_syncs;
enum { COLD_PATCH = 5, DCXO, EFUSE_IDS, BACKING_COUNT };
static struct inode inodes[BACKING_COUNT];
static struct dentry dentries[BACKING_COUNT];
static struct file backings[BACKING_COUNT];
static int opens, closes, reads, writes, syncs, path_refs;
static int lookup_failure = -1, open_failure = -1, crossed_mount = -1;
static bool short_io, fail_sync;
static int dcxo_read_error;

static void mutex_lock(int *lock) { assert(!*lock); *lock = 1; }
static void mutex_unlock(int *lock) { assert(*lock); *lock = 0; }
static struct inode *d_inode(struct dentry *d) { return d->inode; }
static struct inode *file_inode(struct file *f) { return f->inode; }
static loff_t i_size_read(const struct inode *inode) { return inode->size; }
static const void *current_cred(void) { return NULL; }
static int task_pid_nr(const struct task *task) { return task->pid; }
static unsigned int current_euid(void) { return current->euid; }
static int bdev_partno(struct block_device *dev) { return dev->partno; }
static bool bdev_read_only(struct block_device *dev) { return dev->readonly; }
static bool __mnt_is_readonly(struct vfsmount *mnt) { return mnt->readonly; }
static bool sysfs_streq(const char *value, const char *expected)
{
    size_t length = strlen(expected);
    return !strncmp(value, expected, length) &&
           (!value[length] || (value[length] == '\n' && !value[length + 1]));
}

static int kern_path(const char *name, unsigned int flags, struct path *result)
{
    assert(!strcmp(name, "/mnt/lya-a17-stage"));
    assert(flags == (LOOKUP_DIRECTORY | LOOKUP_NO_SYMLINKS));
    if (stage_lookup_error)
        return stage_lookup_error;
    *result = stage_path;
    path_refs++;
    return 0;
}

static int vfs_path_lookup(struct dentry *root, struct vfsmount *mnt,
                           const char *name, unsigned int flags, struct path *path)
{
    static const char *names[] = {
        "modemnvm_backup.raw", "modemnvm_update.raw", "modemnvm_cust.raw",
        "modemnvm_factory.raw", "modem_patch_nv.raw", "cold-patch.bin", "dcxo-calibration.bin",
        "efuse-ids.bin",
    };
    if (!strcmp(name, "unencrypted/lya-ack/modem-nv-v1/raw")) {
        assert(root == stage_path.dentry && mnt == stage_path.mnt);
        assert(flags == (LOOKUP_DIRECTORY | LOOKUP_NO_SYMLINKS | LOOKUP_NO_XDEV));
        if (raw_lookup_error)
            return raw_lookup_error;
        *path = raw_path;
        path_refs++;
        return 0;
    }
    if (!strcmp(name, "unencrypted/lya-ack/modem-nv-v1/nv-tree")) {
        assert(root == stage_path.dentry && mnt == stage_path.mnt);
        assert(flags == (LOOKUP_DIRECTORY | LOOKUP_NO_SYMLINKS | LOOKUP_NO_XDEV));
        if (tree_lookup_error)
            return tree_lookup_error;
        *path = (struct path){ &tree_dentry, mnt };
        path_refs++;
        return 0;
    }
    if (root == &tree_dentry && !(flags & LOOKUP_DIRECTORY)) {
        assert(flags == (LOOKUP_NO_SYMLINKS | LOOKUP_NO_XDEV) && mnt == &mount);
        if (strcmp(name, "back_flag.bin") || marker_missing)
            return -ENOENT;
        *path = (struct path){ &marker_dentry, mnt };
        path_refs++;
        return 0;
    }
    if (root == &tree_dentry) {
        assert(mnt == &mount && flags == (LOOKUP_DIRECTORY | LOOKUP_NO_SYMLINKS | LOOKUP_NO_XDEV));
        assert(!strcmp(name, "modem_nv") || !strcmp(name, "mbn_nv"));
        if (missing_mbn_dir && !strcmp(name, "mbn_nv"))
            return -ENOENT;
        *path = (struct path){ &parent_dentry, mnt };
        path_refs++;
        return 0;
    }
    assert(S_ISDIR(root->inode->i_mode) && mnt == &mount);
    assert(flags == (LOOKUP_NO_SYMLINKS | LOOKUP_NO_XDEV));
    if (root == &parent_dentry) {
        if (working_lookup_error)
            return working_lookup_error;
        if (!strcmp(name, "nv_rdwr.bin") && missing_primary)
            return -ENOENT;
        *path = (struct path){ !strcmp(name, "nv_rdwr.bk") ? &backup_dentry : &working_dentry,
                               foreign_working_mount ? &foreign : mnt };
        path_refs++;
        return 0;
    }
    for (int i = 0; i < (int)ARRAY_SIZE(names); i++) {
        if (strcmp(names[i], name))
            continue;
        if (i == lookup_failure)
            return -ENOENT;
        *path = (struct path){ &dentries[i], i == crossed_mount ? &foreign : mnt };
        path_refs++;
        return 0;
    }
    assert(0);
    return -ENOENT;
}

static void path_put(struct path *path)
{
    assert(path->dentry && path_refs > 0);
    path_refs--;
}

static void path_get(const struct path *path)
{
    assert(path->dentry == &tree_dentry && path->mnt == &mount);
    path_refs++;
}

static struct file *dentry_open(const struct path *path, int flags, const void *cred)
{
    if (path->dentry == &working_dentry || path->dentry == &parent_dentry ||
        path->dentry == &tree_dentry || path->dentry == &marker_dentry) {
        assert(path->mnt == &mount && !(flags & (O_CREAT | O_TRUNC)) && !cred);
        assert(!working_file.opened);
        working_file = (struct file){ .inode = path->dentry->inode, .opened = true, .f_path = *path };
        opens++;
        return &working_file;
    }
    int index = (int)(path->dentry - dentries);
    assert(path->mnt == &mount && flags == (index >= DCXO ? O_RDONLY : O_RDWR) && !cred);
    assert(index >= 0 && index < (int)ARRAY_SIZE(backings) && !backings[index].opened);
    if (index == open_failure)
        return ERR_PTR(-EACCES);
    backings[index] = (struct file){ .inode = &inodes[index], .index = index, .opened = true };
    opens++;
    return &backings[index];
}

static int vfs_truncate(const struct path *path, loff_t length)
{
    assert(working_file.opened && path->dentry == &working_dentry && path->mnt == &mount && !length);
    truncates++;
    return truncate_error;
}

static struct file *file_open_root(const struct path *root, const char *name, int flags, int mode)
{
    if (root->dentry == &tree_dentry) {
        assert(!strcmp(name, "back_flag.bin") && root->mnt == &mount && mode == 0600);
        assert(marker_missing && flags == (O_WRONLY | O_EXCL | O_NOFOLLOW | O_CREAT));
        if (marker_create_error)
            return ERR_PTR(marker_create_error);
        marker_missing = false;
        marker_creates++;
        return dentry_open(&(struct path){ &marker_dentry, &mount }, O_WRONLY, NULL);
    }
    assert(root->dentry == &parent_dentry && root->mnt == &mount);
    assert(!strcmp(name, "nv_rdwr.bin") && flags == (O_RDWR | O_EXCL | O_NOFOLLOW | O_CREAT | O_TRUNC));
    assert(mode == 0600 && working_lookup_error == -ENOENT && !working_file.opened);
    creates++;
    opens++;
    working_file.opened = true;
    return &working_file;
}

static void fput(struct file *file)
{
    assert(file->opened);
    file->opened = false;
    closes++;
}

static ssize_t kernel_read(struct file *file, void *buf, size_t len, loff_t *offset)
{
    assert(file->opened && *offset >= 0 && *offset <= SZ_16M);
    if (file->index == DCXO) {
        const unsigned char calibration[] = {0x34, 0x12, 0x78, 0x56, 0x00, 0x01};
        assert(!*offset && len == sizeof(calibration));
        if (dcxo_read_error)
            return dcxo_read_error;
        memcpy(buf, calibration, len - short_io);
        return len - short_io;
    }
    if (file->index == EFUSE_IDS) {
        assert(!*offset && len == 28);
        memset(buf, 0x23, 8);
        memset((u8 *)buf + 8, 0x85, len - 8);
        return len;
    }
    memset(buf, (int)file->index, len);
    reads++;
    return len - short_io;
}

static ssize_t kernel_write(struct file *file, const void *buf, size_t len, loff_t *offset)
{
    assert(file->opened && buf);
    if (file->index == COLD_PATCH)
        assert(*offset == 0 && len == sizeof(struct cold_patch_info_s));
    else
        assert(file->index == 0 && *offset == SZ_16M - 1 && len == 1);
    writes++;
    return len - short_io;
}

static int vfs_fsync(struct file *file, int datasync)
{
    assert(file->opened && !datasync);
    if (file == &working_file) {
        assert(!parent_locked && !mount_writers);
        if (file->f_path.dentry == &marker_dentry) {
            marker_syncs++;
            return marker_sync_error;
        }
        if (file->f_path.dentry == &tree_dentry) {
            marker_root_syncs++;
            return dir_sync_error;
        }
        assert(file->f_path.dentry == &parent_dentry);
        dir_syncs++;
        return dir_sync_error;
    }
    syncs++;
    return fail_sync ? -EIO : 0;
}

static int mnt_want_write(struct vfsmount *mnt)
{
    assert(mnt == &mount && !mount_writers);
    if (mnt->readonly)
        return -EROFS;
    mount_writers++;
    return 0;
}

static void mnt_drop_write(struct vfsmount *mnt)
{
    assert(mnt == &mount && mount_writers == 1 && !parent_locked);
    mount_writers--;
}

static void inode_lock_nested(struct inode *inode, int subclass)
{
    assert((inode == &parent_inode || inode == &tree_inode) &&
           mount_writers == 1 && !parent_locked && subclass == I_MUTEX_PARENT);
    parent_locked++;
}

static void inode_unlock(struct inode *inode)
{
    assert((inode == &parent_inode || inode == &tree_inode) && parent_locked == 1);
    parent_locked--;
}

static struct mnt_idmap *mnt_idmap(struct vfsmount *mnt)
{
    static struct mnt_idmap idmap;
    assert(mnt == &mount);
    return &idmap;
}

static struct dentry *lookup_one(struct mnt_idmap *idmap, struct qstr *name, struct dentry *parent)
{
    assert(idmap && name->len == strlen(name->name) && parent_locked);
    if (parent == &tree_dentry) {
        assert(!strcmp(name->name, "back_flag.bin"));
        return marker_missing ? &missing_dentry : &marker_dentry;
    }
    assert(parent == &parent_dentry);
    if (!strcmp(name->name, "nv_rdwr.bk"))
        return missing_backup ? &missing_dentry : &backup_dentry;
    assert(!strcmp(name->name, "nv_rdwr.bin"));
    return missing_primary ? &missing_dentry : &working_dentry;
}

static bool d_is_positive(const struct dentry *dentry) { return dentry->inode != NULL; }
static bool d_mountpoint(const struct dentry *dentry) { return dentry == mounted_dentry; }
static void dput(struct dentry *dentry) { assert(dentry && parent_locked); }
static void ihold(struct inode *inode) { assert(inode && parent_locked); victim_refs++; }
static void iput(struct inode *inode)
{
    assert(!parent_locked);
    if (inode) {
        assert(victim_refs == 1);
        victim_refs--;
    }
}

static int security_path_unlink(const struct path *parent, struct dentry *entry)
{
    assert(parent_locked);
    assert((parent->dentry == &parent_dentry && entry == &working_dentry) ||
           (parent->dentry == &tree_dentry && entry == &marker_dentry));
    return path_security_error;
}

static int security_path_rename(const struct path *from, struct dentry *old,
                                const struct path *to, struct dentry *new, int flags)
{
    assert(from == to && from->dentry == &parent_dentry && old == &backup_dentry && !flags && parent_locked);
    assert(new == &working_dentry || new == &missing_dentry);
    return path_security_error;
}

static int vfs_unlink(struct mnt_idmap *idmap, struct inode *parent, struct dentry *entry,
                      struct inode **delegated)
{
    assert(idmap && !delegated && victim_refs == 1 && parent_locked);
    if (entry == &marker_dentry)
        assert(parent == &tree_inode && !marker_missing);
    else
        assert(parent == &parent_inode && entry == &working_dentry);
    if (!mutation_error) {
        if (entry == &marker_dentry)
            marker_missing = true;
        else
            changes++;
    }
    return mutation_error;
}

static int vfs_rename(struct renamedata *data)
{
    assert(data->mnt_idmap && data->old_parent == &parent_dentry && data->new_parent == &parent_dentry);
    assert(data->old_dentry == &backup_dentry && parent_locked);
    assert(data->new_dentry == &working_dentry || data->new_dentry == &missing_dentry);
    if (!mutation_error)
        changes++;
    return mutation_error;
}

#include "nv-private.inc"
#include "nv-block-adapter.inc"

#define __init
enum { NV_OK, BSP_ERR_NV_NO_FILE = 12 };
static unsigned int dcxo_warnings, dcxo_matches, dcxo_modem_reads;
static bool dcxo_modem_mismatch, dcxo_modem_failed;
#define pr_warn(...) (dcxo_warnings++)
#define pr_info(...) (dcxo_matches++)
static u32 bsp_nvm_read(u32 item, u8 *data, u32 bytes)
{
    u16 value = item == 10023 ? 0x1234 : 0x5678;

    assert((item == 10023 || item == 10071) && bytes == sizeof(value));
    dcxo_modem_reads++;
    if (dcxo_modem_failed)
        return 1;
    if (dcxo_modem_mismatch && item == 10071)
        value++;
    memcpy(data, &value, sizeof(value));
    return NV_OK;
}
#include "nv-dcxo-compare.inc"

#define HI_K3_EFUSE
enum { EFUSE_READ, EFUSE_WRITE, EFUSE_SEC_READ, EFUSE_SEC_WRITE };
enum { EFUSE_OK, EFUSE_ERROR_ARGS = -2, EFUSE_ERROR_ICC_READ_FAIL = -7,
       EFUSE_ERROR_ICC_SEND_FAIL = -7, ICC_CPU_MODEM = 1 };
typedef struct { u32 opt, start, len; int ret; u32 buf[16]; } EFUSE_DATA_STRU;
static EFUSE_DATA_STRU incoming, reply;
static unsigned int icc_received, icc_sent;
static bool icc_short_read, icc_short_send;
static void memzero_explicit(void *data, size_t size) { memset(data, 0, size); }
static int bsp_icc_read(u32 channel, u8 *data, size_t size)
{
    assert(channel == 4 && size == sizeof(incoming));
    icc_received++;
    memcpy(data, &incoming, size - icc_short_read);
    return size - icc_short_read;
}
static int bsp_icc_send(u32 cpu, u32 channel, u8 *data, size_t size)
{
    assert(cpu == ICC_CPU_MODEM && channel == 4 && size == sizeof(reply));
    icc_sent++;
    memcpy(&reply, data, size);
    return size - icc_short_send;
}
#include "nv-efuse.inc"

static void test_efuse(void)
{
    u8 id[21];
    u32 zeros[16] = {};

    memset(id, 0, sizeof(id));
    assert(mdrv_efuse_get_chipid(id, 8) == 0 && id[0] == 0x23 && id[7] == 0x23 && !id[8]);
    assert(mdrv_efuse_get_dieid(id, 20) == 0 && id[0] == 0x85 && id[19] == 0x85 && !id[20]);
    assert(mdrv_efuse_get_chipid(id, -1) == -EINVAL);
    assert(mdrv_efuse_get_dieid(id, 21) == -EINVAL);
    assert(mdrv_efuse_get_chipid(NULL, 8) == -EINVAL);
    memset(incoming.buf, 0xff, sizeof(incoming.buf));
    incoming.opt = EFUSE_WRITE;
    incoming.start = 37;
    incoming.len = 16;
    assert(bsp_efuse_data_receive(4, sizeof(incoming), NULL) == EFUSE_OK);
    assert(icc_received == 1 && icc_sent == 1 && reply.ret == -EOPNOTSUPP);
    assert(reply.start == incoming.start && reply.len == incoming.len);
    assert(!memcmp(reply.buf, zeros, sizeof(zeros)));
    incoming.opt = EFUSE_READ;
    assert(bsp_efuse_data_receive(4, sizeof(incoming), NULL) == EFUSE_OK);
    assert(icc_sent == 2 && reply.ret == EFUSE_ERROR_ARGS);
    incoming.opt = EFUSE_SEC_WRITE;
    assert(bsp_efuse_data_receive(4, sizeof(incoming), NULL) == EFUSE_OK && icc_sent == 2);
    incoming.opt = EFUSE_WRITE;
    icc_short_read = true;
    assert(bsp_efuse_data_receive(4, sizeof(incoming) - 1, NULL) == EFUSE_ERROR_ICC_READ_FAIL);
    assert(icc_sent == 2);
    icc_short_read = false;
    icc_short_send = true;
    assert(bsp_efuse_data_receive(4, sizeof(incoming), NULL) == EFUSE_ERROR_ICC_SEND_FAIL);
    assert(icc_sent == 3);
}

enum { NV_IMG_RDWR, NV_IMG_RDWR1, NVM_IMG_BIN = 5, NVM_IMG_BAK = 7,
       BSP_ERR_NV_WRITE_FILE_FAIL = 11 };
static struct { const char *file_path[2]; } g_nv_path = { { "primary", "backup" } };
static unsigned int nv_img_lock;
static u32 image_flag, verify_result[2], flag_write_result;
static int checked_slots[2], checked_count, promotions, flag_writes, promotion_result;

static u32 nv_img_chk_flag(void) { return image_flag; }
static u32 nv_verify_check_sec(const char *path)
{
    int slot = strcmp(path, "primary") != 0;

    assert(checked_count < 2 && !flag_writes);
    checked_slots[checked_count++] = slot;
    return verify_result[slot];
}

static int test_promote_backup(void)
{
    assert(checked_count && checked_slots[checked_count - 1] == NV_IMG_RDWR1 && !flag_writes);
    promotions++;
    return promotion_result;
}

static u32 nv_img_set_flag(u32 flag)
{
    assert(flag == NVM_IMG_BIN && checked_count && promotions == checked_slots[checked_count - 1]);
    flag_writes++;
    return flag_write_result;
}

#define guard(type) (void)
#define nv_record(...) ((void)0)
#define nv_private_promote_backup test_promote_backup
#include "nv-image-recovery.inc"
#undef nv_private_promote_backup
#undef nv_record
#undef guard

static void expect_recovery(u32 flag, u32 primary, u32 backup, int rename_error, u32 flag_error,
                            u32 expected, int checks, int expected_promotions, int expected_flag_writes)
{
    image_flag = flag;
    verify_result[NV_IMG_RDWR] = primary;
    verify_result[NV_IMG_RDWR1] = backup;
    promotion_result = rename_error;
    flag_write_result = flag_error;
    checked_count = promotions = flag_writes = 0;
    assert(nv_img_check_rdwr() == expected);
    assert(checked_count == checks && promotions == expected_promotions && flag_writes == expected_flag_writes);
    assert(checked_slots[0] == (flag == NVM_IMG_BAK ? NV_IMG_RDWR1 : NV_IMG_RDWR));
    if (checks == 2)
        assert(checked_slots[0] != checked_slots[1]);
}

static void test_image_recovery(void)
{
    expect_recovery(NVM_IMG_BIN, 0, 0, 0, 0, 0, 1, 0, 1);
    expect_recovery(NVM_IMG_BAK, 0, 0, 0, 0, 0, 1, 1, 1);
    expect_recovery(NVM_IMG_BIN, 4, 0, 0, 0, 0, 2, 1, 1);
    expect_recovery(NVM_IMG_BAK, 0, 4, 0, 0, 0, 2, 0, 1);
    expect_recovery(NVM_IMG_BIN, 4, 5, 0, 0, 5, 2, 0, 0);
    expect_recovery(NVM_IMG_BAK, 0, 0, -EIO, 0, BSP_ERR_NV_WRITE_FILE_FAIL, 1, 1, 0);
    expect_recovery(NVM_IMG_BAK, 0, 0, 0, 6, 6, 1, 1, 1);
}

static void test_backup_marker(void)
{
    assert(nv_private_file_access(NV_PRIVATE_BACKUP_MARKER, 0) == -ENOENT);
    marker_create_error = -ENOSPC;
    assert(nv_private_mark_backup(true) == -ENOSPC);
    assert(!marker_creates && !marker_syncs && !marker_root_syncs);
    marker_create_error = 0;
    marker_sync_error = -EIO;
    assert(nv_private_mark_backup(true) == -EIO);
    assert(marker_creates == 1 && marker_syncs == 1 && !marker_root_syncs);
    marker_sync_error = 0;
    dir_sync_error = -EIO;
    assert(nv_private_mark_backup(true) == -EIO);
    assert(marker_creates == 1 && marker_syncs == 2 && marker_root_syncs == 1);
    dir_sync_error = 0;
    assert(nv_private_mark_backup(true) == 0);
    assert(marker_creates == 1 && marker_syncs == 3 && marker_root_syncs == 2);
    assert(nv_private_file_access(NV_PRIVATE_BACKUP_MARKER, 0) == 0);
    assert(nv_private_mark_backup(false) == 0 && marker_root_syncs == 3);
    assert(nv_private_file_access(NV_PRIVATE_BACKUP_MARKER, 0) == -ENOENT && path_refs == 1);
}

#define NV_BACK_PATH "/system/nvbak.bin"
#define NV_FILE_WRITE "wb+"
typedef char s8;
typedef unsigned char u8;
typedef struct { u32 file_len; } nv_global_info_s;
static nv_global_info_s backup_info = { .file_len = 16 };
static u8 backup_data[16];
#define NV_GLOBAL_INFO_ADDR (&backup_info)
#define NV_GLOBAL_CTRL_INFO_ADDR (backup_data)
static int nv_backup_lock;
static u32 backup_bytes = sizeof(backup_data), backup_update_error;
static int backup_opens, backup_writes, backup_closes, backup_updates;
static bool backup_open_failure;

static FILE *nv_file_open(const s8 *path, const s8 *mode)
{
    assert(!strcmp(path, NV_BACK_PATH) && !strcmp(mode, NV_FILE_WRITE));
    assert(!marker_missing && marker_root_syncs > 0);
    backup_opens++;
    return backup_open_failure ? NULL : stdout;
}

static u32 nv_file_write(u8 *data, u32 size, u32 count, FILE *fp)
{
    assert(data == backup_data && size == 1 && count == sizeof(backup_data));
    assert(fp == stdout && !marker_missing && backup_closes < backup_writes + 1);
    backup_writes++;
    return backup_bytes;
}

static u32 nv_file_close(FILE *fp)
{
    assert(!marker_missing && fp == stdout && backup_closes < backup_writes);
    backup_closes++;
    return NV_OK;
}

static u32 nv_file_update(const s8 *path)
{
    assert(!marker_missing && !strcmp(path, NV_BACK_PATH) && backup_writes == backup_closes);
    backup_updates++;
    return backup_update_error;
}

#define guard(type) (void)
#define nv_record(...) ((void)0)
#include "nv-backup.inc"
#undef nv_record
#undef guard

static void test_backup_flush(void)
{
    dir_sync_error = -EIO;
    assert(nv_bak_flush() == BSP_ERR_NV_WRITE_FILE_FAIL && !backup_opens && !marker_missing);
    dir_sync_error = 0;
    backup_open_failure = true;
    assert(nv_bak_flush() == BSP_ERR_NV_NO_FILE && backup_opens == 1 && !backup_writes && !marker_missing);
    backup_open_failure = false;
    backup_bytes--;
    assert(nv_bak_flush() == BSP_ERR_NV_WRITE_FILE_FAIL && backup_writes == 1 &&
           backup_closes == 1 && !backup_updates && !marker_missing);
    backup_bytes++;
    backup_update_error = 42;
    assert(nv_bak_flush() == 42 && backup_updates == 1 && !marker_missing);
    backup_update_error = 0;
    assert(nv_bak_flush() == NV_OK && backup_updates == 2 && marker_missing);
}
static void expect_unwind(const struct path *root, int error)
{
    const struct path tree = { &tree_dentry, &mount };

    assert(nv_private_storage_init(root, &tree) == error);
    assert(opens == closes && !path_refs && !nv_private_storage_ready());
}

static void expect_handoff_error(const char *command, int error)
{
    char buffer[PAGE_SIZE];
    assert(private_nv->set(command, NULL) == error);
    assert(!path_refs && opens == closes);
    assert(private_nv->get(buffer, NULL) == 2 && !strcmp(buffer, "0\n"));
}

static void bind_through_handoff(const struct path *raw)
{
    struct gendisk disk = { "sdd" };
    struct block_device bdev = { &disk, 67, false };
    struct super_block sb = { F2FS_SUPER_MAGIC, &bdev };
    struct dentry root = {};
    char buffer[PAGE_SIZE];

    mount = (struct vfsmount){ &root, &sb, MNT_NODEV | MNT_NOSUID | MNT_NOEXEC, false };
    stage_path = (struct path){ &root, &mount };
    raw_path = *raw;
    init.pid = 2;
    expect_handoff_error("1", -EPERM);
    init.pid = 1;
    init.mm = false;
    expect_handoff_error("1", -EPERM);
    init.mm = true;
    init.euid = 1000;
    expect_handoff_error("1", -EPERM);
    init.euid = 0;
    expect_handoff_error(NULL, -EINVAL);
    expect_handoff_error("1 extra", -EINVAL);
    stage_lookup_error = -ENOENT;
    expect_handoff_error("1", -ENOENT);
    stage_lookup_error = 0;
    mount.mnt_root = raw->dentry;
    expect_handoff_error("1", -EINVAL);
    mount.mnt_root = &root;
    sb.s_magic = 0;
    expect_handoff_error("1", -EINVAL);
    sb.s_magic = F2FS_SUPER_MAGIC;
    sb.s_bdev = NULL;
    expect_handoff_error("1", -EINVAL);
    sb.s_bdev = &bdev;
    bdev.partno = 66;
    expect_handoff_error("1", -EINVAL);
    bdev.partno = 67;
    disk.disk_name = "sdc";
    expect_handoff_error("1", -EINVAL);
    disk.disk_name = "sdd";
    mount.readonly = true;
    expect_handoff_error("1", -EINVAL);
    mount.readonly = false;
    bdev.readonly = true;
    expect_handoff_error("1", -EINVAL);
    bdev.readonly = false;
    mount.mnt_flags &= ~MNT_NOEXEC;
    expect_handoff_error("1", -EINVAL);
    mount.mnt_flags |= MNT_NOEXEC;
    raw_lookup_error = -EXDEV;
    expect_handoff_error("1", -EXDEV);
    raw_lookup_error = 0;
    tree_lookup_error = -ENOENT;
    expect_handoff_error("1", -ENOENT);
    tree_lookup_error = 0;
    tree_inode.encrypted = true;
    expect_handoff_error("1", -EINVAL);
    tree_inode.encrypted = false;
    open_failure = 3;
    expect_handoff_error("1", -EACCES);
    open_failure = -1;

    assert(private_nv->set("1\n", NULL) == 0);
    assert(private_nv->get(buffer, NULL) == 2 && !strcmp(buffer, "1\n"));
    assert(private_nv->set("1", NULL) == -EALREADY);
}

static void test_working_files(void)
{
    const char *data = NV_DATA_ROOT_PATH "/modem_nv/nv_rdwr.bin";
    const char *carrier = NV_DATA_ROOT_PATH "/mbn_nv/carrier.bin";

    assert(PTR_ERR(nv_private_file_open("/system/nv.bin", O_RDWR | O_TRUNC)) == -EACCES);
    assert(PTR_ERR(nv_private_file_open(NV_DATA_ROOT_PATH "/modem_nv/../mbn_nv/carrier.bin", O_RDONLY)) == -EACCES);
    assert(PTR_ERR(nv_private_file_open(NV_DATA_ROOT_PATH "/raw/modem_patch_nv.raw", O_RDONLY)) == -EACCES);
    assert(nv_private_file_access(data, 6) == -EINVAL);
    assert(nv_private_file_access(carrier, 0) == 0 && path_refs == 1);

    parent_inode.i_uid = 1000;
    assert(nv_private_file_access(data, 0) == -EINVAL);
    parent_inode.i_uid = 0;
    working_inode.i_nlink = 2;
    assert(PTR_ERR(nv_private_file_open(data, O_RDWR | O_TRUNC)) == -EINVAL);
    working_inode.i_nlink = 1;
    working_inode.i_mode = S_IFLNK | 0700;
    assert(PTR_ERR(nv_private_file_open(data, O_RDWR | O_TRUNC)) == -EINVAL);
    working_inode.i_mode = S_IFREG | 0600;
    foreign_working_mount = true;
    assert(PTR_ERR(nv_private_file_open(data, O_RDWR | O_TRUNC)) == -EINVAL);
    foreign_working_mount = false;
    assert(!creates && !truncates && path_refs == 1);

    assert(nv_private_file_open(data, O_RDONLY) == &working_file);
    fput(&working_file);
    truncate_error = -EIO;
    assert(PTR_ERR(nv_private_file_open(data, O_RDWR | O_CREAT | O_TRUNC)) == -EIO);
    assert(truncates == 1 && !working_file.opened);
    truncate_error = 0;
    assert(nv_private_file_open(data, O_RDWR | O_CREAT | O_TRUNC) == &working_file);
    fput(&working_file);

    working_lookup_error = -ENOENT;
    assert(PTR_ERR(nv_private_file_open(data, O_RDONLY)) == -ENOENT);
    assert(nv_private_file_open(data, O_RDWR | O_CREAT | O_TRUNC) == &working_file);
    fput(&working_file);
    assert(creates == 1 && truncates == 2 && path_refs == 1);
    working_lookup_error = 0;
}

static void test_working_updates(void)
{
    const char *data = NV_DATA_ROOT_PATH "/modem_nv/nv_rdwr.bin";

    missing_primary = true;
    assert(nv_private_tree_check() == 0);
    missing_mbn_dir = true;
    assert(nv_private_tree_check() == -ENOENT);
    missing_mbn_dir = false;
    backup_inode.encrypted = true;
    assert(nv_private_tree_check() == -EINVAL);
    assert(nv_private_promote_backup() == -EINVAL);
    backup_inode.encrypted = false;

    assert(nv_private_file_remove(NV_DATA_ROOT_PATH "/../raw/nv_rdwr.bin") == -EACCES);
    assert(nv_private_file_remove(data) == -ENOENT);
    missing_backup = true;
    assert(nv_private_promote_backup() == -ENOENT);
    missing_backup = false;
    mount.readonly = true;
    assert(nv_private_promote_backup() == -EROFS);
    mount.readonly = false;
    missing_primary = false;
    mounted_dentry = &working_dentry;
    assert(nv_private_promote_backup() == -EINVAL);
    assert(nv_private_file_remove(data) == -EINVAL);
    mounted_dentry = NULL;
    path_security_error = -EACCES;
    assert(nv_private_promote_backup() == -EACCES);
    assert(nv_private_file_remove(data) == -EACCES);
    path_security_error = 0;
    mutation_error = -EIO;
    assert(nv_private_promote_backup() == -EIO);
    assert(nv_private_file_remove(data) == -EIO);
    mutation_error = 0;
    assert(!changes && !dir_syncs && !victim_refs && path_refs == 1);

    missing_primary = true;
    assert(nv_private_promote_backup() == 0 && changes == 1 && dir_syncs == 1);
    missing_primary = false;
    dir_sync_error = -EIO;
    assert(nv_private_promote_backup() == -EIO && changes == 2 && dir_syncs == 2);
    dir_sync_error = 0;
    assert(nv_private_file_remove(data) == 0 && changes == 3 && dir_syncs == 3);
    assert(!mount_writers && !parent_locked && !victim_refs && path_refs == 1);
}

int main(void)
{
    struct inode dir = { S_IFDIR | 0700, 0, 1, false, 0 };
    struct dentry root = { &dir };
    struct path root_path = { &root, &mount };
    struct path tree = { &tree_dentry, &mount };
    struct cold_patch_info_s record = {};
    char byte = 0;
    u32 capacity = 123;
    u16 ctrim = 0, c2_fix = 0;
    u8 chip_id[8] = {};

    for (unsigned int i = 0; i < ARRAY_SIZE(inodes); i++) {
        inodes[i] = (struct inode){ S_IFREG | 0600, 0, 1, false, SZ_16M };
        dentries[i].inode = &inodes[i];
    }
    inodes[4].size = SZ_4M;
    inodes[COLD_PATCH].size = sizeof(record);
    inodes[DCXO].size = 6;
    inodes[EFUSE_IDS].size = 28;

    assert(nv_private_cold_patch_read(&record) == -ENODEV);
    assert(nv_private_file_access(NV_DATA_ROOT_PATH "/modem_nv/nv_rdwr.bin", 0) == -ENODEV);
    assert(nv_private_cold_patch_write(&record) == -ENODEV);
    assert(nv_storage_read(NV_BACK_SEC_NAME, 0, &byte, 1) == (u32)-ENODEV);
    assert(bsp_blk_size(NV_BACK_SEC_NAME, &capacity) == -ENODEV && capacity == 123);
    assert(nv_private_dcxo_read(&ctrim, &c2_fix) == -ENODEV && !ctrim && !c2_fix);
    assert(pmic_dcxo_init() == -ENODEV && !dcxo_modem_reads);
    assert(mdrv_efuse_get_chipid(chip_id, sizeof(chip_id)) == -ENODEV && !chip_id[0]);
    dir.i_mode |= 0040;
    expect_unwind(&root_path, -EINVAL);
    dir.i_mode &= ~0040;
    lookup_failure = 4;
    expect_unwind(&root_path, -ENOENT);
    lookup_failure = COLD_PATCH;
    expect_unwind(&root_path, -ENOENT);
    lookup_failure = DCXO;
    expect_unwind(&root_path, -ENOENT);
    lookup_failure = EFUSE_IDS;
    expect_unwind(&root_path, -ENOENT);
    lookup_failure = -1;
    inodes[DCXO].encrypted = true;
    expect_unwind(&root_path, -EINVAL);
    inodes[DCXO].encrypted = false;
    inodes[DCXO].size--;
    expect_unwind(&root_path, -EINVAL);
    inodes[DCXO].size++;
    short_io = true;
    expect_unwind(&root_path, -EIO);
    short_io = false;
    dcxo_read_error = -EACCES;
    expect_unwind(&root_path, -EACCES);
    dcxo_read_error = 0;
    inodes[COLD_PATCH].size--;
    expect_unwind(&root_path, -EINVAL);
    inodes[COLD_PATCH].size++;
    open_failure = 2;
    expect_unwind(&root_path, -EACCES);
    open_failure = -1;
    crossed_mount = 2;
    expect_unwind(&root_path, -EINVAL);
    crossed_mount = -1;
    inodes[2].i_nlink = 2;
    expect_unwind(&root_path, -EINVAL);
    inodes[2].i_nlink = 1;
    inodes[2].encrypted = true;
    expect_unwind(&root_path, -EINVAL);
    inodes[2].encrypted = false;
    inodes[2].i_mode = S_IFBLK | 0600;
    expect_unwind(&root_path, -EINVAL);
    inodes[2].i_mode = S_IFREG | 0600;
    inodes[2].size--;
    expect_unwind(&root_path, -EINVAL);
    inodes[2].size++;

    bind_through_handoff(&root_path);
    assert(nv_private_storage_ready());
    assert(opens - closes == BACKING_COUNT - 2 && path_refs == 1);
    assert(!backings[DCXO].opened && !backings[EFUSE_IDS].opened);
    test_efuse();
    assert(nv_private_dcxo_read(NULL, &c2_fix) == -EINVAL);
    assert(nv_private_dcxo_read(&ctrim, &c2_fix) == 0 && ctrim == 0x1234 && c2_fix == 0x5678);
    assert(pmic_dcxo_init() == 0 && dcxo_modem_reads == 2 && !dcxo_warnings && dcxo_matches == 1);
    dcxo_modem_failed = true;
    assert(pmic_dcxo_init() == -EIO && dcxo_modem_reads == 3 && !dcxo_warnings);
    dcxo_modem_failed = false;
    dcxo_modem_mismatch = true;
    assert(pmic_dcxo_init() == 0 && dcxo_modem_reads == 5 && dcxo_warnings == 1 && dcxo_matches == 1);
    assert(nv_private_dcxo_read(&ctrim, &c2_fix) == 0 && ctrim == 0x1234 && c2_fix == 0x5678);
    assert(nv_private_storage_init(&root_path, &tree) == -EALREADY);
    assert(bsp_blk_size(NV_BACK_SEC_NAME, &capacity) == 0 && capacity == SZ_16M);
    assert(bsp_blk_size(NV_COLD_SEC_NAME, &capacity) == 0 && capacity == SZ_4M);
    assert(bsp_blk_size("modem_secure", &capacity) == -ENOENT && capacity == SZ_4M);
    assert(bsp_blk_size(NV_COLD_SEC_NAME, NULL) == -EINVAL);
    assert(bsp_blk_write("/dev/block/sdd9", 0, &byte, 1) == -ENOENT);
    assert(bsp_blk_read(NV_COLD_SEC_NAME, SZ_4M, &byte, 1) == -ERANGE);
    assert(bsp_blk_erase(NV_COLD_SEC_NAME) == 0 && !writes);
    assert(bsp_blk_erase("modem_fw") == -ENOENT);
    test_working_files();
    test_working_updates();
    test_image_recovery();
    test_backup_marker();
    test_backup_flush();
    assert(nv_storage_read("modem_secure", 0, &byte, 1) == (u32)-ENOENT);
    assert(nv_storage_write("../../dev/block/sdd9", 0, &byte, 1) == (u32)-ENOENT);
    assert(nv_storage_read(NV_BACK_SEC_NAME, -1, &byte, 1) == (u32)-EINVAL);
    assert(nv_storage_read(NV_BACK_SEC_NAME, SZ_16M, &byte, 1) == (u32)-ERANGE);
    assert(nv_storage_write(NV_BACK_SEC_NAME, SZ_16M - 1, &byte, 2) == (u32)-ERANGE);
    assert(nv_storage_write(NV_BACK_SEC_NAME, 1, &byte, SIZE_MAX) == (u32)-ERANGE);
    assert(nv_storage_read(NV_COLD_SEC_NAME, SZ_4M, &byte, 1) == (u32)-ERANGE);
    assert(!reads && !writes);
    assert(bsp_blk_read(NV_COLD_SEC_NAME, SZ_4M - 1, &byte, 1) == 0 && byte == 4);
    assert(nv_storage_read(NV_DLOAD_CUST_SEC_NAME, 0, &byte, 1) == 0 && byte == 2);
    inodes[2].size--;
    assert(bsp_blk_size(NV_DLOAD_CUST_SEC_NAME, &capacity) == -EIO && capacity == SZ_4M);
    assert(nv_storage_read(NV_DLOAD_CUST_SEC_NAME, 0, &byte, 1) == (u32)-EIO);
    inodes[2].size++;
    short_io = true;
    assert(nv_storage_read(NV_DLOAD_CUST_SEC_NAME, 0, &byte, 1) == (u32)-EIO);
    assert(nv_storage_write(NV_BACK_SEC_NAME, SZ_16M - 1, &byte, 1) == (u32)-EIO);
    assert(writes == 1 && !syncs);
    short_io = false;
    fail_sync = true;
    assert(nv_storage_write(NV_BACK_SEC_NAME, SZ_16M - 1, &byte, 1) == (u32)-EIO);
    fail_sync = false;
    assert(bsp_blk_write(NV_BACK_SEC_NAME, SZ_16M - 1, &byte, 1) == 0);
    assert(writes == 3 && syncs == 2 && reads == 3);
    assert(nv_storage_read("cold-patch.bin", 0, &byte, 1) == (u32)-ENOENT);
    short_io = true;
    assert(nv_private_cold_patch_read(&record) == -EIO && !record.bytes[0]);
    short_io = false;
    assert(nv_private_cold_patch_read(&record) == 0);
    for (unsigned int i = 0; i < sizeof(record); i++)
        assert(record.bytes[i] == COLD_PATCH);
    assert(nv_private_cold_patch_write(&record) == 0);
    assert(writes == 4 && syncs == 3);
    fail_sync = true;
    assert(nv_private_cold_patch_write(&record) == -EIO);
    assert(nv_private_cold_patch_read(&record) == -EIO);
    assert(nv_private_cold_patch_write(&record) == -EIO);
    assert(writes == 5 && syncs == 4 && reads == 5);
    puts("Private NV handoff, A/B recovery, backup marker, short I/O, sync and cold-patch checks passed");
    return 0;
}
