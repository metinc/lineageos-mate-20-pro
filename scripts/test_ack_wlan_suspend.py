#!/usr/bin/env python3
"""Exercise WLAN quiesce, ordered wake, and retained-station suspend."""
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# cfg80211 rejects an incomplete PM callback pair at wiphy allocation time.
# Check the generated registration too, not just the quiesce helper in isolation.
staged = ROOT / 'work/lya-hi1103-kbuild/hi1105'
ops = (staged / 'wifi/wal/wal_linux_cfg80211.c').read_bytes().split(
    b'OAL_STATIC oal_cfg80211_ops_stru g_wal_cfg80211_ops = {', 1)[1].split(b'\n};', 1)[0]
assert b'.suspend = lya_cfg80211_suspend,' in ops
assert b'.resume = lya_cfg80211_resume,' in ops

# Every host transfer that can wake PCIe must check ownership after taking
# the same lock used to quiesce the device. The wait predicate keeps the
# thread asleep while queued work is preserved for resume.
host = (staged / 'platform/oal/oal_hcc_host.c').read_bytes()
send = host.split(b'int hcc_send_tx_queue(', 1)[1].split(b'\n}', 1)[0]
assert send.index(b'hcc_tx_transfer_lock(hcc);') < send.index(b'lya_wlan_runtime_parked()')
assert send.index(b'lya_wlan_runtime_parked()') < send.index(b'hcc_send_tx_queue_by_pcie(')
assert b'!lya_wlan_runtime_parked() &&\n' in host
for variant, name, process in [('edma', 'pcie_edma_linux.c', 'pcie'), ('ete', 'ete_linux.c', 'ete')]:
    pending = (staged / f'platform/oal/pcie/{variant}/{name}').read_bytes().split(
        f'OAL_STATIC int32_t oal_pcie_{variant}_pending_signal_process('.encode(), 1)[1].split(b'\n}', 1)[0]
    assert pending.index(b'hcc_tx_transfer_lock(') < pending.index(b'lya_wlan_runtime_parked()')
    assert pending.index(b'lya_wlan_runtime_parked()') < pending.index(
        f'ret = oal_{process}_host_pending_signal_process('.encode())

