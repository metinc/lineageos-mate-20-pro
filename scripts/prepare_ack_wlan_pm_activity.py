#!/usr/bin/env python3
"""Stage balanced WLAN software-activity accounting for system teardown."""
import shutil


def adapt_wowlan(target, source, replace):
    wal = target / 'wifi/wal/wal_linux_cfg80211.c'
    data = wal.read_bytes()
    anchor = b'            wal_cfgvendor_init(pst_wiphy);'
    data = replace(data, anchor, b'''            if (lya_wifi_wowlan)
                pst_wiphy->wowlan = &lya_wowlan_support;
''' + anchor, 1)
    wal.write_bytes(data)
    shutil.copyfile(source / 'lya-wlan-wowlan.inc', wal.parent / 'lya-wlan-wowlan.inc')

    header = target / 'wifi/hmac/mac_device.h'
    anchor = b'} mac_wiphy_priv_stru;'
    header.write_bytes(replace(header.read_bytes(), anchor,
                               b'    int lya_wake_irq;\n' + anchor, 1))
    header = target / 'platform/pm/plat_pm_wlan.h'
    anchor = b'int lya_wlan_suspend_quiesce(void);'
    header.write_bytes(replace(header.read_bytes(), anchor,
                               b'int lya_wlan_wake_irq(void);\n' + anchor, 1))

    bus = target / 'platform/oal/oal_hcc_bus.c'
    data = bus.read_bytes()
    start = data.index(b'OAL_STATIC int32_t oal_register_gpio_intr(hcc_bus_dev *pst_bus_dev)\n{')
    end = data.index(b'\n/*', start + 1)
    part = replace(data[start:end], b'    int32_t ret;',
                   b'''    extern bool lya_wifi_wowlan;
    unsigned long irq_flags = IRQF_TRIGGER_RISING | IRQF_DISABLED;
    int32_t ret;''', 1)
    anchor = b'    unsigned int wlan_irq = pst_board->wlan_irq;'
    part = replace(part, anchor, anchor + b'''

    /* System wake IRQs must be armed by the PM IRQ core, not NO_SUSPEND. */
    if (!lya_wifi_wowlan)
        irq_flags |= IRQF_NO_SUSPEND;''', 1)
    part = replace(part, b'IRQF_NO_SUSPEND | IRQF_TRIGGER_RISING | IRQF_DISABLED,',
                   b'irq_flags,', 2)
    bus.write_bytes(data[:start] + part + data[end:])

    hmac = target / 'wifi/hmac/hmac_device.c'
    data = hmac.read_bytes()
    start = data.index(b'void hmac_do_suspend_action(')
    end = data.index(b'\n#ifdef CONFIG_HAS_EARLYSUSPEND', start)
    part = replace(data[start:end], b'void hmac_do_suspend_action(',
                   b'uint32_t hmac_do_suspend_action(', 1)
    part = replace(part, b'    uint32_t ret;', b'    uint32_t ret = OAL_FAIL;', 1)
    part = replace(part, b'    mac_cfg_suspend_stru st_suspend;', b'    mac_cfg_suspend_stru st_suspend = {0};', 1)
    part = replace(part, b'        return;\n', b'        return OAL_ERR_CODE_PTR_NULL;\n', 2)
    part = replace(part, b'    oal_spin_unlock(&pst_hmac_device->st_suspend_lock);\n}\n',
                   b'    oal_spin_unlock(&pst_hmac_device->st_suspend_lock);\n    return ret;\n}\n', 1)
    hmac.write_bytes(data[:start] + part + data[end:])
    header = target / 'wifi/inc/hmac_ext_if.h'
    header.write_bytes(replace(header.read_bytes(), b'void hmac_do_suspend_action(',
                               b'uint32_t hmac_do_suspend_action(', 1))


