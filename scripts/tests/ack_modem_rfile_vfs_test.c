// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "../../device/huawei/lya/ack/android-init/lya-modem-mount-paths.h"

typedef uint8_t u8;
typedef uint32_t u32;
typedef int32_t s32;
typedef unsigned int atomic_t;
typedef enum { MDRV_RESET_CB_BEFORE, MDRV_RESET_RESETTING, MDRV_RESET_CB_AFTER } DRV_RESET_CB_MOMENT_E;

#define ARRAY_SIZE(x) (sizeof(x) / sizeof((x)[0]))
#define MODEM_LOG_ROOT "/data/hisi_logs/modem_log"
#define BIT(n) (1U << (n))
#define GENMASK(hi, lo) ((BIT((hi) + 1) - 1) & ~(BIT(lo) - 1))
#define DEFINE_MUTEX(name) bool name
#define DECLARE_WAIT_QUEUE_HEAD(name) unsigned int name
#define ATOMIC_INIT(value) (value)
#define atomic_or(bits, pointer) (*(pointer) |= (bits))
#define READ_ONCE(value) (value)
#define WRITE_ONCE(value, new) ((value) = (new))
#define smp_store_release(pointer, value) (*(pointer) = (value))
#define smp_load_acquire(pointer) (*(pointer))
#define ERR_PTR(err) ((void *)(intptr_t)(err))
#define PTR_ERR(pointer) ((int)(intptr_t)(pointer))
#define IS_ERR(pointer) ((uintptr_t)(pointer) >= (uintptr_t)-4095)
#define MNT_NODEV BIT(0)
#define MNT_NOSUID BIT(1)
#define MNT_NOEXEC BIT(2)
#define LOOKUP_DIRECTORY BIT(3)
#define LOOKUP_NO_SYMLINKS BIT(4)
#define LOOKUP_NO_XDEV BIT(5)
#define LOOKUP_BENEATH BIT(6)
#define EXT4_SUPER_MAGIC 0xef53
#define F2FS_SUPER_MAGIC 0xf2f52010

struct inode { bool encrypted; };
struct dentry { struct inode inode; const char *name; unsigned int refs; };
struct disk { const char *disk_name; };
struct block_device { struct disk *bd_disk; int number; bool readonly; };
struct super_block { struct dentry *s_root; struct block_device *s_bdev; u32 s_magic; bool readonly; };
struct mount { struct dentry *mnt_root; struct super_block *mnt_sb; u32 mnt_flags; bool readonly; };
struct path { struct dentry *dentry; struct mount *mnt; };

static struct disk ufs = { "sdd" };
static struct dentry roots[] = {
	{ .name = "/" },
	{ .name = "/unencrypted/lya-ack/modem-secure-v1/working" },
	{ .name = "/unencrypted/lya-ack/modem-nv-v1/nv-tree" },
};
static struct block_device fw = { &ufs, 47, true }, data = { &ufs, 67, false };
static struct super_block firmware = { &roots[0], &fw, EXT4_SUPER_MAGIC, true };
static struct super_block userdata = { NULL, &data, F2FS_SUPER_MAGIC, false };
static struct mount mounts[] = {
	{ &roots[0], &firmware, 7, true }, { &roots[1], &userdata, 7, false },
	{ &roots[2], &userdata, 7, false },
};
static unsigned int lookups;

static unsigned int bdev_partno(struct block_device *bdev) { return bdev->number; }
static bool bdev_read_only(struct block_device *bdev) { return bdev->readonly; }
static bool __mnt_is_readonly(struct mount *mnt) { return mnt->readonly; }
static bool sb_rdonly(struct super_block *sb) { return sb->readonly; }
static struct inode *d_inode(struct dentry *de) { return &de->inode; }
static bool IS_ENCRYPTED(struct inode *inode) { return inode->encrypted; }
static char *dentry_path_raw(struct dentry *dentry, char *out, size_t length)
{
	assert(strlen(dentry->name) < length);
	return strcpy(out, dentry->name);
}
static void path_get(struct path *path) { path->dentry->refs++; }
static void path_put(struct path *path) { assert(path->dentry->refs); path->dentry->refs--; }
static void mutex_lock(bool *held) { assert(!*held); *held = true; }
static void mutex_unlock(bool *held) { assert(*held); *held = false; }

static int kern_path(const char *name, unsigned int flags, struct path *path)
{
	static const char *const names[] = {
		LYA_MODEM_FIRMWARE_MOUNT, LYA_MODEM_SECURE_MOUNT, LYA_MODEM_NV_MOUNT,
	};

	assert(flags == (LOOKUP_DIRECTORY | LOOKUP_NO_SYMLINKS));
	for (unsigned int i = 0; i < ARRAY_SIZE(names); i++) {
		if (!strcmp(name, names[i])) {
			*path = (struct path){&roots[i], &mounts[i]};
			path_get(path);
			return 0;
		}
	}
	return -ENOENT;
}

