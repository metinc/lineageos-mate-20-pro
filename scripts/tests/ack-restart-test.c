/* Host regression tests include the actual kernel driver through mock headers. */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
typedef uint32_t u32;
typedef int32_t s32;
typedef uint8_t u8;
#define __iomem
#define BIT(n) (1U << (n))
#define NOTIFY_DONE 0
#define SYS_OFF_MODE_RESTART 2
#define pr_emerg(...) ((void)0)
#define dev_info(...) ((void)0)
#define builtin_platform_driver(x)
struct arm_smccc_res { unsigned long a0; };
struct sys_off_data { void *cb_data; const char *cmd; };
struct device { void *of_node; };
struct platform_device { struct device dev; };
struct of_device_id { const char *compatible; };
struct platform_driver {
 int (*probe)(struct platform_device *);
 struct { const char *name; const struct of_device_id *of_match_table; } driver;
};
static int responses[3], calls, reads, writes, delay, registered;
static unsigned expected_reason;
static u32 control, values[2];
static int compatible = 1, map_error, registration_error;
#ifdef LYA_TEST_POWEROFF
#define SYS_OFF_MODE_POWER_OFF 0
#define SYS_OFF_PRIO_HIGH 192
#define GFP_KERNEL 0
#define GPIOD_ASIS 0
#define dev_err_probe(dev, error, ...) (error)
struct gpio_desc { int low, slow; };
static struct gpio_desc hold;
static u32 protection;
static int mmio_persist, gpio_error, gpio_calls, fallback, order;
static int gpio_get_error, no_memory;
static int of_device_is_compatible(const void *node, const char *name)
{
 assert(!strcmp(name, "huawei,lya-poweroff")); return node != NULL;
}
static unsigned char backing[64] __attribute__((aligned(16)));
static void *devm_kzalloc(struct device *d, size_t size, int flags)
{
 assert(d && size <= sizeof(backing) && flags == GFP_KERNEL);
 memset(backing, 0, sizeof(backing)); return no_memory ? NULL : backing;
}
static struct gpio_desc *devm_gpiod_get(struct device *d, const char *name, int flags)
{
 assert(d->of_node && !strcmp(name, "powerhold") && flags == GPIOD_ASIS);
 return gpio_get_error ? (struct gpio_desc *)(intptr_t)gpio_get_error : &hold;
}
static int gpiod_is_active_low(const struct gpio_desc *gpio) { return gpio->low; }
static int gpiod_cansleep(const struct gpio_desc *gpio) { return gpio->slow; }
static int gpiod_direction_output(struct gpio_desc *gpio, int active)
{
 assert(gpio == &hold && gpio->low && !gpio->slow && active == 1 && order == 2);
 order = 3; ++gpio_calls; return gpio_error;
}
static void machine_restart(const char *cmd)
{
 assert(!strcmp(cmd, "chargereboot") && order >= 2); ++fallback;
}
#endif
static void arm_smccc_smc(unsigned long fn, unsigned long sid, unsigned long reg,
 unsigned long value, unsigned long a4, unsigned long a5, unsigned long a6,
 unsigned long a7, struct arm_smccc_res *res)
{
 assert(calls < 3 && sid == 9 && reg == 0x303);
 assert(a4 == 0 && a5 == 0 && a6 == 0 && a7 == 0);
 assert(fn == (calls == 1 ? 0xc500eee1UL : 0xc500eee0UL));
 if (calls == 1) assert(value == expected_reason);
 else assert(value == 0);
 res->a0 = (u32)responses[calls++];
}
static u32 readl(void *p) {
#ifdef LYA_TEST_POWEROFF
 if (p == &protection) { assert(order == 1); order = 2; return protection; }
#endif
 assert(p == &control); ++reads; return control;
}
static void writel(u32 v, void *p) {
#ifdef LYA_TEST_POWEROFF
 if (p == &protection) {
  assert(v == BIT(31) && calls >= 1 && order == 0);
  if (!mmio_persist) protection &= ~BIT(15);
  order = 1;
  return;
 }
#endif
 assert(p == &control && writes < 2); values[writes++] = v; control = v;
}
static void mdelay(int ms) { assert(ms == 1000); ++delay; }
static int of_machine_is_compatible(const char *s) {
 assert(!strcmp(s, "huawei,lya")); return compatible;
}
static void *devm_platform_ioremap_resource(struct platform_device *p, int n) {
 assert(p && n == 0);
 if (map_error) return (void *)(intptr_t)map_error;
#ifdef LYA_TEST_POWEROFF
 if (p->dev.of_node) return &protection;
#endif
 return &control;
}
#define IS_ERR(p) ((uintptr_t)(p) >= (uintptr_t)-4095)
#define PTR_ERR(p) ((int)(intptr_t)(p))
static int devm_register_sys_off_handler(struct device *d, int mode, int priority,
 int (*cb)(struct sys_off_data *), void *arg) {
#ifdef LYA_TEST_POWEROFF
 if (d->of_node) {
  assert(mode == SYS_OFF_MODE_POWER_OFF && priority == SYS_OFF_PRIO_HIGH && cb && arg == backing);
  ++registered; return registration_error;
 }
#endif
 assert(d && mode == SYS_OFF_MODE_RESTART && priority == 192 && cb && arg == &control);
 ++registered; return registration_error;
}
#include "drivers/power/reset/lya-restart.c"

