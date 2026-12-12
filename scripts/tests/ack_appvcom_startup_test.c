/* Exercise the actual patched startup/open functions with injected kernel API
 * failures. These stand-ins model resource ownership, not the kernel/VFS ABI.
 */
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define __init
#define APP_VCOM_MAX_NUM 64
#define APP_VCOM_DEV_INDEX_BUTT APP_VCOM_MAX_NUM
#define FEATURE_ON 1
#define FEATURE_OFF 0
#define FEATURE_VCOM_EXT 1
#ifndef FEATURE_DEBUG_APP_PORT
#define FEATURE_DEBUG_APP_PORT 1
#endif
#define VOS_VOID void
#define VOS_INT int
#define VOS_UINT unsigned int
#define VOS_UINT8 uint8_t
#define VOS_NULL_PTR NULL
#define VOS_ERROR (-1)
#define VOS_TRUE 1
#define VOS_OK 0
#define APP_VCOM_EVT_OPEN 0
#define GFP_KERNEL 0
#define THIS_MODULE NULL
#define MKDEV(major, minor) (((major) << 16) | (minor))
#define MAJOR(devno) ((unsigned int)(devno) >> 16)
#define MINOR(devno) ((unsigned int)(devno) & 65535)
#define ERR_PTR(error) ((void *)(intptr_t)(error))
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
#define smp_load_acquire(ptr) __atomic_load_n(ptr, __ATOMIC_ACQUIRE)
#define smp_store_release(ptr, value) __atomic_store_n(ptr, value, __ATOMIC_RELEASE)
#define scnprintf snprintf
#define APP_VCOM_ERR_LOG(...) ((void)0)
#define APP_VCOM_TRACE_ERR(...) ((void)0)
#define APP_VCOM_TRACE_INFO(...) ((void)0)

struct mutex { bool initialized, locked; };
struct semaphore { int count; };
typedef struct { bool initialized; } wait_queue_head_t;
#define DEFINE_MUTEX(name) struct mutex name = { .initialized = true }
struct wakeup_source { unsigned int active; };
struct class { unsigned int present; };
struct device { unsigned int present; };
struct inode { unsigned int devno; };
struct file { void *private_data; };
struct file_operations {
    int (*open)(struct inode *, struct file *);
};
struct kobject { unsigned int refs; };
struct cdev {
    struct kobject kobj;
    const struct file_operations *ops;
    void *owner;
    unsigned int dev;
    bool added;
};
typedef struct {
    struct cdev *pstAppVcomDev;
    unsigned char *pucAppVcomMem, *pucWrtBuffer;
    wait_queue_head_t Read_Wait, Write_Wait;
    struct semaphore stMsgSendSem, stWrtSem;
    struct mutex stMutex;
    struct wakeup_source *stRdWakeLock;
    char acWakeLockName[32];
    unsigned int ulIsDeviceOpen;
} APP_VCOM_DEV_ENTITY_STRU;
typedef struct {
    APP_VCOM_DEV_ENTITY_STRU *pstAppVcomDevEntity;
    unsigned int ulAppVcomMajorId;
    char aucAppVcomName[32];
    int (*pEventFunc)(unsigned int);
} APP_VCOM_DEV_CTX_STRU;

static APP_VCOM_DEV_CTX_STRU g_astVcomCtx[APP_VCOM_MAX_NUM];
static struct { unsigned int ulAppVcomMemSize; } g_astAppVcomCogfigTab[APP_VCOM_MAX_NUM];
static bool g_appvcom_ready;
static unsigned int step, fail_at, pending_count, early_open_checks;
static unsigned int live_blocks, live_regions, live_classes, live_devices, live_ws, live_cdevs;
static bool fallback;
static struct cdev *pending[APP_VCOM_MAX_NUM];

int APP_VCOM_Open(struct inode *, struct file *);
static const struct file_operations g_stOperations_Fops = { .open = APP_VCOM_Open };

