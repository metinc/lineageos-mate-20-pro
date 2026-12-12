/* SPDX-License-Identifier: GPL-2.0-only */
/* Included by the WLAN cfg80211 adapter. */
#ifdef __KERNEL__
#include <linux/interrupt.h>
#endif

extern bool lya_wifi_wowlan;
extern bool lya_wifi_station_pm;

static const struct wiphy_wowlan_support lya_wowlan_support = {
    .flags = WIPHY_WOWLAN_ANY,
};

static bool lya_wowlan_station_ready(struct wiphy *wiphy)
{
    struct wireless_dev *wdev;
    bool station = false;

    list_for_each_entry(wdev, &wiphy->wdev_list, list) {
        if (!(wdev->netdev ? netif_running(wdev->netdev) : wdev->is_running))
            continue;
        if (station || wdev->iftype != NL80211_IFTYPE_STATION || !wdev->connected || !wdev->ps)
            return false;
        station = true;
    }
    return station;
}

static int lya_wowlan_restore(mac_wiphy_priv_stru *priv)
{
    int irq = priv->lya_wake_irq;
    int ret = disable_irq_wake(irq);

    if (ret) {
        pr_err("LYA_WLAN WoWLAN could not disarm IRQ %d: %d\n", irq, ret);
        return ret;
    }
    priv->lya_wake_irq = 0;
    return 0;
}

static int lya_cfg80211_suspend(struct wiphy *wiphy, struct cfg80211_wowlan *wow)
{
    mac_wiphy_priv_stru *priv = wiphy_priv(wiphy);
    int irq, ret;

    if (!wow)
        return lya_wlan_suspend_quiesce();
    if (!lya_wifi_wowlan || !wow->any)
        return -EOPNOTSUPP;
    /* A positive result lets cfg80211 use its ordinary disconnect path. */
    if (!lya_wowlan_station_ready(wiphy))
        return 1;
    if (!READ_ONCE(lya_wifi_station_pm) || !priv->pst_mac_device || priv->lya_wake_irq)
        return -EBUSY;
    irq = lya_wlan_wake_irq();
    if (irq < 0)
        return irq;
    ret = enable_irq_wake(irq);
    if (ret)
        return ret;
    priv->lya_wake_irq = irq;

    /* The Huawei event carries the suspended screen state and ARP offload
     * policy. The normal transport sleep handshake still requires a firmware
     * ACK and drained rings after submission of the event.
     */
    lya_wlan_pm_begin(&wiphy->dev);
    if (hmac_do_suspend_action(priv->pst_mac_device, OAL_TRUE) == OAL_SUCC)
        ret = lya_wlan_suspend_quiesce();
    else
        ret = -EIO;
    if (ret) {
        if (hmac_do_suspend_action(priv->pst_mac_device, OAL_FALSE) != OAL_SUCC)
            pr_err("LYA_WLAN WoWLAN could not restore firmware mode after abort\n");
        lya_wowlan_restore(priv);
        return ret;
    }

    pr_info("LYA_WLAN WoWLAN armed irq=%d\n", irq);
    return 0;
}

static int lya_cfg80211_resume(struct wiphy *wiphy)
{
    mac_wiphy_priv_stru *priv = wiphy_priv(wiphy);
    int ret = lya_wlan_resume_wake();
    int irq_ret;

    if (!priv->lya_wake_irq)
        return ret;
    irq_ret = lya_wowlan_restore(priv);
    if (!ret && hmac_do_suspend_action(priv->pst_mac_device, OAL_FALSE) != OAL_SUCC)
        ret = -EIO;
    pr_info("LYA_WLAN WoWLAN resumed transport=%d disarm=%d\n", ret, irq_ret);
    return ret ? ret : irq_ret;
}