static int vfs_path_lookup(struct dentry *dentry, struct mount *mnt, const char *name,
			   unsigned int flags, struct path *path)
{
	assert(mnt == &mounts[2] && dentry == &roots[2] && !strcmp(name, "SC/item"));
	assert(flags == (LOOKUP_DIRECTORY | LOOKUP_NO_XDEV | LOOKUP_NO_SYMLINKS | LOOKUP_BENEATH));
	lookups++;
	return -ELOOP;
}

#include "rfile-roots.inc"

#define RFILE_CCORE_ICC_RD_CHAN 0x10000
#define RFILE_MCORE_ICC_RD_CHAN 0x50007
#define BSP_OK 0
#define BSP_ERROR (-1)
enum { EN_RFILE_INIT_INVALID, EN_RFILE_INIT_SUSPEND_WAIT, EN_RFILE_INIT_FINISH };
struct list_head { void *entry; };
struct fp_list { int fp; struct list_head stlist; };
struct dir_list { int dp; struct list_head stlist; };
static struct { int eInitFlag; struct list_head fplist, dplist; } g_stRfileMain;
static struct fp_list file = { .fp = 101 };
static struct dir_list directory = { .dp = 102 };
#define list_for_each_entry_safe(pos, next, head, member) \
	for ((pos) = (head)->entry, (next) = NULL; (pos); (pos) = (next))
static void Rfile_Free(void *pointer) { assert(pointer == &file || pointer == &directory); }
struct wakeup_source { int active; };
struct task_struct { int active; };
static struct wakeup_source wakeup;
static struct task_struct task;
static bool icc_ready, thread_fail, wakeup_fail;
static unsigned int registrations, unregistered, source_released, closed;
static u32 fail_channel;
static s32 (*registered_callback)(u32, u32, void *);

static bool bsp_icc_ready(void) { return icc_ready; }
static int rfile_TaskProc(void *unused) { return 0; }
static s32 rfile_lpmcallback(int unused) { return 0; }
static void bsp_icc_debug_register(u32 chan, s32 (*callback)(int), int data)
{
	assert(chan == RFILE_CCORE_ICC_RD_CHAN && callback == rfile_lpmcallback && !data);
}
static void adp_rfile_init(void) { assert(registrations == 2); }
static void INIT_LIST_HEAD(struct list_head *list) { list->entry = NULL; }
static void wake_up(unsigned int *wait) { (*wait)++; }
static struct wakeup_source *wakeup_source_register(void *dev, const char *name)
{
	assert(!dev && !strcmp(name, "balong-rfile") && !registrations);
	return wakeup_fail ? NULL : &wakeup;
}
static void wakeup_source_unregister(struct wakeup_source *source)
{
	assert(source == &wakeup && !registrations);
	source_released++;
}

static int bsp_icc_event_register(u32 chan, s32 (*callback)(u32, u32, void *),
				  void *arg1, void *arg2, void *arg3)
{
	assert(!arg1 && !arg2 && !arg3);
	if (fail_channel == chan)
		return -EIO;
	assert(chan == (registrations ? RFILE_MCORE_ICC_RD_CHAN : RFILE_CCORE_ICC_RD_CHAN));
	registered_callback = callback;
	registrations++;
	return 0;
}

static void bsp_icc_event_unregister(u32 chan)
{
	assert(chan == (registrations == 2 ? RFILE_MCORE_ICC_RD_CHAN : RFILE_CCORE_ICC_RD_CHAN));
	registrations--;
	unregistered++;
}
static struct task_struct *kthread_run(int (*fn)(void *), void *arg, const char *name)
{
	assert(fn == rfile_TaskProc && !arg && !strcmp(name, "balong-rfile") && registrations == 2);
	return thread_fail ? ERR_PTR(-ENOMEM) : &task;
}
static void list_del(struct list_head *entry)
{
	if (entry == &file.stlist)
		g_stRfileMain.fplist.entry = NULL;
	else {
		assert(entry == &directory.stlist);
		g_stRfileMain.dplist.entry = NULL;
	}
}

static void bsp_close(int handle)
{
	assert(handle == file.fp && g_stRfileMain.eInitFlag == EN_RFILE_INIT_SUSPEND_WAIT);
	closed++;
}
static void bsp_closedir(int handle)
{
	assert(handle == directory.dp && g_stRfileMain.eInitFlag == EN_RFILE_INIT_SUSPEND_WAIT);
	closed++;
}

