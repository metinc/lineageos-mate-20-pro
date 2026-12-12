#!/usr/bin/env python3
"""Exercise the LYA PMIC IRQ provider and ACK's actual nested dispatch loop."""
from pathlib import Path
import subprocess
import hashlib
import json
import tempfile

ROOT = Path(__file__).resolve().parents[1]
driver = (ROOT / 'device/huawei/lya/ack/input/lya-pmic-powerkey.c').read_text()
regmap = (ROOT / 'work/kernel-ack-6.18/keymint-kernel/drivers/base/regmap/regmap-irq.c').read_text()


def block(text, start):
    begin = text.index(start)
    brace = text.index('{', begin)
    depth = 1
    end = brace + 1
    while depth:
        depth += (text[end] == '{') - (text[end] == '}')
        end += 1
    return text[begin:end]


dispatch = block(regmap, 'for (i = 0; i < chip->num_irqs; i++) {\n\t\tif (data->status_buf')
source = r'''
#include <assert.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdarg.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))
#define BIT(n) (1U << (n))
#define KEY_POWER 116
#define IRQ_HANDLED 1
#define IRQF_ONESHOT 1
#define DL_FLAG_AUTOREMOVE_CONSUMER 2
#define EPROBE_DEFER 517
#define ERR_PTR(error) ((void *)(intptr_t)(error))
#define PTR_ERR(ptr) ((int)(intptr_t)(ptr))
#define IS_ERR(ptr) ((uintptr_t)(ptr) >= (uintptr_t)-4095)
typedef int irqreturn_t;
typedef irqreturn_t (*irq_handler_t)(int, void *);
typedef uint8_t u8;
typedef uint64_t u64;
typedef void (*lya_pmic_ocp_notify_t)(void *, u64);
struct spmi_device {int unused;};
struct regmap_irq {unsigned int reg_offset, mask;};
struct regmap_irq_chip {unsigned int num_irqs; struct regmap_irq *irqs;};
struct regmap {unsigned int reg_stride;};
struct regmap_irq_chip_data {unsigned int status_buf[4]; void *domain;};
typedef unsigned atomic_t;
struct atomic_notifier_head {int unused;};
struct lya_pmic_vbus {atomic_t epoch,rises,falls;struct atomic_notifier_head clients;bool enabled;};
struct lya_powerkey {
    void *dev, *input;
    struct lya_pmic_vbus vbus;
    struct regmap_irq_chip_data *irq_data;
    struct regmap_irq irqs[32];
    struct regmap *map;
    struct spmi_device *pmic;
};
struct device {int unused;};
struct platform_device {struct device dev; struct lya_powerkey *key;};
#define LYA_PMIC_VBUS_RISE 1
#define LYA_PMIC_VBUS_FALL 2
static void atomic_inc(atomic_t *v){(*v)++;}
static unsigned notifications;
static unsigned observed_epoch;
static int atomic_notifier_call_chain(struct atomic_notifier_head *h,unsigned event,void *data){
 struct lya_pmic_vbus *v=data;assert(event==LYA_PMIC_VBUS_RISE||event==LYA_PMIC_VBUS_FALL);
 assert(v->epoch==observed_epoch+1);observed_epoch=v->epoch;notifications++;return 0;
}

static int events[4], count, wakes;
static int dev_err_probe(void *dev, int error, const char *message) {return error;}
static unsigned int mask_values[] = {0x3f, 0xff, 0xff, 0xff};
static int read_error;
static int regmap_read(struct regmap *map, unsigned int reg, unsigned int *value) {
    unsigned int banks[] = {0x2a2, 0x2a3, 0x2ad, 0x2ae};
    if (read_error) return read_error;
    for (int i = 0; i < 4; i++) if (banks[i] == reg) {*value = mask_values[i]; return 0;}
    assert(0); return -EINVAL;
}
static int virq_error;
static bool virq_missing;
static int regmap_irq_get_virq(void *data, int index)
{
    return virq_missing ? 0 : virq_error ? virq_error : 100 + index;
}
static void pm_wakeup_event(void *dev, int ms) {assert(ms == 4000); wakes++;}
static void input_report_key(void *input, int code, int value) {
    assert(code == KEY_POWER && count < 4); events[count++] = value;
}
static void input_sync(void *input) {}
static u8 ocp_latches[8];
static int ocp_read_error = -1;
static int ocp_shutdowns, ocp_masks, ocp_notices;
static u64 ocp_snapshot;
static const unsigned int rf_registers[] = {
    0x17, 0x5b, 0x1a, 0x5d, 0x23, 0x66, 0x29, 0x6c, 0x2f, 0x72,
    0x3f, 0x189, 0x40, 0x18a,
};
static unsigned int rf_reads, rf_failure;
static bool rf_sampling;
static int spmi_ext_register_readl(struct spmi_device *pmic, unsigned int reg,
    u8 *value, size_t len)
{
    if (rf_sampling) {
        assert(len == 1 && rf_reads < ARRAY_SIZE(rf_registers));
        assert(reg == rf_registers[rf_reads++]);
        if (rf_reads == rf_failure)
            return -ETIMEDOUT;
        *value = reg;
        return 0;
    }
    assert(reg >= 0x2b5 && reg <= 0x2bc && len == 1);
    if ((int)(reg - 0x2b5) == ocp_read_error)
        return -ETIMEDOUT;
    *value = ocp_latches[reg - 0x2b5];
    return 0;
}
#define dev_err(...) ((void)0)
#define HWPROT_ACT_SHUTDOWN 1
#define GFP_KERNEL 0
static void __hw_protection_trigger(const char *reason, int delay, int action)
{
    assert(!strcmp(reason, "LYA PMIC overcurrent") && delay == 5000);
    assert(action == HWPROT_ACT_SHUTDOWN);
    ocp_shutdowns++;
}
static void disable_irq_nosync(int irq) { assert(irq == 108); ocp_masks++; }
static void ocp_notify(void *data, u64 events)
{
    assert(data == &ocp_notices);
    ocp_notices++;
    ocp_snapshot = events;
}
'''
source += next(x for x in driver.splitlines() if x.startswith('enum { LYA_PMIC_OCP_IRQ ')) + '\n'
for name in ('masks', 'status'):
    line = next(x for x in driver.splitlines() if x.startswith('static const unsigned int ' + name + '[]'))
    source += line + '\n'
