#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#define __init
#define __user
#define VOS_VOID void
#define VOS_NULL_PTR NULL
#define GFP_KERNEL 0
#define THIS_MODULE NULL
#define NM_CTRL_DEVICE_NAME "nmctrlvcom"
#define NM_CTRL_LOGI(...) ((void)0)
#define NM_CTRL_LOGE(...) ((void)0)
#define FEATURE_ON 1
#define FEATURE_DEBUG_PRINT_ADDRESS 0
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, v) ((x) = (v))
#define smp_load_acquire(p) (*(p))
#define smp_store_release(p, v) (*(p) = (v))
struct mutex { int initialized, held; };
struct list_head { struct list_head *next, *prev; };
typedef struct list_head LIST_HEAD_STRU;
struct file { void *private_data; int f_flags; };
struct inode { int unused; };
struct cdev { int refs; void *owner; const void *ops; struct { int unused; } kobj; };
struct class { int unused; };
struct device { int unused; };
struct context {
    struct cdev *pstNmCtrlDev;
    int stReadInq;
    struct mutex stListLock;
    LIST_HEAD_STRU stListHead, stLowPriListHead;
    unsigned int ulMajorNum, ulDataFlg;
} g_stNmCtrlCtx;
typedef struct { LIST_HEAD_STRU stMsgList; unsigned int ulLen, ulReserv; unsigned char aucData[]; } NM_CTRL_CDEV_DATA_STRU;
static struct mutex nm_ctrl_init_lock = {1, 0};
static bool nm_ctrl_attempted, nm_ctrl_ready;
static int g_stNmCtrlCdevFops, fail, regions, classes, live_cdevs, copy_fault;
static struct cdev *pending;
static struct class class_object;
static struct device device_object;
static void mutex_init(struct mutex *m) { m->initialized = 1; }
static void mutex_lock(struct mutex *m) { assert(m->initialized && !m->held); m->held = 1; }
static void mutex_unlock(struct mutex *m) { assert(m->held); m->held = 0; }
static int mutex_lock_interruptible(struct mutex *m) { mutex_lock(m); return 0; }
#define INIT_LIST_HEAD(p) ((p)->next = (p)->prev = (p))
static int list_empty(LIST_HEAD_STRU *h) { return h->next == h; }
#define list_first_entry(h, type, member) ((type *)((char *)(h)->next - offsetof(type, member)))
static void list_del(LIST_HEAD_STRU *p) { p->prev->next = p->next; p->next->prev = p->prev; }
#define kfree(p) free(p)
static int copy_to_user(void *dest, const void *source, size_t n)
{
    if (copy_fault) return 1;
    memcpy(dest, source, n); return 0;
}
static void init_waitqueue_head(int *q) { *q = 1; }
#define MAJOR(d) ((unsigned int)(d))
#define IS_ERR(p) ((intptr_t)(p) < 0)
#define PTR_ERR(p) ((int)(intptr_t)(p))
int NM_CTRL_Open(struct inode *, struct file *);
static void early_open(void)
{
    struct file f = {0};
    assert(NM_CTRL_Open(NULL, &f) == -ENODEV && !f.private_data);
}
static int alloc_chrdev_region(dev_t *dev, int minor, int count, const char *name)
{
    assert(!minor && count == 1 && !strcmp(name, NM_CTRL_DEVICE_NAME));
    assert(g_stNmCtrlCtx.stListLock.initialized && g_stNmCtrlCtx.stReadInq);
    assert(list_empty(&g_stNmCtrlCtx.stListHead) && list_empty(&g_stNmCtrlCtx.stLowPriListHead));
    early_open();
    if (fail == 1) return -EBUSY;
    regions++; *dev = 240; return 0;
}
static void unregister_chrdev_region(dev_t dev, int count) { assert(dev == 240 && count == 1); regions--; }
static struct cdev *cdev_alloc(void)
{
    if (fail == 2) return NULL;
    struct cdev *dev = calloc(1, sizeof(*dev)); assert(dev); dev->refs = 1; live_cdevs++; return dev;
}
static void put_cdev(struct cdev *dev) { if (!--dev->refs) { live_cdevs--; free(dev); } }
#define kobject_put(p) put_cdev((struct cdev *)((char *)(p) - offsetof(struct cdev, kobj)))
static struct class *class_create(const char *name)
{
    (void)name; early_open(); if (fail == 3) return (void *)(intptr_t)-ENOMEM;
    classes++; return &class_object;
}
static void class_destroy(struct class *c) { assert(c == &class_object); classes--; }
static int cdev_add(struct cdev *dev, dev_t number, int count)
{
    assert(number == 240 && count == 1); early_open();
    if (fail == 4) return -EIO;
    pending = dev; dev->refs++; return 0;
}
static void cdev_del(struct cdev *dev) { put_cdev(dev); }
static struct device *device_create(struct class *c, void *parent, dev_t number, void *data, const char *name)
{
    (void)c; (void)parent; (void)number; (void)data; (void)name; early_open();
    return fail == 5 ? (void *)(intptr_t)-EIO : &device_object;
}
static void enqueue(LIST_HEAD_STRU *h)
{
    NM_CTRL_CDEV_DATA_STRU *msg = calloc(1, sizeof(*msg) + 4); assert(msg);
    msg->ulLen = 4; memcpy(msg->aucData, "DATA", 4);
    msg->stMsgList.next = h; msg->stMsgList.prev = h->prev;
    h->prev->next = &msg->stMsgList; h->prev = &msg->stMsgList;
    g_stNmCtrlCtx.ulDataFlg = true;
}
static int wait_for_data(void) { enqueue(&g_stNmCtrlCtx.stLowPriListHead); return 0; }
#define wait_event_interruptible(q, condition) ((condition) ? 0 : wait_for_data())
#include "nmctrl-functions.inc"
static void read_checks(void)
{
    struct file f = {.f_flags = O_NONBLOCK}; char buf[4] = {0};
    assert(NM_CTRL_Read(&f, buf, 4, NULL) == -EAGAIN);
    enqueue(&g_stNmCtrlCtx.stListHead);
    assert(NM_CTRL_Read(&f, buf, 0, NULL) == 0);
    assert(NM_CTRL_Read(&f, buf, 2, NULL) == -EMSGSIZE);
    assert(!list_empty(&g_stNmCtrlCtx.stListHead) && !memcmp(buf, "\0\0\0\0", 4));
    copy_fault = 1; assert(NM_CTRL_Read(&f, buf, 4, NULL) == -EFAULT);
    assert(!list_empty(&g_stNmCtrlCtx.stListHead));
    copy_fault = 0; assert(NM_CTRL_Read(&f, buf, 4, NULL) == 4 && !memcmp(buf, "DATA", 4));
    assert(list_empty(&g_stNmCtrlCtx.stListHead) && !g_stNmCtrlCtx.ulDataFlg);
    f.f_flags = 0;
    assert(NM_CTRL_Read(&f, buf, 4, NULL) == 4);
    assert(list_empty(&g_stNmCtrlCtx.stLowPriListHead) && !g_stNmCtrlCtx.ulDataFlg);
}
int main(int argc, char **argv)
{
    assert(argc == 2); fail = atoi(argv[1]); assert(fail >= 0 && fail <= 5);
    const int expected[] = {0, -EBUSY, -ENOMEM, -ENOMEM, -EIO, -EIO};
    early_open(); assert(NM_CTRL_Init() == expected[fail]);
    assert(NM_CTRL_Init() == (fail ? -ENODEV : 0));
    if (fail) {
        early_open(); assert(!regions && !classes && !g_stNmCtrlCtx.pstNmCtrlDev);
    } else {
        struct file f = {0}; assert(!NM_CTRL_Open(NULL, &f) && f.private_data == pending);
        read_checks();
        cdev_del(g_stNmCtrlCtx.pstNmCtrlDev); class_destroy(&class_object);
        unregister_chrdev_region(240, 1);
    }
    if (pending) put_cdev(pending);
    assert(!regions && !classes && !live_cdevs);
    printf("startup case %d and publication/retry passed%s\n", fail,
           fail ? "" : "; message-read checks passed");
    return 0;
}
