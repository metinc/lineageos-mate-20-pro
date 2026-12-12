// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <ctype.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>

#include "../../device/huawei/lya/ack/android-init/lya-modem-mount-paths.h"

#define bsp_err(...) do {} while (0)
#define NV_DATA_ROOT_PATH LYA_MODEM_NV_MOUNT
#define MODEM_IMAGE_PATH LYA_MODEM_FIRMWARE_MOUNT "/"
#define BSP_BOARD_TYPE_SFT 1
#define LOOKUP_DIRECTORY 1
#define LOOKUP_NO_SYMLINKS 2
#define F2FS_SUPER_MAGIC 0xf2f52010
#define EXT4_SUPER_MAGIC 0xef53
#define MNT_NODEV 1
#define MNT_NOSUID 2
#define MNT_NOEXEC 4
#define GFP_KERNEL 0

struct device {};
struct device_node {};
struct device_attribute {};
struct dentry {};
struct gendisk { const char *disk_name; };
struct block_device { struct gendisk *bd_disk; int part; bool ro; };
struct super_block { unsigned long s_magic; struct block_device *s_bdev; bool ro; };
struct vfsmount {
    struct super_block *mnt_sb;
    struct dentry *mnt_root;
    unsigned int mnt_flags;
    bool ro;
};
struct path { struct vfsmount *mnt; struct dentry *dentry; };
struct fs_struct { bool android_paths; };
struct task_struct { struct fs_struct *fs; };
struct completion { bool done; };
typedef struct { int board_type; } BSP_VERSION_INFO_S;

static struct gendisk disk = { "sdd" };
static struct block_device dev = { &disk, 67, false };
static struct super_block super = { F2FS_SUPER_MAGIC, &dev, false };
static struct dentry directory, foreign_directory;
static struct vfsmount mount = { &super, &directory, 7, false };
static struct path tree = { &mount, &directory };
static struct block_device firmware_dev = { &disk, 47, true };
static struct super_block firmware_super = { EXT4_SUPER_MAGIC, &firmware_dev, true };
static struct vfsmount firmware_mount = { &firmware_super, &directory, 7, true };
static struct path firmware = { &firmware_mount, &directory };
static BSP_VERSION_INFO_S version;
static int path_refs, fail_step, step, fail_mount, sleeps, cases;
static bool nv_ready = true;
static struct device_node chosen;
static const char *bootargs = "enter_recovery=1 recovery_update=0 androidboot.mode=normal";
static bool missing_chosen, alloc_fail;
static int chosen_refs;
static bool shared_ddr_ready = true, icc_ready = true, reset_ready = true;
static bool modem_start_lock, modem_start_attempted;
static struct fs_struct writer_fs = { true }, initial_worker_fs;
static struct task_struct writer = { &writer_fs }, worker;
static struct task_struct *current = &writer;
static bool copy_fs_fail, kthread_fail;
static int fs_copies;
static int (*thread_fn)(void *);
static void *thread_arg;

#define IS_ERR(task) ((intptr_t)(task) < 0)
#define PTR_ERR(task) ((intptr_t)(task))
#define kthread_complete_and_exit(completion, code) \
    do { (completion)->done = true; return (code); } while (0)

static struct fs_struct *copy_fs_struct(struct fs_struct *fs)
{
    assert(current == &writer && fs == &writer_fs);
    if (copy_fs_fail)
        return NULL;
    struct fs_struct *copy = malloc(sizeof(*copy));
    assert(copy);
    *copy = *fs;
    fs_copies++;
    return copy;
}

static void free_fs_struct(struct fs_struct *fs)
{
    assert(fs->android_paths && fs_copies == 1);
    fs_copies--;
    free(fs);
}

static void exit_fs(struct task_struct *task)
{
    assert(current == &worker && task == current && task->fs == &initial_worker_fs);
    task->fs = NULL;
}

static void task_lock(struct task_struct *task) { assert(task == &worker); }
static void task_unlock(struct task_struct *task) { assert(task == &worker); }
static void init_completion(struct completion *done) { done->done = false; }
static void wait_for_completion(struct completion *done) { assert(done->done); }

static struct task_struct *kthread_create(int (*fn)(void *), void *arg, const char *name)
{
    assert(!strcmp(name, "modem_sysboot_start") && !modem_start_attempted);
    assert(current == &writer && fs_copies == 1);
    if (kthread_fail)
        return (struct task_struct *)(intptr_t)-EAGAIN;
    thread_fn = fn;
    thread_arg = arg;
    worker.fs = &initial_worker_fs;
    return &worker;
}

