#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef int32_t s32;
typedef uint32_t u32;
typedef int DRV_RESET_CB_MOMENT_E;
typedef int IPC_INT_LEV_E;
typedef void (*voidfuncptr)(void);
typedef int icc_task_id;
struct wakeup_source { int registered; } wake;
struct icc_channel { u32 id; } channel;
#define ICC_CHN_ID_MAX 2
#define ICC_DYNAMIC_CHAN_NUM_MAX 2
#define ICC_THIS_CPU 1
#define ICC_STATIC_CHN_ID_MAX 2
#define ICC_RECV_IPC_SHARED 3
#define ICC_SHAREDTASK_SHAREDIPC_IDX 4
#define ICC_INITIALIZED 5
#define ICC_OK 0
#define ICC_ERR (-1)
#define ICC_CREATE_TASK_FAIL (-40)
#define ICC_REGISTER_INT_FAIL (-41)
struct icc_control {
    u32 cpu_id, channel_size, state, shared_recv_ipc_irq_id;
    int shared_task_id;
    struct icc_channel *channels[ICC_CHN_ID_MAX];
    struct wakeup_source *wake_lock;
} g_icc_ctrl;
struct icc_dynamic_info { int unused; } dynamic_info[ICC_DYNAMIC_CHAN_NUM_MAX];
static int g_icc_init_started, fail, published, sem_ready, registrations, stops;
static bool shared_ddr_ready;
static bool bsp_shared_mem_ready(void) { return shared_ddr_ready; }
#define smp_store_release(ptr, value) (*(ptr) = (value))
#define smp_load_acquire(ptr) (*(ptr))
static int atomic_xchg(int *p, int value) { int old = *p; *p = value; return old; }
#define memset_s(p, size, value, count) memset(p, value, count)
#define icc_print_error(...) ((void)0)
static struct wakeup_source *wakeup_source_register(void *dev, const char *name)
{
    assert(!dev && !strcmp(name, "icc_wake") && !published && !sem_ready);
    registrations++;
    if (fail == 1) return NULL;
    wake.registered = 1;
    return &wake;
}
static void icc_shared_sem_init(void) { assert(wake.registered); sem_ready = 1; }
static int icc_channels_init(void)
{
    assert(sem_ready && wake.registered && g_icc_ctrl.wake_lock == &wake);
    published++;
    g_icc_ctrl.channels[0] = &channel;
    return fail == 2 ? -20 : 0;
}
static int icc_debug_init(int n) { assert(n == 2 && published); return fail == 3 ? -30 : 0; }
static int icc_pm_init(void) { assert(wake.registered); return 0; }
static int icc_shared_task_init(void) { assert(sem_ready); return fail == 4 ? ICC_ERR : 0; }
static void icc_ipc_isr(void) {}
static int bsp_ipc_int_connect(IPC_INT_LEV_E irq, voidfuncptr fn, int data)
{
    assert(irq == ICC_RECV_IPC_SHARED && fn == icc_ipc_isr && data == ICC_SHAREDTASK_SHAREDIPC_IDX);
    return fail == 5 ? ICC_ERR : 0;
}
static int bsp_ipc_int_enable(IPC_INT_LEV_E irq)
{
    assert(irq == ICC_RECV_IPC_SHARED);
    return fail == 6 ? ICC_ERR : 0;
}
static void kthread_stop(icc_task_id id) { (void)id; stops++; }
static void bsp_icc_channel_uninit(u32 id) { assert(id == channel.id); }
#include "icc-functions.inc"

int main(int argc, char **argv)
{
    assert(argc == 2);
    fail = atoi(argv[1]);
    const int expected[] = {0, -ENOMEM, -20, -30, ICC_CREATE_TASK_FAIL,
                            ICC_REGISTER_INT_FAIL, ICC_REGISTER_INT_FAIL};
    assert(fail >= 0 && fail < 7);
    assert(!bsp_icc_ready() && bsp_icc_init() == -EAGAIN && !g_icc_init_started && !registrations);
    shared_ddr_ready = true;
    assert(bsp_icc_init() == expected[fail]);
    assert(registrations == 1 && published == (fail != 1));
    assert(sem_ready == (fail != 1));
    assert(stops == (fail == 5 || fail == 6));
    assert(bsp_icc_ready() == !fail);
    /* Snapshot every control byte: a retry must not clear pointers or counters. */
    struct icc_control saved;
    memcpy(&saved, &g_icc_ctrl, sizeof(saved));
    assert(bsp_icc_init() == -EALREADY);
    assert(!memcmp(&saved, &g_icc_ctrl, sizeof(saved)));
    assert(registrations == 1 && published == (fail != 1));
    printf("startup case %d and reentry passed\n", fail);
    return 0;
}
