/* SPDX-License-Identifier: GPL-2.0-only */
/* Included after the vendor WLAN PM work functions. */
#ifdef __KERNEL__
#include <linux/spinlock.h>
#endif

static DEFINE_SPINLOCK(lya_wlan_resume_lock);
static bool lya_wlan_resume_owned;
static unsigned int lya_wlan_deferred_wakes;

bool lya_wlan_runtime_parked(void)
{
    return READ_ONCE(lya_wlan_resume_owned);
}

void lya_wlan_tx_queued(void)
{
    unsigned long flags;
    bool parked;

    spin_lock_irqsave(&lya_wlan_resume_lock, flags);
    parked = lya_wlan_resume_owned;
    spin_unlock_irqrestore(&lya_wlan_resume_lock, flags);

    if (parked)
        pm_system_wakeup();
}

static bool lya_wlan_host_wake_deferred(struct wlan_pm_s *pm)
{
    unsigned long flags;
    bool defer;

    spin_lock_irqsave(&lya_wlan_resume_lock, flags);
    defer = lya_wlan_resume_owned;
    if (defer)
        lya_wlan_deferred_wakes++;
    else
        oal_wake_lock_timeout_event(&pm->st_pm_wakelock, WLAN_WAKELOCK_NO_TIMEOUT);
    spin_unlock_irqrestore(&lya_wlan_resume_lock, flags);

    /* Preserve the real GPIO wake without arming a second transport wake.
     * An ACK continues through the independent PCIe GPIO ACK callback.
     */
    if (defer)
        pm_system_wakeup();
    return defer;
}

static bool lya_wlan_take_resume(struct wlan_pm_s *pm)
{
    unsigned long flags;
    bool owned;

    /* The ordinary IRQ path takes its wakelock under the same lock, so a
     * worker submitted before this handoff prevents successful quiesce.
     */
    spin_lock_irqsave(&lya_wlan_resume_lock, flags);
    owned = !oal_wakelock_active(&pm->st_pm_wakelock);
    if (owned)
        WRITE_ONCE(lya_wlan_resume_owned, true);
    spin_unlock_irqrestore(&lya_wlan_resume_lock, flags);
    return owned;
}

static unsigned int lya_wlan_release_resume(void)
{
    unsigned long flags;
    unsigned int deferred;

    spin_lock_irqsave(&lya_wlan_resume_lock, flags);
    WRITE_ONCE(lya_wlan_resume_owned, false);
    deferred = lya_wlan_deferred_wakes;
    lya_wlan_deferred_wakes = 0;
    spin_unlock_irqrestore(&lya_wlan_resume_lock, flags);
    return deferred;
}

int lya_wlan_wake_irq(void)
{
    struct wlan_pm_s *pm = wlan_pm_get_drv();
    hcc_bus_dev *bus_dev;

    if (!pm || !READ_ONCE(pm->wlan_pm_enable) ||
        READ_ONCE(pm->wlan_power_state) == POWER_STATE_SHUTDOWN ||
        !pm->pst_bus || pm->pst_bus->bus_type != HCC_BUS_PCIE)
        return -ENODEV;
    bus_dev = pm->pst_bus->bus_dev;
    if (!bus_dev || bus_dev->wlan_irq <= 0 || READ_ONCE(bus_dev->irq_stat))
        return -ENODEV;
    return bus_dev->wlan_irq;
}

int lya_wlan_suspend_quiesce(void)
{
    struct wlan_pm_s *pm = wlan_pm_get_drv();
    struct hcc_handler *hcc;
    extern bool lya_wifi_host_pm;
    unsigned long deadline;
    unsigned int attempts = 0;
    int ret;

    if (!pm)
        return -ENODEV;
    if (READ_ONCE(pm->wlan_power_state) == POWER_STATE_SHUTDOWN)
        return 0;
    hcc = hcc_get_110x_handler();
    if (!pm->pst_bus || !hcc)
        return -ENODEV;
    if (!READ_ONCE(lya_wifi_host_pm) || !READ_ONCE(pm->wlan_pm_enable))
        return -EBUSY;

    /* cfg80211 has issued its final teardown commands. Use the normal
     * host-ring check, firmware request/ACK and sleep-command error handling;
     * never force the wake lock or the firmware sleep state here. A pending
     * sleep worker is equally usable, so check its result after flushing it.
     */
    deadline = jiffies + msecs_to_jiffies(1000);
    do {
        attempts++;
        (void)wlan_pm_work_submit(pm, &pm->st_sleep_work);
        flush_work(&pm->st_sleep_work);

        hcc_tx_transfer_lock(hcc);
        ret = READ_ONCE(pm->wlan_dev_state) == HOST_ALLOW_TO_SLEEP &&
              !hcc_bus_wakelock_active(pm->pst_bus) &&
              !lya_wlan_pm_busy() && lya_wlan_take_resume(pm) ? 0 : -EBUSY;
        hcc_tx_transfer_unlock(hcc);
        if (!ret || time_after_eq(jiffies, deadline))
            break;
        /* Retry at the vendor idle-worker cadence while final cfg80211 TX
         * is reclaimed. Hold no transport/registry lock while waiting.
         */
        msleep(WLAN_SLEEP_TIMER_PERIOD);
    } while (time_before(jiffies, deadline));
    pr_info("LYA_WLAN cfg80211 quiesce ret=%d attempts=%u\n", ret, attempts);
    return ret;
}

int lya_wlan_resume_wake(void)
{
    struct wlan_pm_s *pm = wlan_pm_get_drv();
    struct hcc_handler *hcc = hcc_get_110x_handler();
    unsigned int deferred;
    int ret = -ENODEV;

    if (!pm)
        goto release;
    if (READ_ONCE(pm->wlan_power_state) == POWER_STATE_SHUTDOWN) {
        ret = 0;
        goto release;
    }
    if (!pm->pst_bus || !hcc)
        goto release;

    /* PCI has resumed and released sr_wake_sema before its wiphy child.
     * Reuse the normal GPIO wake/ACK path before cfg80211 admits new work.
     */
    hcc_tx_transfer_lock(hcc);
    ret = wlan_pm_wakeup_dev() == OAL_SUCC ? 0 : -EIO;
    deferred = lya_wlan_release_resume();
    hcc_tx_transfer_unlock(hcc);
    hcc_sched_transfer(hcc);
    pr_info("LYA_WLAN cfg80211 resume ret=%d deferred_gpio=%u\n", ret, deferred);
    return ret;

release:
    lya_wlan_release_resume();
    if (hcc)
        hcc_sched_transfer(hcc);
    return ret;
}