static void wake_up_process(struct task_struct *task)
{
    assert(task == &worker && modem_start_attempted);
    current = &worker;
    assert(thread_fn(thread_arg) == 0);
    free_fs_struct(worker.fs);
    worker.fs = NULL;
    current = &writer;
}

static bool mutex_trylock(bool *locked)
{
    if (*locked) return false;
    *locked = true;
    return true;
}

static void mutex_unlock(bool *locked) { assert(*locked); *locked = false; }
static bool sysfs_streq(const char *a, const char *b)
{
    return !strcmp(a, b) || (!strcmp(b, "1") && !strcmp(a, "1\n"));
}
static struct device_node *of_find_node_by_path(const char *path)
{
    assert(!strcmp(path, "/chosen"));
    if (missing_chosen)
        return NULL;
    chosen_refs++;
    return &chosen;
}

static int of_property_read_string(struct device_node *node, const char *key, const char **value)
{
    assert(node == &chosen && !strcmp(key, "bootargs"));
    if (!bootargs)
        return -EINVAL;
    *value = bootargs;
    return 0;
}

static void of_node_put(struct device_node *node)
{
    if (node) {
        assert(node == &chosen && chosen_refs > 0);
        chosen_refs--;
    }
}

static char **argv_split(int flags, const char *input, int *argc)
{
    char **args;
    char *text, *save, *token;
    size_t count = 0;

    assert(flags == GFP_KERNEL && !argc);
    if (alloc_fail)
        return NULL;
    args = calloc(strlen(input) + 2, sizeof(*args));
    text = strdup(input);
    assert(args && text);
    args[count++] = text;
    for (token = strtok_r(text, " \t\n\r\v\f", &save); token;
         token = strtok_r(NULL, " \t\n\r\v\f", &save))
        args[count++] = token;
    return args + 1;
}

static void argv_free(char **args)
{
    free(args[-1]);
    free(args - 1);
}

static int kstrtouint(const char *text, unsigned int base, unsigned int *value)
{
    unsigned long result;
    char *end;

    if (*text == '-' || isspace((unsigned char)*text))
        return -EINVAL;
    errno = 0;
    result = strtoul(text, &end, base);
    if (end == text || *end || errno || result > UINT_MAX)
        return -EINVAL;
    *value = result;
    return 0;
}
static bool nv_private_storage_ready(void) { return nv_ready; }
static bool bsp_shared_mem_ready(void) { return shared_ddr_ready; }
static bool bsp_icc_ready(void) { return icc_ready; }
static bool bsp_reset_ready(void) { return reset_ready; }
static int bdev_partno(struct block_device *bdev) { return bdev->part; }
static bool bdev_read_only(struct block_device *bdev) { return bdev->ro; }
static bool __mnt_is_readonly(struct vfsmount *mnt) { return mnt->ro; }
static bool sb_rdonly(struct super_block *sb) { return sb->ro; }
static int kern_path(const char *name, int flags, struct path *out)
{
    assert(flags == (LOOKUP_DIRECTORY | LOOKUP_NO_SYMLINKS));
    int idx;
    if (!strcmp(name, NV_DATA_ROOT_PATH)) idx = 1;
    else if (!strcmp(name, LYA_MODEM_SECURE_MOUNT)) idx = 2;
    else {
        assert(!strcmp(name, MODEM_IMAGE_PATH));
        idx = 3;
    }
    if (idx == fail_mount) return -ENOENT;
    *out = idx == 3 ? firmware : tree;
    path_refs++;
    return 0;
}
static void path_put(struct path *path) { assert(path->mnt && path_refs > 0); path_refs--; }
static const BSP_VERSION_INFO_S *bsp_get_version_info(void) { return &version; }
static void ssleep(int seconds) { assert(seconds == 60 && !step); sleeps++; }
static int pass_step(int expected)
{
    assert(modem_start_lock && modem_start_attempted);
    assert(current == &worker && current->fs->android_paths);
    assert(++step == expected);
    return step == fail_step ? 42 : 0;
}
static int modem_rfile_init(void) { return pass_step(1); }
static int modem_nv_init(void) { return pass_step(2); }
static int VOS_ModuleInit(void) { return pass_step(3); }
static int bsp_load_modem_images(void) { return pass_step(4); }
static int pmic_dcxo_init(void) { return pass_step(5); }
static int bsp_load_notify_ccpu_start(void) { return pass_step(6); }

#include "modem-phone-start.inc"

