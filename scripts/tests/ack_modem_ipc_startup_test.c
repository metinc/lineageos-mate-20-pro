// SPDX-License-Identifier: GPL-2.0-only
#include <assert.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>

#define DRIVER_NAME "v7r2_ipc_device"
#define PLATFORM_DEVID_NONE -1
#define PTR_ERR(ptr) ((intptr_t)(ptr))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
#define pr_err(...) ((void)0)

struct device { bool locked; };
struct platform_device { struct device dev; };
struct platform_driver { int unused; };

static struct platform_device device;
static struct platform_driver balong_ipc_driver;
static bool memory_mapped, sysctrl_mapped, device_registered, driver_registered;
static char failure;
static char events[32];

static void record(char event)
{
	size_t used = strlen(events);

	assert(used + 1 < sizeof(events));
	events[used] = event;
}

static int bsp_shared_mem_init(void)
{
	record('M');
	if (failure == 'M')
		return -ENOMEM;
	memory_mapped = true;
	return 0;
}

static void bsp_shared_mem_exit(void)
{
	record('m');
	assert(memory_mapped && !sysctrl_mapped);
	memory_mapped = false;
}

static int sysctrl_init(void)
{
	record('S');
	assert(memory_mapped);
	if (failure == 'S')
		return -ENOENT;
	sysctrl_mapped = true;
	return 0;
}

static void sysctrl_exit(void)
{
	record('s');
	assert(sysctrl_mapped && !device_registered && !driver_registered);
	sysctrl_mapped = false;
}

static struct platform_device *platform_device_register_simple(
	const char *name, int id, const void *resources, unsigned int count)
{
	record('D');
	assert(strcmp(name, DRIVER_NAME) == 0 && id == PLATFORM_DEVID_NONE);
	assert(!resources && !count && sysctrl_mapped);
	if (failure == 'D')
		return (void *)(intptr_t)-ENOMEM;
	device_registered = true;
	return &device;
}

static void platform_device_unregister(struct platform_device *pdev)
{
	record('d');
	assert(pdev == &device && device_registered && !driver_registered);
	device_registered = false;
}

static int platform_driver_register(struct platform_driver *driver)
{
	record('R');
	assert(driver == &balong_ipc_driver && device_registered);
	if (failure == 'R')
		return -EBUSY;
	driver_registered = true;
	return 0;
}

static void platform_driver_unregister(struct platform_driver *driver)
{
	record('r');
	assert(driver == &balong_ipc_driver && driver_registered && device_registered);
	driver_registered = false;
}

static void device_lock(struct device *dev)
{
	assert(dev == &device.dev && !dev->locked);
	dev->locked = true;
}

static void device_unlock(struct device *dev)
{
	assert(dev == &device.dev && dev->locked);
	dev->locked = false;
}

static bool device_is_bound(struct device *dev)
{
	record('P');
	assert(dev == &device.dev && dev->locked && driver_registered);
	return failure != 'P';
}

#define __init
#define __iomem
#define WRITE_ONCE(where, value) ((where) = (value))
#define smp_load_acquire(where) (*(where))
#define IS_ALIGNED(value, align) (((value) & ((align) - 1)) == 0)
typedef uint32_t u32;
typedef enum { sysctrl_ao, sysctrl_pd } BSP_SYSCTRL_INDEX;
typedef int IPC_INT_LEV_E;
typedef void (*voidfuncptr)(u32);
struct device_node {};
struct sysctrl_region { unsigned char *virt; size_t size; };
static struct sysctrl_region sysctrl[2];
static unsigned int sysctrl_count;
static struct device_node reset_node;
static bool reset_node_available, reset_property_exists;
static unsigned int node_refs, reset_offset;
static bool reset_irq_connected, reset_irq_enabled;
static void *scbakdata13;

static struct device_node *of_find_compatible_node(void *from, const char *type, const char *match)
{
	assert(!from && !type && !strcmp(match, "hisilicon,cp_reset_app"));
	if (failure == 'N')
		return NULL;
	node_refs++;
	return &reset_node;
}

static bool of_device_is_available(struct device_node *node)
{
	assert(node == &reset_node && node_refs == 1);
	return reset_node_available;
}