static bool inject(void) { return ++step == fail_at; }
static void *allocate(size_t bytes)
{
    void *p = calloc(1, bytes);
    assert(p);
    live_blocks++;
    return p;
}
static void kfree(void *p)
{
    if (p) {
        assert(live_blocks);
        live_blocks--;
        free(p);
    }
}
static void *kmalloc(size_t bytes, int flags)
{
    (void)flags;
    return inject() ? NULL : allocate(bytes);
}
#define kzalloc kmalloc
static void mutex_init(struct mutex *m) { m->initialized = true; }
static void mutex_lock(struct mutex *m)
{
    assert(m->initialized && !m->locked);
    m->locked = true;
}
static void mutex_unlock(struct mutex *m) { assert(m->locked); m->locked = false; }
static void sema_init(struct semaphore *s, int count) { s->count = count; }
static void init_waitqueue_head(wait_queue_head_t *w) { w->initialized = true; }
static bool APP_VCOM_IsDebugAppPort(unsigned int index) { return index % 7 == 3; }
static bool static_buffer(unsigned int index) { return index % 3 != 1; }
#define APPVCOM_STATIC_MALLOC_MEMORY(index) static_buffer(index)
#define APPVCOM_DYNAMIC_MALLOC_MEMORY(index) (!static_buffer(index))
static void APP_VCOM_InitSpecCtx(unsigned int index)
{
    g_astVcomCtx[index].ulAppVcomMajorId = 247 + index;
    snprintf(g_astVcomCtx[index].aucAppVcomName, 32, "appvcom%u", index);
}
static unsigned int imajor(const struct inode *inode) { return MAJOR(inode->devno); }
static int register_chrdev_region(unsigned int devno, unsigned int count, const char *name)
{
    (void)name;
    assert(count == 1 && MINOR(devno) < APP_VCOM_MAX_NUM);
    if (inject())
        return -EIO;
    if (fallback)
        return -EBUSY;
    live_regions++;
    return 0;
}
static int alloc_chrdev_region(dev_t *devno, unsigned int minor,
                               unsigned int count, const char *name)
{
    (void)name;
    assert(count == 1 && minor < APP_VCOM_MAX_NUM);
    if (inject())
        return -ENOMEM;
    *devno = MKDEV(1024 + minor, minor);
    live_regions++;
    return 0;
}
static void unregister_chrdev_region(unsigned int devno, unsigned int count)
{
    assert(count == 1 && MINOR(devno) < APP_VCOM_MAX_NUM && live_regions);
    live_regions--;
}
static struct class *class_create(const char *name)
{
    (void)name;
    if (inject())
        return ERR_PTR(-ENOMEM);
    live_classes++;
    return allocate(sizeof(struct class));
}
static void class_destroy(struct class *class)
{
    assert(class && !IS_ERR(class) && live_classes);
    live_classes--;
    kfree(class);
}
static struct cdev *cdev_alloc(void)
{
    struct cdev *c;
    if (inject())
        return NULL;
    c = allocate(sizeof(*c));
    c->kobj.refs = 1;
    live_cdevs++;
    return c;
}
static void kobject_put(struct kobject *kobj)
{
    struct cdev *c = (void *)kobj;
    assert(kobj->refs);
    if (!--kobj->refs) {
        live_cdevs--;
        kfree(c);
    }
}
static int early_open(unsigned int devno)
{
    struct inode inode = { .devno = devno };
    struct file file = { 0 };
    int ret = APP_VCOM_Open(&inode, &file);
    assert(ret == -ENODEV && file.private_data == NULL);
    early_open_checks++;
    return ret;
}
static int cdev_add(struct cdev *c, unsigned int devno, unsigned int count)
{
    APP_VCOM_DEV_ENTITY_STRU *entity = g_astVcomCtx[MINOR(devno)].pstAppVcomDevEntity;
    assert(entity->pstAppVcomDev == c && count == 1);
    assert(entity->Read_Wait.initialized && entity->Write_Wait.initialized);
    assert(entity->stMsgSendSem.count == 1 && entity->stWrtSem.count == 1);
    assert(entity->stMutex.initialized && entity->stRdWakeLock);
    assert(MAJOR(devno) == g_astVcomCtx[MINOR(devno)].ulAppVcomMajorId);
    if (inject())
        return -EIO;
    c->added = true;
    c->dev = devno;
    /* Hold a chrdev_open lookup ref beyond cdev_del and entity deallocation. */
    assert(pending_count < APP_VCOM_MAX_NUM);
    c->kobj.refs++;
    pending[pending_count++] = c;
    early_open(devno);
    return 0;
}
static void cdev_del(struct cdev *c)
{
    assert(c->added);
    c->added = false;
    kobject_put(&c->kobj);
}
static struct device *device_create(struct class *class, void *parent,
                                    unsigned int devno, void *data,
                                    const char *fmt, const char *name)
{
    (void)name;
    assert(class && !parent && !data && !strcmp(fmt, "%s"));
    early_open(devno);
    if (inject())
        return ERR_PTR(-ENOMEM);
    live_devices++;
    return allocate(sizeof(struct device));
}
static void device_destroy(struct class *class, unsigned int devno);
static struct wakeup_source *wakeup_source_register(void *dev, const char *name)
{
    (void)name;
    assert(!dev);
    if (inject())
        return NULL;
    live_ws++;
    return allocate(sizeof(struct wakeup_source));
}
static void wakeup_source_unregister(struct wakeup_source *ws)
{
    if (ws) {
        assert(live_ws);
        live_ws--;
        kfree(ws);
    }
}