source += block(driver, 'static unsigned int irq_reg(') + '\n'
source += block(driver, 'static void init_irqs(') + '\n'
source += 'static int check_irq_masks(struct regmap *map, struct lya_powerkey *key) { unsigned int i, value; int ret; void *dev = NULL;\n'
source += block(driver[driver.index('/* IRQ registration updates'):], 'for (i = 0; i < ARRAY_SIZE(masks); i++)')
source += '\nreturn 0;\n}\n'
source += block(driver, 'static irqreturn_t key_event(') + '\n'
source += block(driver, 'static irqreturn_t vbus_event(') + '\n'
source += r'''
static struct lya_powerkey key;
struct device_attribute;
static struct lya_powerkey *dev_get_drvdata(struct device *dev) { return &key; }
static int sysfs_emit_at(char *buf, int at, const char *format, ...)
{
    va_list args;
    int length;

    va_start(args, format);
    length = vsnprintf(buf + at, 4096 - at, format, args);
    va_end(args);
    return length;
}
static struct platform_device provider = {.key = &key};
static int provider_error, request_error, held, freed, requested;
static bool link_error;
static struct platform_device *lya_pmic_find_provider(struct device *dev, const char *property)
{
    assert(!strcmp(property, "hisilicon,pmic-irqs"));
    if (provider_error)
        return ERR_PTR(provider_error);
    held++;
    return &provider;
}
static struct lya_powerkey *platform_get_drvdata(struct platform_device *pdev) { return pdev->key; }
static void put_pmic(void *dev) { assert(dev == &provider.dev && held > 0); held--; }
static int devm_add_action_or_reset(struct device *dev, void (*action)(void *), void *data) { return 0; }
static void devm_release_action(struct device *dev, void (*action)(void *), void *data) { action(data); }
static bool device_link_add(struct device *dev, struct device *sup, int flags) { return !link_error; }
static void *devm_kzalloc(struct device *dev, size_t size, int flags)
{
    static union { long align; unsigned char bytes[64]; } buffer;
    assert(size <= sizeof(buffer.bytes));
    memset(buffer.bytes, 0, sizeof(buffer.bytes));
    return buffer.bytes;
}
static irq_handler_t requested_thread;
static void *requested_data;
static int devm_request_threaded_irq(struct device *dev, int irq, irq_handler_t top,
    irq_handler_t thread, int flags, const char *name, void *data)
{
    assert(!top && thread && flags == IRQF_ONESHOT && (irq == 108 || irq == 111 || irq == 113));
    requested = irq;
    requested_thread = thread;
    requested_data = data;
    return request_error;
}
static void devm_free_irq(struct device *dev, int irq, void *data) { assert(irq == requested); freed++; }
static irqreturn_t sim_thread(int irq, void *data) { return IRQ_HANDLED; }
'''
for name in ('static int key_read(', 'static ssize_t rf_supply_state_show(',
             'static int lya_pmic_request_irq(', 'static struct platform_device *lya_pmic_get_irq_owner(',
             'int devm_lya_pmic_sim_request_irq('):
    source += block(driver, name) + '\n'
