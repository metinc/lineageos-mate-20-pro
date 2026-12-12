#!/usr/bin/env python3
"""Fault-test the maintained UDC callback and its guarded source integration."""
import subprocess
import tempfile
from pathlib import Path

from ack_usb_rebind_overlay import transform

ROOT = Path(__file__).resolve().parents[1]
source = ROOT / 'work/kernel-ack-6.18/keymint-kernel/drivers/usb/gadget/udc/core.c'
original = source.read_text()
staged = transform(original)
assert staged.count('device_property_read_bool(gadget->dev.parent,') == 1
assert staged.index('udc->rebind_after_suspend = device_property_read_bool(gadget->dev.parent,') < staged.index('device_initialize(&udc->dev);')
assert '"huawei,rebind-after-suspend"' in staged
assert staged.count('usb_udc_rebind_complete_locked(udc);') == 1
assert staged.index('goto err_connect_control;') < staged.index('usb_udc_rebind_complete_locked(udc);')
for text in (staged, original.replace('\t.name = "gadget",', '\t.name = "changed",')):
    try:
        transform(text)
    except ValueError:
        pass
    else:
        raise AssertionError('must reject duplicate or changed integration')

TEST = r'''
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <sys/types.h>
#define CONFIG_PM_SLEEP 1
#define USB_STATE_CONFIGURED 7
#define container_of(p, type, member) ((type *)((char *)(p) - offsetof(type, member)))
static char logbuf[128];
#define dev_info(dev, ...) ((void)(dev), (void)snprintf(logbuf, sizeof(logbuf), __VA_ARGS__))
#define dev_err(dev, ...) dev_info(dev, __VA_ARGS__)
struct device { int locked; };
struct device_attribute { int unused; };
struct mutex { int locked; };
struct usb_udc;
struct usb_gadget { struct device dev; struct usb_udc *udc; bool connected; int state; };
struct usb_udc {
    struct device dev;
    struct usb_gadget *gadget;
    struct mutex connect_lock;
    bool started, allow_connect, rebind_after_suspend, rebind_pending;
};
struct dev_pm_ops { int (*suspend)(struct device *); };
#define DEVICE_ATTR_RW(name) struct device_attribute dev_attr_##name
#define dev_to_usb_gadget(d) container_of(d, struct usb_gadget, dev)
static void mutex_lock(struct mutex *m) { assert(!m->locked); m->locked = 1; }
static void mutex_unlock(struct mutex *m) { assert(m->locked); m->locked = 0; }
static void device_lock(struct device *d) { assert(!d->locked); d->locked = 1; }
static void device_unlock(struct device *d) { assert(d->locked); d->locked = 0; }
#define sysfs_emit snprintf_emit
static int snprintf_emit(char *buf, const char *fmt, unsigned int enabled) {
    return snprintf(buf, 64, fmt, enabled);
}
static int kstrtobool(const char *buf, bool *b) {
    if (!strcmp(buf, "1")) { *b = true; return 0; }
    if (!strcmp(buf, "0")) { *b = false; return 0; }
    return -EINVAL;
}
static struct usb_udc udc;
static struct usb_gadget gadget;
static int driver_error, disconnect_error, restore_error;
static int suspended, resumed, disconnected, restored;
static int pm_generic_suspend(struct device *d) {
    assert(d == &gadget.dev && d->locked && !udc.connect_lock.locked);
    suspended++; return driver_error;
}
static int pm_generic_resume(struct device *d) {
    assert(d == &gadget.dev && d->locked && !udc.connect_lock.locked);
    resumed++; return 0;
}
static int usb_gadget_disconnect_locked(struct usb_gadget *g) {
    assert(g == &gadget && udc.connect_lock.locked && !udc.allow_connect);
    disconnected++;
    if (!disconnect_error) g->connected = false;
    return disconnect_error;
}
static int usb_udc_connect_control_locked(struct usb_udc *u) {
    assert(u == &udc && u->connect_lock.locked && u->allow_connect);
    restored++; return restore_error;
}
#include "device/huawei/lya/ack/usb/udc-rebind-suspend.inc"
static void reset(void) {
    gadget = (struct usb_gadget){ .udc = &udc, .connected = true, .state = USB_STATE_CONFIGURED };
    gadget.dev.locked = 1;
    udc = (struct usb_udc){ .gadget = &gadget, .started = true,
        .allow_connect = true, .rebind_after_suspend = true };
    driver_error = disconnect_error = restore_error = 0;
    suspended = resumed = disconnected = restored = 0;
}
static int suspend(void) {
    int ret = gadget_rebind_pm_ops.suspend(&gadget.dev);
    assert(!udc.connect_lock.locked && gadget.dev.locked && suspended == 1);
    return ret;
}
int main(void) {
    char buf[64];
    reset(); udc.rebind_after_suspend = false;
    assert(!suspend() && !disconnected && udc.allow_connect);
    reset(); driver_error = -EIO;
    assert(suspend() == -EIO && !disconnected && !resumed && udc.allow_connect);
    reset(); udc.started = false; assert(!suspend() && !disconnected);
    reset(); udc.allow_connect = false; assert(!suspend() && !disconnected);
    reset(); gadget.connected = false; assert(!suspend() && !disconnected);
    for (int state = 0; state <= 8; state++) {
        if (state == USB_STATE_CONFIGURED) continue;
        reset(); gadget.state = state;
        assert(!suspend() && !disconnected && udc.allow_connect);
    }
    reset(); disconnect_error = -ETIMEDOUT;
    assert(suspend() == -ETIMEDOUT && restored == 1 && resumed == 1);
    assert(udc.allow_connect && !udc.rebind_pending);
    reset(); disconnect_error = -EIO; restore_error = -EINVAL;
    assert(suspend() == -EIO && resumed == 1 && restored == 1);
    reset(); assert(!suspend() && disconnected == 1 && !restored && !resumed);
    assert(!gadget.connected && !udc.allow_connect && udc.rebind_pending);
    /* A PM abort must also wait for the owner to replace obsolete descriptors. */
    assert(!pm_generic_resume(&gadget.dev) && !udc.allow_connect);
    gadget.dev.locked = 0;
    assert(rebind_after_suspend_store(&udc.dev, &dev_attr_rebind_after_suspend, "0", 1) == -EBUSY);
    assert(udc.rebind_after_suspend && udc.rebind_pending && !udc.allow_connect);
    mutex_lock(&udc.connect_lock);
    usb_udc_rebind_complete_locked(&udc);
    mutex_unlock(&udc.connect_lock);
    assert(!udc.rebind_pending);
    assert(rebind_after_suspend_store(&udc.dev, &dev_attr_rebind_after_suspend, "0", 1) == 1);
    assert(!udc.rebind_after_suspend);
    assert(rebind_after_suspend_store(&udc.dev, &dev_attr_rebind_after_suspend, "bad", 3) == -EINVAL);
    assert(rebind_after_suspend_show(&udc.dev, &dev_attr_rebind_after_suspend, buf) == 2);
    assert(!strcmp(buf, "0\n") && !gadget.dev.locked && !udc.connect_lock.locked);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-udc-rebind-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(TEST)
    subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror',
                    '-Wno-unused-parameter', '-I' + str(ROOT),
                    str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('ACK_USB_REBIND_CALLBACK_PASS')