static void reset_case(int first, int second, int third) {
 responses[0] = first; responses[1] = second; responses[2] = third;
 calls = reads = writes = delay = registered = 0;
 control = 0xa5000011; compatible = 1; map_error = registration_error = 0;
 expected_reason = 16;
}
int main(void) {
#ifdef LYA_TEST_POWEROFF
 const char *cmds[] = {NULL, "recovery", "bootloader", "resetfactory", "anything", "chargereboot"};
 const int reasons[] = {0x10, 2, 1, 0x10, 0x10, 0x06};
#else
 const char *cmds[] = {NULL, "recovery", "bootloader", "resetfactory", "anything"};
 const int reasons[] = {0x10, 2, 1, 0x10, 0x10};
#endif
 int cases = 0;
 for (unsigned i = 0; i < sizeof(reasons)/sizeof(reasons[0]); ++i) {
  for (int bit = 0; bit < 2; ++bit) {
   reset_case(0x80, 0, reasons[i]); expected_reason = reasons[i]; control |= bit ? BIT(2) : 0;
   struct sys_off_data data = {&control, cmds[i]};
   assert(lya_restart(&data) == NOTIFY_DONE);
   assert(calls == 3 && reads == 1 && writes == 2 && delay == 1);
   assert(values[0] == 0xa5000015 && values[1] == 0xa5000011);
   ++cases;
  }
 }
 /* The mock checks write arguments independently of the simulated readback. */
 const int failures[][4] = {{-1,0,16,1},{256,0,16,1},{0,-5,16,2},
                            {0,1,16,2},{0,0,-5,3},{0,0,256,3},{0,0,2,3}};
 for (unsigned i = 0; i < sizeof(failures)/sizeof(failures[0]); ++i) {
  reset_case(failures[i][0], failures[i][1], failures[i][2]);
  struct sys_off_data data = {&control, NULL}; lya_restart(&data);
  assert(calls == failures[i][3] && !writes && !reads && !delay); ++cases;
 }
 struct platform_device dev = {0};
 reset_case(0,0,0); assert(lya_restart_driver.probe(&dev) == 0);
 assert(registered == 1 && !calls && !writes && !reads); ++cases;
 reset_case(0,0,0); compatible = 0;
 assert(lya_restart_probe(&dev) == -ENODEV && !registered && !calls); ++cases;
 reset_case(0,0,0); map_error = -ENOMEM;
 assert(lya_restart_probe(&dev) == -ENOMEM && !registered && !calls); ++cases;
 reset_case(0,0,0); registration_error = -EBUSY;
 assert(lya_restart_probe(&dev) == -EBUSY && registered == 1 && !calls); ++cases;
#ifdef LYA_TEST_POWEROFF
 dev.dev.of_node = &hold;
 hold = (struct gpio_desc){.low = 1};
 reset_case(0,0,0);
 assert(lya_restart_probe(&dev) == 0 && registered == 1 && !calls && !order);
 hold.low = 0;
 assert(lya_restart_probe(&dev) == -EINVAL && registered == 1);
 hold.low = hold.slow = 1;
 assert(lya_restart_probe(&dev) == -EINVAL && registered == 1);
 hold.slow = 0;
 gpio_get_error = -EBUSY;
 assert(lya_restart_probe(&dev) == -EBUSY && registered == 1);
 gpio_get_error = 0;
 no_memory = 1;
 assert(lya_restart_probe(&dev) == -ENOMEM && registered == 1);
 no_memory = 0;
 map_error = -EIO;
 assert(lya_restart_probe(&dev) == -EIO && registered == 1);
 cases += 6;
 struct lya_poweroff poweroff = {&protection, &hold};
 struct sys_off_data data = {&poweroff, NULL};
 for (int i = 0; i < 4; ++i) {
  reset_case(i == 3 ? -EIO : 0x80, 0, 0); expected_reason = 0;
  protection = 0x80ff;
  mmio_persist = i == 1;
  gpio_error = i == 2 ? -EIO : 0;
  gpio_calls = fallback = order = 0;
  assert(lya_poweroff(&data) == NOTIFY_DONE && fallback == 1);
  assert(gpio_calls == !mmio_persist && delay == (i == 0 || i == 3));
  assert(protection == (mmio_persist ? 0x80ff : 0xff));
  assert(calls == (i == 3 ? 1 : 3) && !reads && !writes);
  ++cases;
 }
 printf("PASS: %d restart and POWER_HOLD cases; no hardware access\n", cases);
#else
 printf("PASS: %d restart cases; no hardware access\n", cases);
#endif
 return 0;
}