source += block(driver, 'struct lya_pmic_ocp {') + ';\n'
for name in ('static int lya_pmic_read_ocp(', 'static irqreturn_t lya_pmic_ocp_event(',
             'int devm_lya_pmic_modem_ocp_request('):
    source += block(driver, name) + '\n'
source += r'''
static int irq_find_mapping(void *domain, int index) {return 100 + index;}
static void handle_nested_irq(int irq) {if(irq==100||irq==101)assert(key_event(irq, &key) == IRQ_HANDLED);else{assert(irq==103||irq==104);assert(vbus_event(irq,&key)==IRQ_HANDLED);}}
static void dispatch(struct regmap_irq_chip *chip, struct regmap_irq_chip_data *data) {
    struct regmap registers = {.reg_stride = 1}, *map = &registers;
    unsigned int i;
    bool handled = false;
'''
source += dispatch + '\n(void)handled;\n}\n'
source += r'''
int main(void) {
    struct regmap_irq irqs[32] = {0};
    struct regmap_irq_chip chip = {.num_irqs = 32, .irqs = irqs};
    struct regmap_irq_chip_data data = {0};
    unsigned int coverage[4] = {0};
    key.irq_data = &data;
    assert(check_irq_masks(NULL,&key) == 0);
    for (int i = 0; i < 4; i++) {
        unsigned int saved = mask_values[i];
        mask_values[i] ^= 1;
        assert(check_irq_masks(NULL,&key) == -EIO);
        mask_values[i] = saved;
    }
    read_error = -ETIMEDOUT;
    assert(check_irq_masks(NULL,&key) == -ETIMEDOUT);
    read_error = 0;
    init_irqs(irqs, 32);
    for (int i = 0; i < 32; i++) {
        unsigned int bank = irqs[i].reg_offset;
        assert(bank < 4 && !(coverage[bank] & irqs[i].mask));
        coverage[bank] |= irqs[i].mask;
    }
    for (int i = 0; i < 4; i++) assert(coverage[i] == 0xff);
    assert(irq_reg(&data, 0x2a2, 0) == 0x2a2);
    assert(irq_reg(&data, 0x2a2, 2) == 0x2ad);
    assert(irq_reg(&data, 0x2b3, 1) == 0x2b4);
    assert(irq_reg(&data, 0x2b3, 3) == 0x2bf);
    dispatch(&chip, &data); assert(count == 0 && wakes == 0);
    data.status_buf[0] = 0x80;
    dispatch(&chip, &data); assert(count == 1 && events[0] == 1);
    data.status_buf[0] = 0x40;
    dispatch(&chip, &data); assert(count == 2 && events[1] == 0);
    count = 0;
    data.status_buf[0] = 0xc0;
    dispatch(&chip, &data);
    assert(count == 2 && events[0] == 1 && events[1] == 0 && wakes == 4);
    key.vbus.enabled=true;mask_values[0]=0x39;
    assert(check_irq_masks(NULL,&key)==0);
    assert(irqs[3].mask==BIT(1)&&irqs[4].mask==BIT(2));
    count=0;data.status_buf[0]=BIT(1)|BIT(2);dispatch(&chip,&data);
    assert(count==0&&wakes==6&&notifications==2&&key.vbus.epoch==2&&key.vbus.rises==1&&key.vbus.falls==1);
    data.status_buf[0]=0xff&~mask_values[0];dispatch(&chip,&data);
    assert(count==2&&events[0]==1&&events[1]==0&&wakes==10&&notifications==4&&key.vbus.epoch==4);
    init_irqs(key.irqs, ARRAY_SIZE(key.irqs));
    assert(key.irqs[11].reg_offset == 1 && key.irqs[11].mask == BIT(3));
    assert(key.irqs[13].reg_offset == 1 && key.irqs[13].mask == BIT(5));
    assert(devm_lya_pmic_sim_request_irq(NULL, 2, sim_thread, NULL) == -EINVAL && !held);
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, NULL, NULL) == -EINVAL && !held);
    provider_error = -EPROBE_DEFER;
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, sim_thread, NULL) == -EPROBE_DEFER && !held);
    provider_error = 0;
    link_error = true;
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, sim_thread, NULL) == -ENOMEM && !held);
    link_error = false;
    virq_error = -EINVAL;
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, sim_thread, NULL) == -EINVAL && !requested && !held);
    virq_error = 0;
    virq_missing = true;
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, sim_thread, NULL) == -ENXIO && !requested && !held);
    virq_missing = false;
    request_error = -EBUSY;
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, sim_thread, NULL) == -EBUSY && !freed && !held);
    request_error = 0;
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, sim_thread, NULL) == -EIO && freed == 1 && !held);
    read_error = -ETIMEDOUT;
    assert(devm_lya_pmic_sim_request_irq(NULL, 1, sim_thread, NULL) == -ETIMEDOUT && freed == 2 && !held);
    read_error = 0;
    mask_values[1] &= ~BIT(3);
    assert(devm_lya_pmic_sim_request_irq(NULL, 0, sim_thread, NULL) == 111 && held == 1);
    mask_values[1] &= ~BIT(5);
    assert(devm_lya_pmic_sim_request_irq(NULL, 1, sim_thread, NULL) == 113 && held == 2);
    assert(mask_values[0] == 0x39 && mask_values[2] == 0xff && mask_values[3] == 0xff);
    assert(key.irqs[8].reg_offset == 1 && key.irqs[8].mask == BIT(0));
    assert(devm_lya_pmic_modem_ocp_request(NULL, NULL, NULL) == -EINVAL);
    ocp_read_error = 7;
    assert(devm_lya_pmic_modem_ocp_request(NULL, ocp_notify, &ocp_notices) == -ETIMEDOUT && held == 2);
    ocp_read_error = -1;
    ocp_latches[7] = 0x80;
    assert(devm_lya_pmic_modem_ocp_request(NULL, ocp_notify, &ocp_notices) == -EBUSY && held == 2);
    ocp_latches[7] = 0;
    mask_values[1] &= ~BIT(0);
    assert(devm_lya_pmic_modem_ocp_request(NULL, ocp_notify, &ocp_notices) == 0 && held == 3);
    assert(requested == 108 && requested_thread(108, requested_data) == IRQ_HANDLED);
    assert(!ocp_masks && !ocp_shutdowns && !ocp_notices);
    ocp_latches[1] = 0x05;
    ocp_latches[7] = 0x80;
    assert(requested_thread(108, requested_data) == IRQ_HANDLED);
    assert(ocp_snapshot == UINT64_C(0x8000000000000500));
    assert(ocp_masks == 1 && ocp_shutdowns == 1 && ocp_notices == 1);
    assert(ocp_latches[1] == 0x05 && ocp_latches[7] == 0x80);
    ocp_read_error = 7;
    assert(requested_thread(108, requested_data) == IRQ_HANDLED);
    assert(ocp_masks == 2 && ocp_shutdowns == 2 && ocp_notices == 1);
    char rf_snapshot[4096];
    const char *expected = "ldo1 17 5b\nldo3 1a 5d\nldo14 23 66\nldo22 29 6c\nldo28 2f 72\n"
                           "rf0_xo 3f 89\nrf1_xo 40 8a\n";
    rf_sampling = true;
    assert(rf_supply_state_show(NULL, NULL, rf_snapshot) == (ssize_t)strlen(expected));
    assert(rf_reads == ARRAY_SIZE(rf_registers) && !strcmp(rf_snapshot, expected));
    for (rf_failure = 1; rf_failure <= ARRAY_SIZE(rf_registers); rf_failure++) {
        rf_reads = 0;
        assert(rf_supply_state_show(NULL, NULL, rf_snapshot) == -ETIMEDOUT);
        assert(rf_reads == rf_failure);
    }
    puts("ACK_PMIC_POWERKEY_AND_VBUS_HOST_PASS");
}
'''
with tempfile.TemporaryDirectory() as temporary:
    c = Path(temporary) / 'key.c'
    c.write_text(source)
    binary = c.with_suffix('')
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', str(c), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)

