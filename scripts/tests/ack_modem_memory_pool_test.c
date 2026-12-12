// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint32_t u32;
typedef uint8_t u8;
typedef int32_t s32;
typedef enum { MEM_NORM_DDR_POOL, MEM_ICC_DDR_POOL, MEM_ICC_AXI_POOL } MEM_POOL_TYPE;
typedef enum { MDRV_RESET_CB_BEFORE, MDRV_RESET_RESETTING, MDRV_RESET_CB_AFTER } DRV_RESET_CB_MOMENT_E;

#define __iomem
#define __force
#undef static_assert
#define static_assert(expr) _Static_assert(expr, #expr)
#define EXPORT_SYMBOL(name)
#define CONFIG_HISI_BALONG_MODEM_MODULE
#define DEFINE_SPINLOCK(lock) unsigned int lock
#define BSP_OK 0
#define BSP_ERROR (-1)
#define IPC_SEM_MEM 1
#define GFP_KERNEL 0
#define U32_MAX UINT32_MAX
#define max(a, b) ((a) > (b) ? (a) : (b))
#define IS_ALIGNED(addr, align) (!((addr) % (align)))
#define smp_load_acquire(addr) (*(addr))
#define smp_store_release(addr, value) (*(addr) = (value))
#define HI_SHARED_DDR_BASE_ADDR 0x1000000UL
#define HI_SHARED_DDR_SIZE 0x80000
#define SHM_OFFSET_SIM_MEMORY 0x10000
#define SHM_SIZE_SIM_MEMORY 0x40000
#define SHM_OFFSET_MEMMGR_FLAG 0x60000
#define SHM_SIZE_MEMMGR_FLAG 0x180
#define MEM_CTX_ADDR ((unsigned long)shared + SHM_OFFSET_MEMMGR_FLAG)
#define MEM_ICC_DDR_POOL_BASE_ADDR ((unsigned long)shared + SHM_OFFSET_SIM_MEMORY)
#define SHD_DDR_V2P(ptr) ((void *)((unsigned long)(ptr) - (unsigned long)shared + HI_SHARED_DDR_BASE_ADDR))
#define SHD_DDR_P2V(addr) ((void *)((unsigned long)(addr) - HI_SHARED_DDR_BASE_ADDR + (unsigned long)shared))

static u32 shared[HI_SHARED_DDR_SIZE / sizeof(u32)];
static bool shared_ready, icc_ready, peer_busy, ipc_locked;
static int barrier_count;
static u32 *const mark = (void *)MEM_CTX_ADDR;

static bool bsp_shared_mem_ready(void) { return shared_ready; }
static bool bsp_icc_ready(void) { return icc_ready; }
static void wmb(void) { barrier_count++; }
static void *kzalloc(u32 size, int flags) { (void)flags; return calloc(1, size); }
static void kfree(void *p) { free(p); }

#define spin_lock_irqsave(lock, flags) do { assert(!*(lock)); *(lock) = 1; (flags) = 0; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { assert(*(lock) && !(flags)); *(lock) = 0; } while (0)
#define read_poll_timeout_atomic(fn, value, cond, delay, timeout, first, sem) \
	(assert((delay) == 1 && (timeout) == 1000 && !(first)), (value) = fn(sem), (cond) ? 0 : -ETIMEDOUT)

static int bsp_ipc_spin_trylock(u32 sem)
{
	assert(sem == IPC_SEM_MEM && icc_ready && !ipc_locked);
	if (peer_busy)
		return -EBUSY;
	ipc_locked = true;
	barrier_count = 0;
	return 0;
}

static void bsp_ipc_spin_unlock(u32 sem)
{
	assert(sem == IPC_SEM_MEM && ipc_locked && barrier_count >= 1);
	ipc_locked = false;
}

static void writel(u32 value, u32 *address)
{
	assert(ipc_locked);
	if (address == mark && value)
		assert(*mark == 0 && barrier_count >= 2);
	*address = value;
}

static u32 readl(const u32 *address)
{
	assert(ipc_locked);
	return *address;
}

static void memset_io(void *address, int value, size_t length)
{
	assert(ipc_locked && !*mark && barrier_count);
	memset(address, value, length);
}

#include "memory-provider.inc"

int main(void)
{
	void *small, *large;
	u32 first, second;
	unsigned char previous[SHM_SIZE_MEMMGR_FLAG];
	MEM_MGR_INFO *header;

	*mark = 0x55;
	assert(bsp_mem_init() == -EAGAIN && !bsp_mem_ready());
	assert(!bsp_smalloc(128, MEM_ICC_DDR_POOL));
	assert(bsp_mem_ccore_reset_cb(MDRV_RESET_CB_BEFORE, 0) == -EAGAIN);
	shared_ready = true;
	assert(bsp_mem_init() == -EAGAIN && *mark == 0x55);
	icc_ready = true;
	peer_busy = true;
	assert(bsp_mem_init() == -ETIMEDOUT && *mark == 0x55);
	peer_busy = false;
	assert(bsp_mem_init() == 0 && bsp_mem_ready() && *mark == 1);
	assert(bsp_mem_init() == -EALREADY);
	assert((void *)pool_info == mark + 12 && pool_sizes[2] == 512);
	assert(pool_info->memPoolInfo.u32Size == SHM_SIZE_SIM_MEMORY);
	assert(!bsp_smalloc(32, MEM_ICC_AXI_POOL));

	small = bsp_smalloc(1, MEM_ICC_DDR_POOL);
	large = bsp_smalloc(64, MEM_ICC_DDR_POOL);
	assert((unsigned long)small == MEM_ICC_DDR_POOL_BASE_ADDR + 32);
	assert((unsigned long)large == MEM_ICC_DDR_POOL_BASE_ADDR + 96);
	first = (unsigned long)SHD_DDR_V2P(small);
	second = (unsigned long)SHD_DDR_V2P(large);
	bsp_sfree(large);
	bsp_sfree(small);
	bsp_sfree(small);
	bsp_sfree((void *)mark);
	bsp_sfree((u8 *)large + 1);
	assert(pool_info->allocList[0] == first && pool_info->allocList[1] == second);
	assert(pool_info->allocUsedInfoList[0].u32TotalFreeNum == 1);
	assert(bsp_smalloc(32, MEM_ICC_DDR_POOL) == small);
	assert(pool_info->allocList[0] == 0 && pool_info->allocList[1] == second);
	assert(bsp_smalloc(128, MEM_ICC_DDR_POOL) == large);
	bsp_sfree(large);
	header = (void *)((u8 *)large - 32);
	header->u32MagicNumber = 0;
	assert(!bsp_smalloc(128, MEM_ICC_DDR_POOL));
	assert(pool_info->allocList[1] == second);

	memcpy(previous, mark, sizeof(previous));
	peer_busy = true;
	assert(bsp_mem_ccore_reset_cb(MDRV_RESET_CB_BEFORE, 0) == -ETIMEDOUT);
	assert(!memcmp(previous, mark, sizeof(previous)));
	peer_busy = false;
	assert(bsp_mem_ccore_reset_cb(MDRV_RESET_CB_AFTER, 0) == BSP_OK);
	assert(!memcmp(previous, mark, sizeof(previous)));
	assert(bsp_mem_ccore_reset_cb(MDRV_RESET_CB_BEFORE, 0) == BSP_OK);
	assert(*mark == 1 && !pool_info->allocList[1] && !pool_info->allocNum[0]);
	assert(bsp_smalloc(32, MEM_ICC_DDR_POOL) == small);
	puts("Shared memory pool startup, 32-bit free lists, pointer checks, reset and semaphore failure passed");
	return 0;
}