static int of_property_read_u32(struct device_node *node, const char *name, u32 *offset)
{
	assert(node == &reset_node && node_refs == 1 && !strcmp(name, "scbakdata13"));
	if (!reset_property_exists)
		return -EINVAL;
	*offset = reset_offset;
	return 0;
}

static void of_node_put(struct device_node *node)
{
	assert(node == &reset_node && node_refs == 1);
	node_refs--;
}

static void reset_handler(u32 parameter) { assert(parameter == 0); }

static int bsp_ipc_int_connect(IPC_INT_LEV_E irq, voidfuncptr handler, u32 parameter)
{
	assert(irq == 3 && handler == reset_handler && !parameter && !reset_irq_connected);
	if (failure == 'C')
		return -EIO;
	reset_irq_connected = true;
	return 0;
}

static int bsp_ipc_int_enable(IPC_INT_LEV_E irq)
{
	assert(irq == 3 && reset_irq_connected && !reset_irq_enabled);
	if (failure == 'E')
		return -EIO;
	reset_irq_enabled = true;
	return 0;
}

static int bsp_ipc_int_disconnect(IPC_INT_LEV_E irq)
{
	assert(irq == 3 && reset_irq_connected && !reset_irq_enabled);
	reset_irq_connected = false;
	return 0;
}

#define __force
#define BSP_ERROR (-1)
#define BSP_OK 0
#define BSP_ERR_SYNC_TIMEOUT (-ETIMEDOUT)
#define SHM_BASE_ADDR sync_ram
#define SHM_OFFSET_SYNC 0x10
#define IPC_SEM_SYNC 1
#define time_after_eq(now, deadline) ((long)((now) - (deadline)) >= 0)
typedef uint8_t u8;
typedef int32_t s32;
typedef enum { SYNC_MODULE_RESET = 16, SYNC_MODULE_BUTT = 18 } SYNC_MODULE_E;
static u8 sync_ram[SHM_OFFSET_SYNC + 0x60];
static u8 *const reset_lock_byte = &sync_ram[SHM_OFFSET_SYNC + SYNC_MODULE_RESET];
static u8 *const reset_state_byte = &sync_ram[SHM_OFFSET_SYNC + 0x30 + SYNC_MODULE_RESET];
static unsigned long jiffies;
static unsigned int sync_lock, sleep_count, peer_ack_after;
static bool hardware_lock, peer_holds_lock;

static bool bsp_shared_mem_ready(void) { return memory_mapped; }

static u8 readb(u8 *address)
{
	assert(memory_mapped && (address == reset_lock_byte || address == reset_state_byte));
	return *address;
}

static void writeb(u8 value, u8 *address)
{
	assert(memory_mapped && (address == reset_lock_byte || address == reset_state_byte));
	*address = value;
}

static void wmb(void) {}

#define spin_lock_irqsave(lock, flags) do { assert(!*(lock)); *(lock) = 1; (flags) = 0; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { assert(*(lock) && !(flags)); *(lock) = 0; } while (0)

static int bsp_ipc_spin_trylock(unsigned int semaphore)
{
	assert(semaphore == IPC_SEM_SYNC && sync_lock && !hardware_lock);
	if (peer_holds_lock)
		return -EBUSY;
	hardware_lock = true;
	return 0;
}

static void bsp_ipc_spin_unlock(unsigned int semaphore)
{
	assert(semaphore == IPC_SEM_SYNC && sync_lock && hardware_lock);
	hardware_lock = false;
}

static void msleep(unsigned int milliseconds)
{
	assert(milliseconds == 10 && !sync_lock && !hardware_lock);
	jiffies += 3;
	if (++sleep_count == peer_ack_after)
		*reset_state_byte = 1;
}

#include "ipc-startup.inc"

