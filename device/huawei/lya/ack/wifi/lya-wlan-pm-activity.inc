/* SPDX-License-Identifier: GPL-2.0-only */
/* Registry lock -> OAL object lock -> wakeup-source lock. Ordinary acquisition
 * never takes the registry lock. Exit removes an object before freeing it.
 */
bool lya_wlan_pm_activity;
EXPORT_SYMBOL_GPL(lya_wlan_pm_activity);

void lya_wlan_pm_begin(struct device *dev)
{
    extern bool lya_wifi_host_pm;
    /* cfg80211 calls disconnect before the driver's suspend callback. Limit
     * activity-only accounting to this device-PM interval after task freezing.
     */
    if (!READ_ONCE(lya_wifi_host_pm) || !pm_suspend_in_progress() ||
        !READ_ONCE(pm_nosig_freezing) ||
        !dev->power.is_prepared)
        return;
    if (!READ_ONCE(lya_wlan_pm_activity)) {
        WRITE_ONCE(lya_wlan_pm_activity, true);
        pr_info("LYA_WLAN PM teardown activity begin\n");
    }
}
EXPORT_SYMBOL_GPL(lya_wlan_pm_begin);

bool lya_wlan_pm_busy(void)
{
    oal_dlist_head_stru *entry;
    oal_dlist_head_stru *next;
    unsigned long registry_flags;
    unsigned long flags;
    bool busy = false;

    oal_spin_lock_irq_save(&g_wakelock_lock, &registry_flags);
    oal_dlist_search_for_each_safe(entry, next, &g_wakelock_head) {
        oal_wakelock_stru *w = oal_dlist_get_entry(entry, oal_wakelock_stru, list);

        if (!w->lya_pm_software || !w->lya_pm_drains)
            continue;
        oal_spin_lock_irq_save(&w->lock, &flags);
        busy = lya_pm_activity_held(w);
        oal_spin_unlock_irq_restore(&w->lock, &flags);
        if (busy)
            break;
    }
    oal_spin_unlock_irq_restore(&g_wakelock_lock, &registry_flags);
    return busy;
}
EXPORT_SYMBOL_GPL(lya_wlan_pm_busy);

void lya_wlan_pm_end(void)
{
    oal_dlist_head_stru *entry;
    oal_dlist_head_stru *next;
    unsigned long registry_flags;
    unsigned long flags;

    oal_spin_lock_irq_save(&g_wakelock_lock, &registry_flags);
    if (!READ_ONCE(lya_wlan_pm_activity))
        goto out;
    WRITE_ONCE(lya_wlan_pm_activity, false);
    oal_dlist_search_for_each_safe(entry, next, &g_wakelock_head) {
        oal_wakelock_stru *w = oal_dlist_get_entry(entry, oal_wakelock_stru, list);

        if (!w->lya_pm_software)
            continue;
        oal_spin_lock_irq_save(&w->lock, &flags);
        lya_pm_activity_promote(w);
        oal_spin_unlock_irq_restore(&w->lock, &flags);
    }
    pr_info("LYA_WLAN PM teardown activity end\n");
out:
    oal_spin_unlock_irq_restore(&g_wakelock_lock, &registry_flags);
}
EXPORT_SYMBOL_GPL(lya_wlan_pm_end);