static void expect(const char *request, int result)
{
    assert(modem_sysboot_start_store(NULL, NULL, request, strlen(request)) == result);
    assert(path_refs == 0 && chosen_refs == 0);
    assert(fs_copies == 0 && current == &writer);
    cases++;
}

static void prerequisite_error(void)
{
    expect("1\n", -EAGAIN);
    assert(!modem_start_attempted && !step && !modem_start_lock);
}

int main(void)
{
    expect("2\n", -EINVAL);
    modem_start_lock = true;
    expect("1", -EBUSY);
    assert(modem_start_lock);
    modem_start_lock = false;
    const char *blocked_modes[] = {
        NULL, "recovery_update=1", "recovery_update=bad", "recovery_update=bogus",
        "recovery_update", "recovery_update=", "recovery_update=0 recovery_update=1",
        "\"recovery_update=1\"", "androidboot.mode=charger", "androidboot.mode=recovery",
        "androidboot.mode", "androidboot.mode=", "androidboot.mode=charger androidboot.mode=normal",
    };
    for (size_t i = 0; i < sizeof(blocked_modes) / sizeof(*blocked_modes); i++) {
        bootargs = blocked_modes[i];
        expect("1", -EPERM);
        assert(!modem_start_attempted && !step && !modem_start_lock);
    }
    bootargs = "enter_recovery=1 recovery_update=0x0000 androidboot.mode=normal";
    missing_chosen = true;
    expect("1", -EPERM);
    missing_chosen = false;
    alloc_fail = true;
    expect("1", -EPERM);
    alloc_fail = false;
    nv_ready = false;
    prerequisite_error();
    nv_ready = true;
    shared_ddr_ready = false;
    prerequisite_error();
    shared_ddr_ready = true;
    icc_ready = false;
    prerequisite_error();
    icc_ready = true;
    reset_ready = false;
    prerequisite_error();
    reset_ready = true;
    for (fail_mount = 1; fail_mount <= 2; fail_mount++)
        prerequisite_error();
    fail_mount = 0;
    tree.dentry = &foreign_directory;
    prerequisite_error();
    tree.dentry = &directory;
    super.s_magic = 0;
    prerequisite_error();
    super.s_magic = F2FS_SUPER_MAGIC;
    super.s_bdev = NULL;
    prerequisite_error();
    super.s_bdev = &dev;
    dev.part = 3;
    prerequisite_error();
    dev.part = 67;
    disk.disk_name = "sdc";
    prerequisite_error();
    disk.disk_name = "sdd";
    mount.ro = true;
    prerequisite_error();
    mount.ro = false;
    dev.ro = true;
    prerequisite_error();
    dev.ro = false;
    mount.mnt_flags &= ~MNT_NOEXEC;
    prerequisite_error();
    mount.mnt_flags |= MNT_NOEXEC;
    fail_mount = 3;
    expect("1", -ENOENT);
    assert(!modem_start_attempted && !step && !modem_start_lock);
    fail_mount = 0;
    firmware_dev.part = 67;
    expect("1", -ENODEV);
    firmware_dev.part = 47;
    firmware_dev.ro = false;
    expect("1", -ENODEV);
    firmware_dev.ro = true;
    firmware_super.ro = false;
    expect("1", -ENODEV);
    firmware_super.ro = true;
    firmware_mount.mnt_flags &= ~MNT_NOEXEC;
    expect("1", -ENODEV);
    firmware_mount.mnt_flags |= MNT_NOEXEC;
    assert(!modem_start_attempted && !step && !modem_start_lock);

    copy_fs_fail = true;
    expect("1", -ENOMEM);
    assert(!modem_start_attempted && !step && !modem_start_lock);
    copy_fs_fail = false;
    kthread_fail = true;
    prerequisite_error();
    kthread_fail = false;

    for (fail_step = 1; fail_step <= 6; fail_step++) {
        bool dcxo_failed = fail_step == 5;
        int last_step = dcxo_failed ? 6 : fail_step;

        expect("1", dcxo_failed ? 1 : -EIO);
        assert(step == last_step && modem_start_attempted && !modem_start_lock);
        expect("1", -EALREADY);
        assert(step == last_step);
        modem_start_attempted = false;
        step = 0;
    }
    bootargs = "loglevel=8 maxcpus=1";
    version.board_type = BSP_BOARD_TYPE_SFT;
    expect("1\n", 2);
    assert(step == 6 && modem_start_attempted && !modem_start_lock && sleeps == 1);
    expect("1", -EALREADY);
    printf("%d phone modem startup gate and failure cases passed\n", cases);
}