reference=ROOT/'reports/huawei-vbus-irq-reference.json'
pinned=json.loads(reference.read_text())
for name,digest in pinned['inputs'].items():
    assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==digest,name
paths=[Path(__file__).resolve(),ROOT/'device/huawei/lya/ack/input/lya-pmic-powerkey.c',
       ROOT/'device/huawei/lya/ack/input/lya-pmic-vbus.h',
       ROOT/'work/kernel-ack-6.18/keymint-kernel/drivers/base/regmap/regmap-irq.c',reference]
report={'status':'real_nested_dispatch_key_and_vbus_epoch_wake_models_passed',
        'hardware_irq_delivery_tested':False,'hardware_attach_wake_tested':False,
        'key_only_mask':'0x3f','key_and_vbus_mask':'0x39','other_banks_mask':'0xff',
        'both_latched_edges_delivered':True,'vbus_does_not_report_key_events':True,
        'epoch_advanced_before_notification':True,'mask_readback_failures_rejected':True,
        'sim_hpd_hardware_irqs':[11,13],
        'sim_hpd_registration_and_readback_failure_verified':True,
        'modem_ocp_hardware_irq':8,
        'modem_ocp_snapshot_and_protective_shutdown_verified':True,
        'modem_rf_supply_read_sequence_and_error_propagation_verified':True,
        'inputs':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
(ROOT/'reports/ack-pmic-vbus-host.json').write_text(json.dumps(report,indent=2)+'\n')