SOURCE = r'''
#include <assert.h>
#include <stdbool.h>
#include <errno.h>
#include <stdio.h>
#define READ_ONCE(x) (x)
#define WRITE_ONCE(x, y) ((x) = (y))
#define POWER_STATE_SHUTDOWN 0
#define HOST_ALLOW_TO_SLEEP 1
#define OAL_SUCC 0
#define OAL_TRUE true
#define OAL_FALSE false
#define HCC_BUS_PCIE 1
#define WLAN_WAKELOCK_NO_TIMEOUT (-1)
#define DEFINE_SPINLOCK(lock) int lock
#define spin_lock_irqsave(lock, flags) do { assert(!*(lock)); *(lock)=1; (flags)=1; } while (0)
#define spin_unlock_irqrestore(lock, flags) do { assert(*(lock) && (flags)); *(lock)=0; } while (0)
#define pr_info(...) ((void)snprintf(logbuf,sizeof(logbuf),__VA_ARGS__))
#define pr_err(...) pr_info(__VA_ARGS__)
static char logbuf[128];
#define WLAN_SLEEP_TIMER_PERIOD 20
#define msecs_to_jiffies(x) (x)
#define time_before(a,b) ((long)((a)-(b)) < 0)
#define time_after_eq(a,b) (!time_before(a,b))
static unsigned long jiffies;
struct work_struct { int unused; };
struct hcc_handler { int unused; } handler;
typedef struct { int wlan_irq, irq_stat; } hcc_bus_dev;
static hcc_bus_dev dev;
static struct { int bus_type; hcc_bus_dev *bus_dev; } bus;
struct wlan_pm_s {
    int wlan_power_state, wlan_pm_enable, wlan_dev_state, st_pm_wakelock;
    typeof(bus) *pst_bus;
    struct work_struct st_sleep_work;
} state, *current;
bool lya_wifi_host_pm;
static int bus_lock, pending, acknowledged, pm_lock, wake_race;
static int submitted, flushed, locked, missing_hcc, resuming, wake_ret, wakes;
static int ack_after, refs, release_after;
static int runtime_wakes, wake_events, scheduled;
static void msleep(unsigned int ms) { assert(!locked); jiffies += ms; }
static bool lya_wlan_pm_busy(void) {
    assert(locked); return refs && flushed < release_after;
}
static struct wlan_pm_s *wlan_pm_get_drv(void) { return current; }
static struct hcc_handler *hcc_get_110x_handler(void) {
    return missing_hcc ? 0 : &handler;
}
static int wlan_pm_work_submit(struct wlan_pm_s *p, struct work_struct *w) {
    assert(p == &state && w == &state.st_sleep_work && !locked);
    submitted++;
    return pending ? -EBUSY : 0;
}
static void flush_work(struct work_struct *w) {
    assert(w == &state.st_sleep_work && submitted == flushed + 1 && !locked);
    flushed++;
    /* Only the simulated vendor worker may change state/release its lock. */
    state.wlan_dev_state = flushed >= ack_after ? acknowledged : 0;
    state.st_pm_wakelock = pm_lock;
}
static void hcc_tx_transfer_lock(struct hcc_handler *h) {
    assert(h == &handler && (resuming || flushed >= 1) && !locked);
    locked = 1;
    if (wake_race) state.wlan_dev_state = 0;
}
static void hcc_tx_transfer_unlock(struct hcc_handler *h) {
    assert(h == &handler && locked); locked = 0;
}
static int oal_wakelock_active(int *p) { assert(locked); return *p; }
static int hcc_bus_wakelock_active(typeof(bus) *p) {
    assert(locked && p == &bus); return bus_lock;
}
static int wlan_pm_wakeup_dev(void) { assert(locked); wakes++; return wake_ret; }
static void hcc_sched_transfer(struct hcc_handler *h) {
    assert(h == &handler && !locked); scheduled++;
}
static void oal_wake_lock_timeout_event(int *p, int timeout) {
    assert(p == &state.st_pm_wakelock && timeout == WLAN_WAKELOCK_NO_TIMEOUT);
    *p = pm_lock = 1;
    runtime_wakes++;
}
static void pm_system_wakeup(void) { wake_events++; }
#include "device/huawei/lya/ack/wifi/lya-wlan-suspend.inc"

#define WIPHY_WOWLAN_ANY 1
#define NL80211_IFTYPE_STATION 2
#define list_for_each_entry(entry, head, member) \
    for (entry = *(head); entry; entry = entry->member)
struct wiphy_wowlan_support { unsigned flags; };
struct cfg80211_wowlan { bool any; };
struct wireless_dev {
    bool *netdev;
    bool is_running, connected, ps;
    int iftype;
    struct wireless_dev *list;
};
typedef struct { int *pst_mac_device, lya_wake_irq; } mac_wiphy_priv_stru;
struct wiphy { mac_wiphy_priv_stru priv; struct wireless_dev *wdev_list; int dev; };
static struct wiphy phy;
static struct wireless_dev station;
static int mac;
static int armed, irq_error, sleep_error, restore_error;
static bool running, firmware_suspended;
bool lya_wifi_wowlan, lya_wifi_station_pm;
static void *wiphy_priv(struct wiphy *w) { return &w->priv; }
static bool netif_running(bool *state) { return *state; }
static int enable_irq_wake(int irq) {
    assert(irq == dev.wlan_irq && !armed);
    if (irq_error) return irq_error;
    armed = irq;
    return 0;
}
static int disable_irq_wake(int irq) {
    assert(irq == armed);
    armed = 0;
    return 0;
}
static void lya_wlan_pm_begin(int *target) { assert(target == &phy.dev); }
static int hmac_do_suspend_action(int *device, bool asleep) {
    assert(device == &mac && !locked);
    if ((asleep && sleep_error) || (!asleep && restore_error))
        return -EIO;
    firmware_suspended = asleep;
    return OAL_SUCC;
}
#include "device/huawei/lya/ack/wifi/lya-wlan-wowlan.inc"

static void reset(void) {
    dev = (hcc_bus_dev){ .wlan_irq = 85 };
    bus = (typeof(bus)){ .bus_type = HCC_BUS_PCIE, .bus_dev = &dev };
    state = (struct wlan_pm_s){ .wlan_power_state = 1,
        .wlan_pm_enable = 1, .pst_bus = &bus };
    current = &state; lya_wifi_host_pm = true;
    bus_lock = pending = pm_lock = wake_race = missing_hcc = 0;
    submitted = flushed = locked = 0; acknowledged = 1;
    resuming = wake_ret = wakes = 0;
    runtime_wakes = wake_events = scheduled = 0;
    lya_wlan_release_resume();
    jiffies = 0; ack_after = 1; refs = 0; release_after = 1000;
    running = true;
    station = (struct wireless_dev){ .netdev = &running, .connected = true, .ps = true,
                                     .iftype = NL80211_IFTYPE_STATION };
    phy = (struct wiphy){ .priv.pst_mac_device = &mac, .wdev_list = &station };
    lya_wifi_wowlan = lya_wifi_station_pm = true;
    armed = irq_error = sleep_error = restore_error = 0;
    firmware_suspended = false;
}
int main(void) {
    reset(); current = 0; assert(lya_wlan_suspend_quiesce() == -ENODEV);
    reset(); state.wlan_power_state = 0;
    assert(lya_wlan_suspend_quiesce() == 0 && !submitted);
    reset(); state.pst_bus = 0;
    assert(lya_wlan_suspend_quiesce() == -ENODEV && !submitted);
    reset(); missing_hcc = 1;
    assert(lya_wlan_suspend_quiesce() == -ENODEV && !submitted);
    reset(); lya_wifi_host_pm = false;
    assert(lya_wlan_suspend_quiesce() == -EBUSY && !submitted);
    reset(); state.wlan_pm_enable = 0;
    assert(lya_wlan_suspend_quiesce() == -EBUSY && !submitted);
    reset(); acknowledged = 0;
    assert(lya_wlan_suspend_quiesce() == -EBUSY && !locked);
    reset(); pm_lock = 1;
    assert(lya_wlan_suspend_quiesce() == -EBUSY && !locked);
    reset(); bus_lock = 1;
    assert(lya_wlan_suspend_quiesce() == -EBUSY && !locked);
    reset(); wake_race = 1;
    assert(lya_wlan_suspend_quiesce() == -EBUSY && !locked);
    reset(); assert(lya_wlan_suspend_quiesce() == 0 && flushed == 1 && !locked);
    reset(); pending = 1;
    assert(lya_wlan_suspend_quiesce() == 0 && flushed == 1 && !locked);
    reset(); ack_after = 3;
    assert(lya_wlan_suspend_quiesce() == 0 && flushed == 3 && jiffies == 40 && !locked);
    reset(); refs = 1; release_after = 3;
    assert(lya_wlan_suspend_quiesce() == 0 && flushed == 3 && jiffies == 40);
    reset(); refs = 1;
    assert(lya_wlan_suspend_quiesce() == -EBUSY && jiffies == 1000 && !locked);
    reset(); current = 0; assert(lya_wlan_resume_wake() == -ENODEV && !wakes);
    reset(); state.wlan_power_state = 0;
    assert(lya_wlan_resume_wake() == 0 && !wakes);
    reset(); state.pst_bus = 0;
    assert(lya_wlan_resume_wake() == -ENODEV && !wakes);
    reset(); missing_hcc = 1;
    assert(lya_wlan_resume_wake() == -ENODEV && !wakes);
    reset(); resuming = 1;
    assert(lya_wlan_resume_wake() == 0 && wakes == 1 && !locked);
    reset(); resuming = 1; wake_ret = -1;
    assert(lya_wlan_resume_wake() == -EIO && wakes == 1 && !locked);
    reset();
    assert(!lya_wlan_host_wake_deferred(&state) && runtime_wakes == 1 && !wake_events);
    assert(lya_wlan_suspend_quiesce() == -EBUSY && !lya_wlan_resume_owned);
    reset();
    assert(lya_wlan_suspend_quiesce() == 0 && lya_wlan_resume_owned);
    lya_wlan_tx_queued();
    assert(lya_wlan_runtime_parked() && wake_events == 1);
    resuming = 1;
    assert(lya_wlan_resume_wake() == 0 && scheduled == 1 && !lya_wlan_runtime_parked());
    lya_wlan_tx_queued();
    assert(wake_events == 1);
    reset();
    assert(lya_wlan_suspend_quiesce() == 0 && lya_wlan_runtime_parked());
    resuming = 1; wake_ret = -1;
    assert(lya_wlan_resume_wake() == -EIO && scheduled == 1 && !lya_wlan_runtime_parked());
    reset();
    assert(lya_wlan_suspend_quiesce() == 0 && lya_wlan_resume_owned);
    assert(lya_wlan_host_wake_deferred(&state) && !runtime_wakes && wake_events == 1);
    assert(!state.st_pm_wakelock && lya_wlan_deferred_wakes == 1);
    resuming = 1;
    assert(lya_wlan_resume_wake() == 0 && !lya_wlan_resume_owned && !lya_wlan_deferred_wakes);
    assert(!lya_wlan_host_wake_deferred(&state) && runtime_wakes == 1 && wake_events == 1);
    reset();
    assert(lya_wlan_suspend_quiesce() == 0 && lya_wlan_resume_owned);
    missing_hcc = 1;
    assert(lya_wlan_resume_wake() == -ENODEV && !lya_wlan_resume_owned);
    assert(!lya_wlan_host_wake_deferred(&state) && runtime_wakes == 1);

    struct cfg80211_wowlan wow = { .any = true };
    assert(lya_wowlan_support.flags == WIPHY_WOWLAN_ANY);
    reset(); assert(lya_cfg80211_suspend(&phy, NULL) == 0 && !armed);
    reset(); lya_wifi_wowlan = false;
    assert(lya_cfg80211_suspend(&phy, &wow) == -EOPNOTSUPP && !armed && !submitted);
    reset(); station.connected = false;
    assert(lya_cfg80211_suspend(&phy, &wow) == 1 && !armed && !submitted);
    reset(); station.ps = false;
    assert(lya_cfg80211_suspend(&phy, &wow) == 1 && !armed && !submitted);
    reset(); struct wireless_dev second = station; station.list = &second;
    assert(lya_cfg80211_suspend(&phy, &wow) == 1 && !armed && !submitted);
    reset(); lya_wifi_station_pm = false;
    assert(lya_cfg80211_suspend(&phy, &wow) == -EBUSY && !armed && !submitted);
    reset(); dev.irq_stat = 1;
    assert(lya_cfg80211_suspend(&phy, &wow) == -ENODEV && !armed && !submitted);
    reset(); irq_error = -EIO;
    assert(lya_cfg80211_suspend(&phy, &wow) == -EIO && !armed && !submitted);
    reset(); sleep_error = 1;
    assert(lya_cfg80211_suspend(&phy, &wow) == -EIO && !armed && !submitted);
    reset(); acknowledged = 0;
    assert(lya_cfg80211_suspend(&phy, &wow) == -EBUSY && !armed && !firmware_suspended);
    reset();
    assert(lya_cfg80211_suspend(&phy, &wow) == 0 && armed == 85 && firmware_suspended);
    assert(lya_wlan_host_wake_deferred(&state) && wake_events == 1);
    resuming = 1;
    assert(lya_cfg80211_resume(&phy) == 0 && !armed && !firmware_suspended && wakes == 1);
    reset(); assert(lya_cfg80211_suspend(&phy, &wow) == 0);
    resuming = 1; wake_ret = -1;
    assert(lya_cfg80211_resume(&phy) == -EIO && !armed && wakes == 1);
    reset(); assert(lya_cfg80211_suspend(&phy, &wow) == 0);
    resuming = 1; restore_error = 1;
    assert(lya_cfg80211_resume(&phy) == -EIO && !armed && wakes == 1);
    return 0;
}
'''
with tempfile.TemporaryDirectory(prefix='lya-wlan-suspend-') as directory:
    source = Path(directory) / 'test.c'
    binary = Path(directory) / 'test'
    source.write_text(SOURCE)
    subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                    '-I' + str(ROOT), str(source), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
print('ACK_WLAN_SUSPEND_QUIESCE_PASS')