static void test_reset_control(void)
{
	static unsigned char registers[4096];

	failure = 'N';
	assert(reset_of_node_init() == -ENODEV && !node_refs && !scbakdata13);
	failure = 0;
	assert(reset_of_node_init() == -ENODEV && !node_refs && !scbakdata13);
	reset_node_available = true;
	assert(reset_of_node_init() == -EINVAL && !node_refs && !scbakdata13);
	reset_property_exists = true;
	reset_offset = 0x440;
	assert(reset_of_node_init() == -EINVAL && !node_refs && !scbakdata13);
	sysctrl[sysctrl_ao] = (struct sysctrl_region){ registers, sizeof(registers) };
	sysctrl_count = 1;
	assert(!bsp_sysctrl_word_byindex(sysctrl_pd, 0));
	assert(!bsp_sysctrl_word_byindex(sysctrl_ao, 0x441));
	assert(!bsp_sysctrl_word_byindex(sysctrl_ao, 0x1000));
	assert(bsp_sysctrl_word_byindex(sysctrl_ao, 0xffc) == registers + 0xffc);
	assert(reset_of_node_init() == 0 && !node_refs && scbakdata13 == registers + 0x440);

	failure = 'C';
	assert(reset_connect_ipc(3, reset_handler) == -EIO && !reset_irq_connected);
	failure = 'E';
	assert(reset_connect_ipc(3, reset_handler) == -EIO && !reset_irq_connected);
	failure = 0;
	assert(reset_connect_ipc(3, reset_handler) == 0 && reset_irq_connected && reset_irq_enabled);
}

static void test_reset_sync(void)
{
	u32 state = 0;

	*reset_state_byte = 1;
	assert(bsp_sync_reset(SYNC_MODULE_RESET) == BSP_OK && !*reset_state_byte);
	assert(bsp_sync_reset(SYNC_MODULE_BUTT) == BSP_ERROR);
	peer_ack_after = 2;
	assert(mdrv_sync_wait(SYNC_MODULE_RESET, 8) == BSP_OK && sleep_count == 2);
	assert(bsp_sync_reset(SYNC_MODULE_RESET) == BSP_OK);
	peer_ack_after = 0;
	jiffies = ULONG_MAX - 2;
	sleep_count = 0;
	assert(mdrv_sync_wait(SYNC_MODULE_RESET, 6) == BSP_ERR_SYNC_TIMEOUT);
	assert(jiffies == 3 && sleep_count == 2);

	assert(mdrv_sync_give(SYNC_MODULE_RESET) == BSP_OK);
	peer_holds_lock = true;
	assert(mdrv_sync_lock(SYNC_MODULE_RESET, &state, 3) == BSP_ERR_SYNC_TIMEOUT);
	assert(!*reset_lock_byte && state == 0);
	peer_holds_lock = false;
	assert(mdrv_sync_lock(SYNC_MODULE_RESET, &state, 3) == BSP_OK);
	assert(*reset_lock_byte == 1 && state == 1 && !hardware_lock);
	assert(mdrv_sync_unlock(SYNC_MODULE_RESET, 4) == BSP_OK);
	assert(!*reset_lock_byte && *reset_state_byte == 4);
}

int main(void)
{
	const struct {
		char failure;
		int error;
		const char *events;
	} failures[] = {
		{'M', -ENOMEM, "M"},
		{'S', -ENOENT, "MSm"},
		{'D', -ENOMEM, "MSDsm"},
		{'R', -EBUSY, "MSDRdsm"},
		{'P', -ENODEV, "MSDRPrdsm"},
	};

	*reset_state_byte = 0x5a;
	assert(bsp_sync_reset(SYNC_MODULE_RESET) == BSP_ERROR && *reset_state_byte == 0x5a);
	assert(mdrv_sync_wait(SYNC_MODULE_RESET, 4) == BSP_ERROR && !sleep_count);

	for (size_t i = 0; i < sizeof(failures) / sizeof(failures[0]); i++) {
		failure = failures[i].failure;
		memset(events, 0, sizeof(events));
		assert(modem_prerequisites_init() == failures[i].error);
		assert(strcmp(events, failures[i].events) == 0);
		assert(!memory_mapped && !sysctrl_mapped);
		assert(!device_registered && !driver_registered && !balong_ipc_device);
	}

	failure = 0;
	memset(events, 0, sizeof(events));
	assert(modem_prerequisites_init() == 0);
	assert(memory_mapped && sysctrl_mapped && device_registered && driver_registered);
	assert(balong_ipc_device == &device);
	assert(hi_ipc_init() == -EALREADY);
	assert(strcmp(events, "MSDRP") == 0);

	test_reset_control();
	test_reset_sync();
	puts("IPC prerequisite unwind, reset register bounds, IRQ binding and shared reset handshake checks passed");
	return 0;
}
