/* SPDX-License-Identifier: GPL-2.0-only */
/* Included after OAL wake-lock types and registry declarations. Lock helpers
 * run under the object's OAL spinlock. They never discard busy references.
 */
#ifndef LYA_WLAN_PM_ACTIVITY_H
#define LYA_WLAN_PM_ACTIVITY_H
#include <linux/jiffies.h>

struct device;
extern bool lya_wlan_pm_activity;
void lya_wlan_pm_begin(struct device *dev);
void lya_wlan_pm_end(void);
bool lya_wlan_pm_busy(void);

static inline bool lya_pm_activity_only(oal_wakelock_stru *w)
{
    return w->lya_pm_software && READ_ONCE(lya_wlan_pm_activity);
}

static inline void lya_pm_activity_get(oal_wakelock_stru *w)
{
    if (!w->lock_count) {
        w->lya_pm_reference_only = lya_pm_activity_only(w);
        if (!w->lya_pm_reference_only)
            __pm_stay_awake(w->st_wakelock.source);
        w->locked_addr = (uintptr_t)_RET_IP_;
    } else if (w->lya_pm_reference_only && !lya_pm_activity_only(w)) {
        /* Abort/thaw may overlap a new runtime request. Promote all remaining
         * references before admitting it; releases remain balanced in any order.
         */
        __pm_stay_awake(w->st_wakelock.source);
        w->lya_pm_reference_only = false;
    }
}

static inline void lya_pm_activity_put(oal_wakelock_stru *w)
{
    if (!w->lya_pm_reference_only)
        __pm_relax(w->st_wakelock.source);
    w->lya_pm_reference_only = false;
}

static inline void lya_pm_activity_timeout(oal_wakelock_stru *w, int msec,
                                         bool wake_event)
{
    if (!wake_event && lya_pm_activity_only(w)) {
        w->lya_pm_timeout = msec < 0 ? -1 : (msec ? 1 : 0);
        w->lya_pm_deadline = jiffies + msecs_to_jiffies(msec > 0 ? msec : 0);
        return;
    }
    if (!wake_event)
        w->lya_pm_timeout = 0;
    if (msec < 0)
        __pm_stay_awake(w->st_wakelock.source);
    else
        __pm_wakeup_event(w->st_wakelock.source, msec);
}

static inline void lya_pm_activity_force_put(oal_wakelock_stru *w)
{
    __pm_relax(w->st_wakelock.source);
    w->lya_pm_reference_only = false;
    w->lya_pm_timeout = 0;
}

static inline bool lya_pm_activity_held(oal_wakelock_stru *w)
{
    return w->lock_count || w->lya_pm_timeout < 0 ||
           (w->lya_pm_timeout > 0 && time_before(jiffies, w->lya_pm_deadline)) ||
           (w->st_wakelock.source && w->st_wakelock.source->active);
}

static inline void lya_pm_activity_promote(oal_wakelock_stru *w)
{
    unsigned long now = jiffies;

    if (w->lock_count) {
        if (w->lya_pm_reference_only) {
            __pm_stay_awake(w->st_wakelock.source);
            w->lya_pm_reference_only = false;
        }
    } else if (w->lya_pm_timeout < 0) {
        __pm_stay_awake(w->st_wakelock.source);
    } else if (w->lya_pm_timeout > 0 && time_before(now, w->lya_pm_deadline)) {
        __pm_wakeup_event(w->st_wakelock.source,
                         jiffies_to_msecs(w->lya_pm_deadline - now));
    }
    w->lya_pm_timeout = 0;
}

static inline void oal_wake_lock_init_activity(oal_wakelock_stru *w,
                                              char *name, bool drains)
{
    unsigned long flags;

    oal_wake_lock_init(w, name);
    oal_spin_lock_irq_save(&g_wakelock_lock, &flags);
    w->lya_pm_software = true;
    w->lya_pm_drains = drains;
    oal_spin_unlock_irq_restore(&g_wakelock_lock, &flags);
}

/* An unsolicited device-to-host GPIO wake always reports a real wake event,
 * even while local teardown uses activity references on this same object.
 */
static inline void oal_wake_lock_timeout_event(oal_wakelock_stru *w, int msec)
{
    unsigned long flags;

    oal_spin_lock_irq_save(&w->lock, &flags);
    lya_pm_activity_timeout(w, msec, true);
    w->locked_addr = (uintptr_t)_RET_IP_;
    oal_spin_unlock_irq_restore(&w->lock, &flags);
}
#endif