def adapt(target, root, replace):
    source = root / 'device/huawei/lya/ack/wifi'
    header = target / 'platform/inc/oal/oal_schedule.h'
    data = header.read_bytes()
    data = replace(data, b'    uintptr_t locked_addr; /* the locked address */',
                   b'''    bool lya_pm_software;
    bool lya_pm_drains;
    bool lya_pm_reference_only;
    long lya_pm_timeout;
    unsigned long lya_pm_deadline;
    uintptr_t locked_addr; /* the locked address */''', 1)
    data = replace(data, b'OAL_STATIC OAL_INLINE void oal_wake_lock(oal_wakelock_stru *pst_wakelock)',
                   b'#include "lya-wlan-pm-activity.h"\n\n'
                   b'OAL_STATIC OAL_INLINE void oal_wake_lock(oal_wakelock_stru *pst_wakelock)', 1)
    data = replace(data, b'''    if (!pst_wakelock->lock_count) {
        __pm_stay_awake(pst_wakelock->st_wakelock.source);
        pst_wakelock->locked_addr = (uintptr_t)_RET_IP_;
    }
    pst_wakelock->lock_count++;''',
                   b'''    lya_pm_activity_get(pst_wakelock);
    pst_wakelock->lock_count++;''', 1)
    data = replace(data, b'''        if (!pst_wakelock->lock_count) {
            __pm_relax(pst_wakelock->st_wakelock.source);''',
                   b'''        if (!pst_wakelock->lock_count) {
            lya_pm_activity_put(pst_wakelock);''', 1)
    data = replace(data, b'''    if (msec < 0) {
        __pm_stay_awake(pst_wakelock->st_wakelock.source);
    } else {
        __pm_wakeup_event(pst_wakelock->st_wakelock.source, (uint32_t)msec);
    }''', b'    lya_pm_activity_timeout(pst_wakelock, msec, false);', 1)
    data = replace(data, b'''    __pm_relax(pst_wakelock->st_wakelock.source);
    pst_wakelock->locked_addr = (uintptr_t)0x0;
    pst_wakelock->lock_count = 0;''',
                   b'''    lya_pm_activity_force_put(pst_wakelock);
    pst_wakelock->locked_addr = (uintptr_t)0x0;
    pst_wakelock->lock_count = 0;''', 1)
    header.write_bytes(data)
    shutil.copyfile(source / 'lya-wlan-pm-activity.h', header.parent / 'lya-wlan-pm-activity.h')
    schedule = target / 'platform/oal/oal_schedule.c'
    with schedule.open('ab') as stream:
        stream.write(b'\n#include <linux/freezer.h>\n#include <linux/suspend.h>\n#include "lya-wlan-pm-activity.inc"\n')
    shutil.copyfile(source / 'lya-wlan-pm-activity.inc', schedule.parent / 'lya-wlan-pm-activity.inc')
    markings = (
        ('platform/pm/plat_pm_wlan.c', '&pst_wlan_pm->st_pm_wakelock', '"wifi_pm_wakelock"', True),
        ('platform/pm/plat_pm_wlan.c', '&pst_wlan_pm->st_delaysleep_wakelock', '"wifi_delaysleep_wakelock"', False),
        ('platform/oal/oal_hcc_host.c', '&hcc->tx_wake_lock', '"hcc_tx"', True),
        ('platform/oal/oal_hcc_bus.c', '&pst_bus->st_bus_wakelock', 'wakelock_name', True),
        ('wifi/wal/wal_main.c', '&g_st_wal_wakelock', '"wlan_wal_lock"', True),
        # The only HMAC user is hmac_do_suspend_action's local command submission.
        ('wifi/hmac/hmac_main.c', '&g_st_hmac_wakelock', '"wlan_hmac_wakelock"', True),
    )
    for name, obj, label, drains in markings:
        path = target / name
        old = f'oal_wake_lock_init({obj}, {label});'.encode()
        new = f'oal_wake_lock_init_activity({obj}, {label}, {str(drains).lower()});'.encode()
        path.write_bytes(replace(path.read_bytes(), old, new, 1))
    pm = target / 'platform/pm/plat_pm_wlan.c'
    data = pm.read_bytes()
    start = data.index(b'oal_uint wlan_pm_wakeup_host(void)')
    end = data.index(b'\nint32_t wlan_pm_work_submit(', start)
    part = replace(data[start:end],
                   b'    oal_wake_lock_timeout(&pst_wlan_pm->st_pm_wakelock, WLAN_WAKELOCK_NO_TIMEOUT);',
                   b'    if (lya_wlan_host_wake_deferred(pst_wlan_pm))\n        return OAL_SUCC;', 1)
    declaration = b'static bool lya_wlan_host_wake_deferred(struct wlan_pm_s *pm);\n\n'
    pm.write_bytes(data[:start] + declaration + part + data[end:])
    wal = target / 'wifi/wal/wal_linux_cfg80211.c'
    data = wal.read_bytes()
    anchor = b'    oam_warning_log1(0, OAM_SF_ANY, "{wal_cfg80211_disconnect:: deauth us_reason_code=%d}", us_reason_code);'
    data = replace(data, anchor, b'    lya_wlan_pm_begin(&pst_wiphy->dev);\n\n' + anchor, 1)
    wal.write_bytes(data)
    pm = target / 'platform/pm/plat_pm.c'
    data = pm.read_bytes()
    anchor = b'static int pf_suspend_notify(struct notifier_block *notify_block, unsigned long mode, void *unused)\n{'
    data = replace(data, anchor, anchor + b'\n    if (mode == PM_POST_SUSPEND || mode == PM_POST_HIBERNATION)\n        lya_wlan_pm_end();\n', 2)
    pm.write_bytes(data)
    adapt_wowlan(target, source, replace)