#include "appvcom-functions.inc"

static void device_destroy(struct class *class, unsigned int devno)
{
    struct appvcom_registration *reg = &g_appvcom_registration[MINOR(devno)];
    assert(class == reg->class && reg->device && live_devices);
    live_devices--;
    kfree(reg->device);
}

static unsigned int scenario(unsigned int failure, bool dynamic_major)
{
    unsigned int i, operations;
    int ret;

    fail_at = failure;
    fallback = dynamic_major;
    step = 0;
    ret = APP_VCOM_Init();
    operations = step;
    if (failure) {
        assert(ret < 0 && !g_appvcom_ready);
        for (i = 0; i < APP_VCOM_MAX_NUM; i++)
            assert(!g_astVcomCtx[i].pstAppVcomDevEntity);
        assert(APP_VCOM_Init() == -EALREADY && step == operations);
    } else {
        assert(ret == 0 && g_appvcom_ready);
        for (i = 0; i < APP_VCOM_MAX_NUM; i++) {
            bool enabled = FEATURE_DEBUG_APP_PORT || !APP_VCOM_IsDebugAppPort(i);
            assert((APP_VCOM_GetAppVcomDevEntity(i) != NULL) == enabled);
        }
        assert(APP_VCOM_Init() == 0 && step == operations);
        /* Test teardown only: production never unpublishes a successful boot. */
        g_appvcom_ready = false;
        APP_VCOM_Unwind();
    }
    assert(!live_regions && !live_classes && !live_devices && !live_ws);
    for (i = 0; i < pending_count; i++) {
        /* Lookups blocked before startup completion remain safe after unwind. */
        early_open(pending[i]->dev);
        kobject_put(&pending[i]->kobj);
    }
    pending_count = 0;
    assert(!live_blocks && !live_cdevs);
    g_appvcom_attempted = false;
    memset(g_astVcomCtx, 0, sizeof(g_astVcomCtx));
    return operations;
}

int main(void)
{
    unsigned int i, mode, failures = 0;
    for (i = 0; i < APP_VCOM_MAX_NUM; i++)
        g_astAppVcomCogfigTab[i].ulAppVcomMemSize = 64;
    assert(!APP_VCOM_GetAppVcomDevEntity(APP_VCOM_MAX_NUM));
    for (mode = 0; mode < 2; mode++) {
        unsigned int count = scenario(0, mode);
        for (i = 1; i <= count; i++) {
            scenario(i, mode);
            failures++;
        }
    }
    printf("faults=%u early_open_checks=%u debug_ports=%d\n",
           failures, early_open_checks, FEATURE_DEBUG_APP_PORT);
    return 0;
}