#include "rfile-lifecycle.inc"

int main(void)
{
	static struct rfile_name name;
	struct path path;

	assert(rfile_name_parse("/vendor/modem/modem_fw/modem.img", &name) == 0);
	assert(name.root == RFILE_FIRMWARE && !strcmp(name.relative, "modem.img"));
	assert(rfile_name_parse("/modem_secure/", &name) == 0);
	assert(name.root == RFILE_SECURE && !*name.relative);
	assert(rfile_name_parse(MODEM_LOG_ROOT "/log1", &name) == 0);
	assert(name.root == RFILE_SECURE && !strcmp(name.relative, ".rfile-logs/log1"));
	assert(rfile_name_parse("/mnt/modem/mnvm2:0/SC/item", &name) == 0);
	assert(name.root == RFILE_NV && !strcmp(name.relative, "SC/item"));
	assert(rfile_name_parse("/modem_secure-other/x", &name) == -EACCES);
	assert(rfile_name_parse("/modem_secure/a/../../b", &name) == -EACCES);
	assert(rfile_name_parse("/modem_secure/a//b", &name) == -EACCES);
	assert(rfile_name_parse("/modem_secure//", &name) == -EACCES);
	assert(rfile_name_parse("/modem_secure/a/.", &name) == -EACCES);
	assert(rfile_name_parse("/modem_secure/.rfile-logs", &name) == -EACCES);
	assert(rfile_name_parse("/mnt/modem/mnvm2:0/modem_nv/nv_rdwr.bin", &name) == -EACCES);
	assert(rfile_lookup(RFILE_NV, "", 0, &path) == -EAGAIN);

	roots[1].name = "/unencrypted/lya-ack/modem-secure-v1/seed";
	assert(rfile_vfs_init() == -EXDEV && !roots[0].refs && !roots[1].refs);
	roots[1].name = "/unencrypted/lya-ack/modem-secure-v1/working";
	roots[2].inode.encrypted = true;
	assert(rfile_vfs_init() == -EXDEV && !roots[0].refs && !roots[1].refs && !roots[2].refs);
	roots[2].inode.encrypted = false;
	fw.readonly = false;
	assert(rfile_vfs_init() == -EXDEV && !roots[0].refs);
	fw.readonly = true;
	assert(rfile_vfs_init() == 0 && roots[0].refs == 1 && roots[1].refs == 1 && roots[2].refs == 1);
	assert(rfile_lookup(RFILE_NV, "SC/item", LOOKUP_DIRECTORY, &path) == -ELOOP && lookups == 1);
	assert(rfile_lookup(RFILE_FIRMWARE, "", LOOKUP_DIRECTORY, &path) == 0);
	assert(path.dentry == &roots[0] && roots[0].refs == 2);
	path_put(&path);

	assert(bsp_rfile_init() == -EAGAIN && bsp_rfile_reset_cb(MDRV_RESET_CB_BEFORE, 0) == -ENODEV);
	icc_ready = true;
	wakeup_fail = true;
	assert(bsp_rfile_init() == -ENOMEM && !registrations);
	wakeup_fail = false;
	fail_channel = RFILE_MCORE_ICC_RD_CHAN;
	assert(bsp_rfile_init() == -EIO && !registrations && unregistered == 1 && source_released == 1);
	fail_channel = 0;
	thread_fail = true;
	assert(bsp_rfile_init() == -ENOMEM && !registrations && unregistered == 3 && source_released == 2);
	thread_fail = false;
	assert(!bsp_rfile_init() && !bsp_fs_ok() && registrations == 2);
	assert(bsp_rfile_init() == -EALREADY);
	rfile_pending = 0;
	assert(registered_callback(RFILE_MCORE_ICC_RD_CHAN, 1, NULL) == BSP_OK && rfile_pending == 2);
	assert(registered_callback(0, 1, NULL) == BSP_ERROR && rfile_pending == 2);
	g_stRfileMain.fplist.entry = &file;
	g_stRfileMain.dplist.entry = &directory;
	assert(bsp_rfile_reset_cb(MDRV_RESET_CB_BEFORE, 0) == 0 && bsp_fs_ok() == -ENODEV && closed == 2);
	assert(!g_stRfileMain.fplist.entry && !g_stRfileMain.dplist.entry);
	assert(!bsp_rfile_reset_cb(MDRV_RESET_RESETTING, 0) && !bsp_fs_ok() && rfile_pending == 3);
	assert(!bsp_rfile_reset_cb(MDRV_RESET_CB_AFTER, 0) && closed == 2);
	puts("RFILE aliases, mount identity, callback rollback and reset quiescence passed");
	return 0;
}
